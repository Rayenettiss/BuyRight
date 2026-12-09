from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.models.jobs import JobKind, JobStatus, ShopTaskStatus


class FirstScrapeRequest(BaseModel):
    shop_ids: list[int] | None = None
    simulate: bool = False


class ShopTaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    shop_id: int
    shop_name: str
    status: ShopTaskStatus
    products_found: int
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    # 0 before the shop starts, 100 once it ended; live numbers while it runs.
    progress_pct: int = 0
    # "saved": the live read failed or is off and the shop's saved products are used
    # (its products_found are not products read now).
    source: Literal["live", "saved"] = "live"


class ScrapeJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: JobStatus
    # "search" jobs belong to a live search (search_id, query); "scan" is the rest.
    kind: JobKind = JobKind.SCAN
    query: str | None = None
    search_id: int | None = None
    total_products: int
    progress_pct: int
    started_at: datetime | None
    finished_at: datetime | None
    shop_tasks: list[ShopTaskRead]


class ScrapeJobCreated(BaseModel):
    id: int
    status: JobStatus
    shop_count: int


class RescanOut(BaseModel):
    """A scan started after the user changed categories, shops or wanted products.

    status: started (job_id is the new scan), not_needed, already_running,
    not_ready (setup no longer allows a scan).
    """

    status: str
    job_id: int | None = None
