from pydantic import BaseModel


class OnboardingStep(BaseModel):
    key: str
    label: str
    completed: bool


class OnboardingProgress(BaseModel):
    completed_steps: int
    total_steps: int
    percentage: int
    is_complete: bool
    next_step: str | None
    steps: list[OnboardingStep]
