"""Pydantic schemas for wallet operations (top-up, expense, instalment)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import WalletOperationType
from app.schemas.financial import FinancialSummaryOut


def _non_empty_label(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Label cannot be empty")
    return cleaned


class TopUpIn(BaseModel):
    amount: Decimal = Field(..., gt=0, examples=[200])
    label: str = Field("Top-up", min_length=1, max_length=120, examples=["Payday top-up"])
    occurred_on: date | None = None

    _check_label = field_validator("label")(_non_empty_label)


class ExpenseIn(BaseModel):
    label: str = Field(..., min_length=1, max_length=120, examples=["Headphones"])
    amount: Decimal = Field(..., gt=0, examples=[120])
    counts_toward_limit: bool = True
    occurred_on: date | None = None

    _check_label = field_validator("label")(_non_empty_label)


class WalletInstalmentIn(BaseModel):
    label: str = Field(..., min_length=1, max_length=120, examples=["Laptop 6x"])
    monthly_amount: Decimal = Field(..., gt=0, examples=[250])
    months_count: int = Field(..., ge=1, le=120, examples=[6])
    debit_day: int | None = Field(None, ge=1, le=31, examples=[8])
    start_date: date | None = None
    counts_toward_limit: bool = True

    _check_label = field_validator("label")(_non_empty_label)


class WalletTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: WalletOperationType
    label: str
    amount: Decimal
    counts_toward_limit: bool
    instalment_id: int | None
    occurred_on: date
    created_at: datetime


class WalletOperationOut(BaseModel):
    transaction: WalletTransactionOut
    summary: FinancialSummaryOut


class WalletTransactionsPage(BaseModel):
    items: list[WalletTransactionOut]
    total: int


class PaydayDepositIn(BaseModel):
    occurred_on: date | None = None
    force: bool = False


class PaydayDepositOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    year: int
    month: int
    payday_amount: Decimal
    fixed_expenses_deducted: Decimal
    savings_deducted: Decimal
    instalments_deducted: Decimal
    net_amount: Decimal
    occurred_on: date
    wallet_transaction_id: int | None
    created_at: datetime


class PaydayDepositResultOut(BaseModel):
    applied: bool
    deposit: PaydayDepositOut | None
    summary: FinancialSummaryOut


class PaydayDepositsPage(BaseModel):
    items: list[PaydayDepositOut]
    total: int
