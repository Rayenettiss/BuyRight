"""Ranking metrics for the embedding benchmark (pure functions, no I/O).

``ranked`` is the list of product keys a search returned, best first;
``relevant`` is the set of product keys judged relevant for the query.
"""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from statistics import fmean


def recall_at_k(ranked: Sequence[str], relevant: Collection[str], k: int = 10) -> float:
    """Share of the relevant products found in the first ``k`` results."""
    if not relevant:
        raise ValueError("a query needs at least one relevant product")
    if k < 1:
        raise ValueError("k must be at least 1")
    wanted = set(relevant)
    return len(wanted.intersection(ranked[:k])) / len(wanted)


def reciprocal_rank(ranked: Sequence[str], relevant: Collection[str]) -> float:
    """1 / rank of the first relevant product (ranks start at 1), 0 if none is found."""
    wanted = set(relevant)
    for position, key in enumerate(ranked, start=1):
        if key in wanted:
            return 1 / position
    return 0.0


@dataclass(frozen=True)
class QueryScore:
    recall: float
    rr: float
    lang: str
    kind: str


@dataclass(frozen=True)
class Aggregate:
    count: int
    recall: float  # mean recall@k
    mrr: float  # mean reciprocal rank


def aggregate(scores: Iterable[QueryScore]) -> Aggregate:
    """Mean recall and MRR over a set of queries (zeros when the set is empty)."""
    items = list(scores)
    if not items:
        return Aggregate(0, 0.0, 0.0)
    return Aggregate(
        len(items), fmean(s.recall for s in items), fmean(s.rr for s in items)
    )


def aggregate_by(scores: Iterable[QueryScore], attribute: str) -> dict[str, Aggregate]:
    """``aggregate`` per value of ``lang`` or ``kind``, keys sorted."""
    groups: dict[str, list[QueryScore]] = {}
    for score in scores:
        groups.setdefault(getattr(score, attribute), []).append(score)
    return {value: aggregate(group) for value, group in sorted(groups.items())}


def percentile(values: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile (``pct`` in 0..100); 0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * pct // 100))
    return ordered[int(rank) - 1]
