"""Seed fake data for testing the M5-06 Scan screen.

Usage:
    python -m scripts.seed_fake_scan
"""
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models.catalog import Shop
from app.models.enums import UserRole, UserStatus
from app.models.jobs import JobStatus, ScrapeJob, ShopTask, ShopTaskStatus
from app.models.profile import Budget
from app.models.user import User

DEMO_EMAIL = "mohamed.rayen@buyright.tn"
DEMO_PASSWORD = "Password123!"

DEMO_SHOPS = [
    {"name": "Mytek", "slug": "mytek", "base_url": "https://www.mytek.tn", "domain": "www.mytek.tn"},
    {"name": "Tunisianet", "slug": "tunisianet", "base_url": "https://www.tunisianet.com.tn", "domain": "www.tunisianet.com.tn"},
    {"name": "Wiki", "slug": "wiki", "base_url": "https://wiki.tn", "domain": "wiki.tn"},
    {"name": "SpaceNet", "slug": "spacenet", "base_url": "https://spacenet.tn", "domain": "spacenet.tn"},
    {"name": "Electro Tounes", "slug": "electro-tounes", "base_url": "https://et.com.tn", "domain": "et.com.tn"},
]


def seed():
    db = SessionLocal()
    try:
        # 1. User: Mohamed Rayen (Student)
        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if user is None:
            user = User(
                email=DEMO_EMAIL,
                password_hash=hash_password(DEMO_PASSWORD),
                full_name="Mohamed Rayen",
                city="Tunis",
                status=UserStatus.STUDENT,
                role=UserRole.USER,
                setup_completed=True,
            )
            db.add(user)
            db.flush()
            print(f"Created user: {DEMO_EMAIL} (password: {DEMO_PASSWORD})")
        else:
            user.full_name = "Mohamed Rayen"
            user.status = UserStatus.STUDENT
            user.password_hash = hash_password(DEMO_PASSWORD)
            user.setup_completed = True
            db.flush()
            print(f"Updated user: {DEMO_EMAIL}")

        # 2. Budget: Available to spend 330 DT
        budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
        if budget is None:
            budget = Budget(
                user_id=user.id,
                starting_balance=Decimal("330.000"),
                payday_amount=Decimal("450.000"),
                payday_day=28,
                savings=Decimal("50.000"),
                monthly_purchase_limit=Decimal("500.000"),
                max_instalment=Decimal("150.000"),
                payment_methods=["cash", "card"],
            )
            db.add(budget)
            db.flush()
            print("Configured budget: Available to spend 330 DT")
        else:
            budget.starting_balance = Decimal("330.000")
            db.flush()

        # 3. Shops: Shop 1, Shop 2, Shop 3, Shop 4
        shops = []
        for s_data in DEMO_SHOPS:
            shop = db.scalar(select(Shop).where(Shop.slug == s_data["slug"]))
            if shop is None:
                shop = Shop(**s_data, is_active=True)
                db.add(shop)
                db.flush()
            else:
                shop.name = s_data["name"]
                shop.is_active = True
                db.flush()
            shops.append(shop)
        print(f"Verified {len(shops)} shops.")

        # Also configure user 1 if present
        u1 = db.get(User, 1)
        target_users = [user]
        if u1 and u1.id != user.id:
            u1.full_name = "Mohamed Rayen"
            u1.status = UserStatus.STUDENT
            target_users.append(u1)
            b1 = db.scalar(select(Budget).where(Budget.user_id == u1.id))
            if not b1:
                db.add(Budget(user_id=u1.id, starting_balance=Decimal("330.000"), payday_amount=Decimal("450.000"), payday_day=28, savings=Decimal("50.000")))
            else:
                b1.starting_balance = Decimal("330.000")
            db.flush()

        for current_u in target_users:
            # Remove previous jobs for this user to have clean demo state
            old_jobs = db.scalars(select(ScrapeJob).where(ScrapeJob.user_id == current_u.id)).all()
            for j in old_jobs:
                db.delete(j)
            db.flush()

            # Create ScrapeJob matching the screenshot:
            now = datetime.now(UTC)
            job = ScrapeJob(
                user_id=current_u.id,
                status=JobStatus.RUNNING,
                total_products=0,
                started_at=now,
            )
            db.add(job)
            db.flush()

            # Tasks start ready for simulation
            for sh in shops:
                db.add(
                    ShopTask(
                        job_id=job.id,
                        shop_id=sh.id,
                        status=ShopTaskStatus.PENDING,
                        products_found=0,
                    )
                )

        db.commit()
        print(f"Created active demo ScrapeJob id={job.id} with 4 tasks matching screenshot!")
        print("\nLogin credentials for testing:")
        print(f"Email:    {DEMO_EMAIL}")
        print(f"Password: {DEMO_PASSWORD}")
    except Exception as e:
        db.rollback()
        print("Error seeding fake scan data:", e)
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
