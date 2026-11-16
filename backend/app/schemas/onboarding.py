from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class OnboardingStepKey(StrEnum):
    PROFILE = "profile"
    INCOME = "income"
    BUDGET = "budget"
    PREFERENCES = "preferences"
    EXPENSES = "expenses"
    INSTALMENTS = "instalments"


class ConfirmStepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_absence: bool = False


class OnboardingStepStatus(BaseModel):
    key: OnboardingStepKey
    label: str
    completed: bool


class OnboardingProgressResponse(BaseModel):
    completed: bool
    progress_percentage: float
    next_step: OnboardingStepKey | None
    steps: list[OnboardingStepStatus]
    # Compatibility fields used by the BR-15 frontend contract.
    completed_steps: int
    total_steps: int
    percentage: int
    is_complete: bool
