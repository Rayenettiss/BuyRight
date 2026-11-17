"""Setup (onboarding) state: GET /api/v1/me/onboarding.

The four sections are the four screens of the wizard. A section is complete
when the saved data meets its rule; nothing is "confirmed" by the client.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel


class SetupSection(StrEnum):
    PROFILE = "profile"
    MONEY = "money"
    BUDGET = "budget"
    SHOPPING = "shopping"


class SectionStatus(StrEnum):
    NOT_STARTED = "not_started"  # nothing saved, never skipped
    INCOMPLETE = "incomplete"  # some data saved, the rule is not met
    SKIPPED = "skipped"  # the user pressed "Skip for now" and the rule is not met
    COMPLETE = "complete"


class SectionState(BaseModel):
    key: SetupSection
    status: SectionStatus
    skippable: bool


class Readiness(BaseModel):
    # First scan (POST /jobs/first-scrape): profile + shopping.
    can_scan: bool
    missing_for_scan: list[SetupSection]
    # Verdicts, score and "Available to spend": money + budget (rule 20 otherwise).
    has_verdicts: bool
    missing_for_verdicts: list[SetupSection]


class SetupState(BaseModel):
    sections: list[SectionState]
    completed: int
    total: int
    percentage: int
    is_complete: bool
    # First section that is not complete, in wizard order; None when all are.
    next_section: SetupSection | None
    # Set when the user left the last screen (Continue or Skip). Until then the
    # app sends them back to the wizard.
    finished_at: datetime | None
    readiness: Readiness
