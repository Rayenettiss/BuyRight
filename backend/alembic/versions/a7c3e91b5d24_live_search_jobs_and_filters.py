"""live search jobs and search filters

Revision ID: a7c3e91b5d24
Revises: c2f7a9d4e613
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a7c3e91b5d24"
down_revision: str | Sequence[str] | None = "c2f7a9d4e613"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "scrape_jobs",
        sa.Column("kind", sa.String(length=20), server_default="SCAN", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_scrape_jobs_job_kind"), "scrape_jobs", "kind IN ('SCAN', 'SEARCH')"
    )
    op.add_column("scrape_jobs", sa.Column("query", sa.String(length=500), nullable=True))
    op.add_column("scrape_jobs", sa.Column("search_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_scrape_jobs_search_id_search_history"),
        "scrape_jobs",
        "search_history",
        ["search_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_scrape_jobs_search_id"), "scrape_jobs", ["search_id"])
    op.add_column(
        "search_history",
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("search_history", "filters")
    op.drop_index(op.f("ix_scrape_jobs_search_id"), table_name="scrape_jobs")
    op.drop_constraint(
        op.f("fk_scrape_jobs_search_id_search_history"), "scrape_jobs", type_="foreignkey"
    )
    op.drop_column("scrape_jobs", "search_id")
    op.drop_column("scrape_jobs", "query")
    op.drop_constraint(op.f("ck_scrape_jobs_job_kind"), "scrape_jobs", type_="check")
    op.drop_column("scrape_jobs", "kind")
