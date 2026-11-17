"""Setup (onboarding) state, computed from the saved data.

Four sections, the four screens of the wizard:

=========  ====================================================  =========
Section    Complete when                                         Skippable
=========  ====================================================  =========
profile    full name, city and status are set                    no
money      at least one income (amount 0 or more)                yes
budget     payday amount and day and max instalment were         yes
           entered (no defaults); the monthly limit is optional
shopping   at least one category and at least one active shop    yes
=========  ====================================================  =========

Saving a screen is enough: there is no separate "confirm" call, and editing the
data later (wallet, settings) keeps a section complete as long as its rule
holds. "Skip for now" is stored so the app knows the user saw the screen.
``onboarding_finished_at`` is set when the user leaves the last screen; until
then the app sends them back to the wizard.

What each feature needs (readiness):
- first scan: profile + shopping (the scan reads the user's shops);
- verdicts, score, "Available to spend": money + budget (rule 20 otherwise).

Reading the state never writes. ``sync_setup_flag`` keeps the legacy
``users.setup_completed`` flag in step; call it inside every transaction that
changes a section's data.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.catalog import Shop
from app.models.profile import (
    Budget,
    FixedExpense,
    Income,
    Instalment,
    WantedProduct,
    user_categories,
    user_shops,
)
from app.models.user import User
from app.schemas.onboarding import (
    Readiness,
    SectionState,
    SectionStatus,
    SetupSection,
    SetupState,
)

ORDER = tuple(SetupSection)
SKIPPABLE = frozenset({SetupSection.MONEY, SetupSection.BUDGET, SetupSection.SHOPPING})
NEEDED_FOR_SCAN = (SetupSection.PROFILE, SetupSection.SHOPPING)
NEEDED_FOR_VERDICTS = (SetupSection.MONEY, SetupSection.BUDGET)


# ── Rules on plain objects (also used by the verdict context) ────────────────


def _filled(value: str | None) -> bool:
    return bool(value and value.strip())


def profile_is_set(user: User) -> bool:
    return _filled(user.full_name) and _filled(user.city) and user.status is not None


def money_is_set(incomes: list[Income]) -> bool:
    return any(
        _filled(item.label) and item.amount is not None and item.amount >= Decimal(0)
        for item in incomes
    )


def budget_is_set(budget: Budget | None) -> bool:
    """True once the budget screen was saved; step 2 alone only stores the salary day.

    No monthly shopping limit means "no limit" (the verdict engine accepts it),
    so it is not required here.
    """
    return (
        budget is not None
        and budget.payday_amount is not None
        and budget.payday_day is not None
        and budget.max_instalment is not None
    )


def verdicts_ready(user: User) -> bool:
    """Money and budget are set: verdicts are meaningful (rule 20 otherwise)."""
    return money_is_set(list(user.incomes)) and budget_is_set(user.budget)


# ── Per-section evidence from the database ────────────────────────────────────


def _has_row(db: Session, model, user_id: int) -> bool:
    return bool(db.scalar(select(exists().where(model.user_id == user_id))))


def _section_facts(db: Session, user: User) -> dict[SetupSection, tuple[bool, bool]]:
    """(rule met, any data saved) per section."""
    incomes = list(db.scalars(select(Income).where(Income.user_id == user.id)))
    budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
    has_category = bool(
        db.scalar(select(exists().where(user_categories.c.user_id == user.id)))
    )
    has_active_shop = bool(
        db.scalar(
            select(
                exists()
                .where(user_shops.c.user_id == user.id)
                .where(user_shops.c.shop_id == Shop.id)
                .where(Shop.is_active.is_(True))
            )
        )
    )
    has_any_shop = bool(db.scalar(select(exists().where(user_shops.c.user_id == user.id))))

    return {
        SetupSection.PROFILE: (
            profile_is_set(user),
            any(_filled(v) for v in (user.full_name, user.city, user.phone)) or user.status is not None,
        ),
        SetupSection.MONEY: (
            money_is_set(incomes),
            bool(incomes)
            or _has_row(db, FixedExpense, user.id)
            or _has_row(db, Instalment, user.id),
        ),
        SetupSection.BUDGET: (budget_is_set(budget), budget is not None),
        SetupSection.SHOPPING: (
            has_category and has_active_shop,
            has_category or has_any_shop or _has_row(db, WantedProduct, user.id),
        ),
    }


def _missing(complete: dict[SetupSection, bool], needed) -> list[SetupSection]:
    return [section for section in needed if not complete[section]]


# ── Public API ────────────────────────────────────────────────────────────────


def get_state(db: Session, user: User) -> SetupState:
    """The user's setup state. Read-only."""
    facts = _section_facts(db, user)
    skipped = set(user.onboarding_skipped or [])
    complete = {section: facts[section][0] for section in ORDER}

    sections = []
    for section in ORDER:
        met, has_data = facts[section]
        if met:
            status = SectionStatus.COMPLETE
        elif section.value in skipped:
            status = SectionStatus.SKIPPED
        elif has_data:
            status = SectionStatus.INCOMPLETE
        else:
            status = SectionStatus.NOT_STARTED
        sections.append(SectionState(key=section, status=status, skippable=section in SKIPPABLE))

    done = sum(complete.values())
    missing_scan = _missing(complete, NEEDED_FOR_SCAN)
    missing_verdicts = _missing(complete, NEEDED_FOR_VERDICTS)
    return SetupState(
        sections=sections,
        completed=done,
        total=len(ORDER),
        percentage=round(done * 100 / len(ORDER)),
        is_complete=done == len(ORDER),
        next_section=next((s for s in ORDER if not complete[s]), None),
        finished_at=user.onboarding_finished_at,
        readiness=Readiness(
            can_scan=not missing_scan,
            missing_for_scan=missing_scan,
            has_verdicts=not missing_verdicts,
            missing_for_verdicts=missing_verdicts,
        ),
    )


def sync_setup_flag(db: Session, user: User) -> None:
    """Keep users.setup_completed equal to "all four sections complete".

    Call after flushing a change to a section's data, before the commit.
    """
    is_complete = all(met for met, _ in _section_facts(db, user).values())
    if user.setup_completed != is_complete:
        user.setup_completed = is_complete


def skip_section(db: Session, user: User, section: SetupSection) -> SetupState:
    if section not in SKIPPABLE:
        raise AppError(
            422,
            "SECTION_NOT_SKIPPABLE",
            "Your profile is needed before you can continue",
            field="section",
        )
    try:
        skipped = list(user.onboarding_skipped or [])
        if section.value not in skipped:
            # A new list so SQLAlchemy sees the change on the ARRAY column.
            user.onboarding_skipped = [*skipped, section.value]
        db.commit()
    except Exception:
        db.rollback()
        raise
    return get_state(db, user)


def finish(db: Session, user: User) -> SetupState:
    """The user left the last screen (Continue or Skip). Idempotent."""
    if not profile_is_set(user):
        raise AppError(
            409,
            "PROFILE_REQUIRED",
            "Complete your profile before finishing the setup",
            field=SetupSection.PROFILE.value,
        )
    try:
        if user.onboarding_finished_at is None:
            user.onboarding_finished_at = datetime.now(UTC)
        sync_setup_flag(db, user)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return get_state(db, user)


def require_scan_ready(db: Session, user: User) -> None:
    """Stop a first scan when the profile or the shopping section is missing."""
    state = get_state(db, user)
    if not state.readiness.can_scan:
        missing = ", ".join(section.value for section in state.readiness.missing_for_scan)
        raise AppError(
            409,
            "SETUP_INCOMPLETE",
            f"Finish these parts of your setup before scanning: {missing}",
            field="setup",
        )
