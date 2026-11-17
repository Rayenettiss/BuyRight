from contextlib import nullcontext

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import delete, select

from app.models.catalog import Product, ProductChunk
from app.services.embedder import FakeEmbedder
from scripts import index_catalog
from scripts.seed_catalog import seed


@pytest.fixture(autouse=True)
def _empty_catalog(db):
    """Tests count products: ignore any catalog already committed in the dev database.

    Rolled back with the test transaction, like everything else done through `db`.
    """
    db.execute(delete(Product))
    db.flush()


@pytest.fixture
def cli(db, monkeypatch):
    qdrant = QdrantClient(":memory:")
    embedder = FakeEmbedder()
    monkeypatch.setattr(index_catalog, "FastEmbedEmbedder", lambda name: embedder)
    monkeypatch.setattr(index_catalog, "get_qdrant", lambda: qdrant)
    monkeypatch.setattr(index_catalog, "SessionLocal", lambda: nullcontext(db))
    yield embedder
    qdrant.close()


def test_cli_dry_run_then_real_run_then_query(cli, db, capsys):
    seed(db)
    assert index_catalog.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Dry run" in out and "chunks embedded   : 8" in out
    assert db.scalars(select(ProductChunk)).all() == []
    assert cli.calls == 0

    assert index_catalog.main([]) == 0
    assert "chunks embedded   : 8" in capsys.readouterr().out
    assert index_catalog.main([]) == 0
    assert "chunks embedded   : 0" in capsys.readouterr().out

    text = db.scalar(select(ProductChunk.text).where(ProductChunk.text.like("TCL QLED%"), ProductChunk.chunk_idx == 0))
    assert index_catalog.main(["--query", text, "--limit", "2"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("1.000  TCL QLED 55C655  (TVs, 2499.000, in_stock)")


def test_cli_reports_a_dimension_mismatch(cli, db, capsys, monkeypatch):
    seed(db)
    assert index_catalog.main([]) == 0
    monkeypatch.setattr(index_catalog, "FastEmbedEmbedder", lambda name: FakeEmbedder(dim=32))
    capsys.readouterr()
    assert index_catalog.main([]) == 1
    assert "--recreate" in capsys.readouterr().err
