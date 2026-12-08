from decimal import Decimal
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.schemas.jobs import RescanOut

PositiveId = Annotated[int, Field(gt=0)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=3)]
Label = Annotated[str, StringConstraints(min_length=1, max_length=150, strip_whitespace=True)]


class WantedProductInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_id: PositiveId | None = None
    label: Label
    price_min: Money | None = None
    price_max: Money | None = None

    @model_validator(mode="after")
    def validate_price_range(self) -> "WantedProductInput":
        if (
            self.price_min is not None
            and self.price_max is not None
            and self.price_min > self.price_max
        ):
            raise ValueError("price_min must be less than or equal to price_max")
        return self


class PreferencesReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[PositiveId]
    wanted_products: list[WantedProductInput]


class PreferenceCategory(BaseModel):
    id: int
    name: str


class WantedProductPreference(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int | None
    label: str
    price_min: Decimal | None
    price_max: Decimal | None


class PreferencesResponse(BaseModel):
    categories: list[PreferenceCategory]
    wanted_products: list[WantedProductPreference]


class PreferencesSaved(PreferencesResponse):
    """PUT /preferences: the saved preferences and the scan they started, if any."""

    rescan: RescanOut
