"""The matcher scorer: a STUB, out of scope for L117.

The matcher metrics (nDCG@k, recall@k, MRR, precision@K) live in ``metrics.py`` as pure
functions, but scoring a matcher is later work. This stub keeps the module name and the
``score`` signature for that work. The harness does not call it.
"""


def score(config: dict, split: str, items: list[dict], seed: int, fold: int) -> dict:
    """Raise NotImplementedError: the matcher scorer is not built yet."""
    raise NotImplementedError("the matcher scorer is a deferred extension")
