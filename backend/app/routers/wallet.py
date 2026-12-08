"""Wallet operations router: top-up, expense, instalment, and transaction history.

GET    /api/v1/me/wallet/transactions
POST   /api/v1/me/wallet/top-up
POST   /api/v1/me/wallet/expense
POST   /api/v1/me/wallet/instalment
DELETE /api/v1/me/wallet/transactions/{transaction_id}
GET    /api/v1/me/wallet/payday-deposits
POST   /api/v1/me/wallet/payday-deposit
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.routers.financial import build_financial_summary
from app.schemas.financial import FinancialSummaryOut
from app.schemas.wallet import (
    ExpenseIn,
    PaydayDepositIn,
    PaydayDepositOut,
    PaydayDepositResultOut,
    PaydayDepositsPage,
    TopUpIn,
    WalletInstalmentIn,
    WalletOperationOut,
    WalletTransactionOut,
    WalletTransactionsPage,
)
from app.services import payday as payday_service
from app.services import wallet as service

router = APIRouter(prefix="/api/v1/me/wallet", tags=["wallet"])


@router.get("/transactions", response_model=WalletTransactionsPage)
def list_wallet_transactions(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WalletTransactionsPage:
    items = service.list_transactions(db, user.id)
    return WalletTransactionsPage(
        items=[WalletTransactionOut.model_validate(item) for item in items],
        total=len(items),
    )


@router.post("/top-up", response_model=WalletOperationOut, status_code=201)
def create_top_up(
    body: TopUpIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WalletOperationOut:
    today = date.today()
    tx = service.record_top_up(
        db,
        user,
        amount=body.amount,
        label=body.label,
        occurred_on=body.occurred_on or today,
    )
    return WalletOperationOut(
        transaction=WalletTransactionOut.model_validate(tx),
        summary=build_financial_summary(user, today),
    )


@router.post("/expense", response_model=WalletOperationOut, status_code=201)
def create_expense(
    body: ExpenseIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WalletOperationOut:
    today = date.today()
    tx = service.record_expense(
        db,
        user,
        amount=body.amount,
        label=body.label,
        counts_toward_limit=body.counts_toward_limit,
        occurred_on=body.occurred_on or today,
    )
    return WalletOperationOut(
        transaction=WalletTransactionOut.model_validate(tx),
        summary=build_financial_summary(user, today),
    )


@router.post("/instalment", response_model=WalletOperationOut, status_code=201)
def create_instalment(
    body: WalletInstalmentIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WalletOperationOut:
    today = date.today()
    start_date = body.start_date or today
    debit_day = body.debit_day if body.debit_day is not None else start_date.day
    tx = service.record_instalment(
        db,
        user,
        label=body.label,
        monthly_amount=body.monthly_amount,
        months_count=body.months_count,
        debit_day=debit_day,
        start_date=start_date,
        counts_toward_limit=body.counts_toward_limit,
    )
    return WalletOperationOut(
        transaction=WalletTransactionOut.model_validate(tx),
        summary=build_financial_summary(user, today),
    )


@router.delete("/transactions/{transaction_id}", response_model=FinancialSummaryOut)
def delete_wallet_transaction(
    transaction_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FinancialSummaryOut:
    service.delete_transaction(db, user, transaction_id)
    return build_financial_summary(user, date.today())


@router.get("/payday-deposits", response_model=PaydayDepositsPage)
def list_payday_deposits(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PaydayDepositsPage:
    items = payday_service.list_payday_deposits(db, user.id)
    return PaydayDepositsPage(
        items=[PaydayDepositOut.model_validate(item) for item in items],
        total=len(items),
    )


@router.post("/payday-deposit", response_model=PaydayDepositResultOut)
def trigger_payday_deposit(
    body: PaydayDepositIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PaydayDepositResultOut:
    target_date = body.occurred_on if body and body.occurred_on else date.today()
    force = body.force if body else False
    deposit = payday_service.apply_payday_deposit(
        db,
        user,
        today=target_date,
        force=force,
    )
    return PaydayDepositResultOut(
        applied=deposit is not None,
        deposit=PaydayDepositOut.model_validate(deposit) if deposit else None,
        summary=build_financial_summary(user, target_date),
    )
