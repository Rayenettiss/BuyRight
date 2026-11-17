from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models.profile import Category, WantedProduct
from app.models.user import User
from app.schemas.preferences import (
    PreferenceCategory,
    PreferencesReplace,
    PreferencesResponse,
    WantedProductPreference,
)
from app.services.onboarding import sync_setup_flag


def _load_user_preferences(db: Session, user_id: int) -> User:
    return db.scalar(
        select(User)
        .where(User.id == user_id)
        .options(
            selectinload(User.categories),
            selectinload(User.wanted_products),
        )
    )


def _response(user: User) -> PreferencesResponse:
    return PreferencesResponse(
        categories=[
            PreferenceCategory(id=category.id, name=category.name)
            for category in sorted(user.categories, key=lambda item: item.id)
        ],
        wanted_products=[
            WantedProductPreference.model_validate(item)
            for item in sorted(user.wanted_products, key=lambda item: item.id)
        ],
    )


def get_preferences(db: Session, user: User) -> PreferencesResponse:
    loaded_user = _load_user_preferences(db, user.id)
    return _response(loaded_user)


def _validate_categories(
    db: Session, body: PreferencesReplace
) -> tuple[list[Category], dict[int, Category]]:
    category_ids = body.categories
    if len(category_ids) != len(set(category_ids)):
        raise AppError(
            422,
            "DUPLICATE_CATEGORY_IDS",
            "Category IDs must not contain duplicates",
            field="categories",
        )

    requested_ids = set(category_ids)
    requested_ids.update(
        item.category_id
        for item in body.wanted_products
        if item.category_id is not None
    )
    categories_by_id = {
        category.id: category
        for category in db.scalars(
            select(Category).where(Category.id.in_(requested_ids))
        ).all()
    }
    missing_ids = requested_ids - categories_by_id.keys()
    if missing_ids:
        raise AppError(
            422,
            "INVALID_CATEGORY_IDS",
            "One or more category IDs do not exist",
            field="categories",
        )

    return [categories_by_id[category_id] for category_id in category_ids], categories_by_id


def _wanted_product_key(item: WantedProduct) -> tuple:
    return (item.category_id, item.label, item.price_min, item.price_max)


def _input_key(item) -> tuple:
    return (item.category_id, item.label, item.price_min, item.price_max)


def check_preferences(db: Session, body: PreferencesReplace) -> list[Category]:
    """Validate before any change (raises AppError); returns the selected categories."""
    selected_categories, _ = _validate_categories(db, body)
    return selected_categories


def apply_preferences(
    db: Session, user: User, body: PreferencesReplace, selected_categories: list[Category]
) -> User:
    """Replace categories and wanted products; flush, no commit (the caller commits).

    Call check_preferences first: nothing here raises a validation error.
    """
    loaded_user = _load_user_preferences(db, user.id)

    # Reuse matching rows so an identical PUT preserves wanted-product IDs and
    # has no externally visible effect on subsequent GET responses.
    existing_by_key: dict[tuple, list[WantedProduct]] = defaultdict(list)
    for item in sorted(loaded_user.wanted_products, key=lambda item: item.id):
        existing_by_key[_wanted_product_key(item)].append(item)

    loaded_user.categories = selected_categories
    wanted_products: list[WantedProduct] = []
    for item in body.wanted_products:
        key = _input_key(item)
        matching = existing_by_key[key]
        if matching:
            wanted = matching.pop(0)
        else:
            wanted = WantedProduct(user=loaded_user)
        wanted.category_id = item.category_id
        wanted.label = item.label
        wanted.price_min = item.price_min
        wanted.price_max = item.price_max
        wanted_products.append(wanted)

    retained_ids = {id(item) for item in wanted_products}
    for remaining in existing_by_key.values():
        for item in remaining:
            if id(item) not in retained_ids:
                db.delete(item)

    loaded_user.wanted_products = wanted_products
    db.flush()
    return loaded_user


def replace_preferences(
    db: Session, user: User, body: PreferencesReplace
) -> PreferencesResponse:
    selected_categories = check_preferences(db, body)
    try:
        loaded_user = apply_preferences(db, user, body, selected_categories)
        sync_setup_flag(db, loaded_user)
        response = _response(loaded_user)
        db.commit()
        return response
    except Exception:
        db.rollback()
        raise


MAX_NEW_CATEGORIES = 10


def clean_category_names(names: list[str]) -> list[str]:
    """Trim, collapse spaces and drop repeats (any case); raises AppError if a name is bad."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in names:
        name = " ".join(raw.split())
        if not 2 <= len(name) <= 60:
            raise AppError(
                422,
                "INVALID_CATEGORY_NAME",
                "A category name must have 2 to 60 characters",
                field="new_categories",
            )
        if name.casefold() not in seen:
            seen.add(name.casefold())
            cleaned.append(name)
    if len(cleaned) > MAX_NEW_CATEGORIES:
        raise AppError(
            422,
            "TOO_MANY_NEW_CATEGORIES",
            f"You can add at most {MAX_NEW_CATEGORIES} categories at once",
            field="new_categories",
        )
    return cleaned


def get_or_create_categories(db: Session, names: list[str]) -> list[Category]:
    """The category called each name (case-insensitive), created when it doesn't exist yet.

    Flushes, no commit (the caller commits). Call clean_category_names first.
    """
    categories: list[Category] = []
    for name in names:
        category = db.scalar(select(Category).where(func.lower(Category.name) == name.lower()))
        if category is None:
            category = Category(name=name)
            db.add(category)
            db.flush()
        categories.append(category)
    return categories
