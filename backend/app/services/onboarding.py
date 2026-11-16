from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.user import User
from app.schemas.onboarding import OnboardingProgress, OnboardingStep

STEPS: tuple[tuple[str, str], ...] = (
    ("profile", "Complete profile"),
    ("incomes_expenses", "Incomes & expenses"),
    ("budget", "Budgeting"),
    ("shopping_preferences", "Shopping preferences"),
)


@dataclass(frozen=True)
class OnboardingFacts:
    full_name: str | None
    city: str | None
    status: object | None
    income_count: int
    has_budget: bool
    category_count: int
    wanted_count: int


def facts_from_user(user: User) -> OnboardingFacts:
    # Uses the relationships listed in the M4 proposal. ADAPT if a name differs.
    return OnboardingFacts(
        full_name=user.full_name,
        city=user.city,
        status=user.status,
        income_count=len(user.incomes),
        has_budget=bool(user.budget),  # works for one-to-one and list relations
        category_count=len(user.categories),
        wanted_count=len(user.wanted_products),
    )


def compute_progress(facts: OnboardingFacts) -> OnboardingProgress:
    done = {
        "profile": bool(
            (facts.full_name or "").strip()
            and (facts.city or "").strip()
            and facts.status is not None
        ),
        "incomes_expenses": facts.income_count >= 1,
        "budget": facts.has_budget,
        "shopping_preferences": facts.category_count >= 1 and facts.wanted_count >= 1,
    }
    steps = [
        OnboardingStep(key=key, label=label, completed=done[key])
        for key, label in STEPS
    ]
    completed = sum(s.completed for s in steps)
    total = len(steps)
    next_step = next((s.key for s in steps if not s.completed), None)
    return OnboardingProgress(
        completed_steps=completed,
        total_steps=total,
        percentage=round(completed * 100 / total),
        is_complete=completed == total,
        next_step=next_step,
        steps=steps,
    )


def sync_setup_completed(db: Session, user: User, is_complete: bool) -> None:
    """Single place that keeps User.setup_completed in line with the rules."""
    if user.setup_completed != is_complete:
        user.setup_completed = is_complete
        db.commit()
