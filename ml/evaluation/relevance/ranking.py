"""Ranking, precision at K, judge agreement and the owner's error rate.

Each interest ranks the records judged for it, by cosine similarity. Strict precision
counts ``relevant`` only, and strict P@3 is the headline; lenient also counts
``near_match``. Standard library only.
"""

import math
from collections.abc import Callable, Sequence

from ml.evaluation.relevance.judgments import LABELS, draw_ids, record_key, seeded_key

KS = (3, 5)
STRICT = ("relevant",)
LENIENT = ("relevant", "near_match")
HEADLINE = ("strict", "p@3")
# The two-sided 95% normal quantile, for the Wilson interval.
Z_95 = 1.959963984540054
# The fewest pairs of each of the first judge's labels in the owner's batch.
MIN_PER_LABEL = 5


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Return the cosine similarity. A zero or non-finite vector is an error."""
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    if not norm or not math.isfinite(norm):
        raise ValueError("a vector is zero or not finite")
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm


def final_labels(primary: list[dict], review: list[dict]) -> dict[str, str]:
    """Return the primary labels, replaced where the owner reviewed the pair.

    The second judge's file is not an argument: it is never a label source.
    """
    labels = {pair["pair_id"]: pair["label"] for pair in primary}
    for pair in review:
        if pair["pair_id"] not in labels:
            raise ValueError(f"{pair['pair_id']}: reviewed but not in the primary file")
        labels[pair["pair_id"]] = pair["label"]
    return labels


def rank_pairs(pairs: list[dict], scores: dict[str, float], seed: int) -> list[dict]:
    """Order one interest's pairs, best score first; equal scores in a seeded order."""
    return sorted(
        pairs,
        key=lambda p: (
            -scores[p["pair_id"]],
            seeded_key(seed, p["interest_id"], *record_key(p)),
        ),
    )


def precision_at_k(
    ranked_labels: Sequence[str], k: int, counted: Sequence[str]
) -> float:
    """Return the share of the first K labels that are counted. Fewer than K fails."""
    if k < 1 or len(ranked_labels) < k:
        raise ValueError(f"precision at {k} needs at least {k} judged records")
    return sum(1 for label in ranked_labels[:k] if label in counted) / k


def evaluate(
    pairs: list[dict], labels: dict[str, str], scores: dict[str, float], seed: int
) -> dict:
    """Compute precision at each K, per interest and as the mean over interests."""
    interests: dict[str, list[dict]] = {}
    for pair in pairs:
        interests.setdefault(pair["interest_id"], []).append(pair)
    per_interest = {}
    for name in sorted(interests):
        ranked = rank_pairs(interests[name], scores, seed)
        ordered = [labels[p["pair_id"]] for p in ranked]
        try:
            per_interest[name] = {
                "ranked_pair_ids": [p["pair_id"] for p in ranked],
                "strict": {f"p@{k}": precision_at_k(ordered, k, STRICT) for k in KS},
                "lenient": {f"p@{k}": precision_at_k(ordered, k, LENIENT) for k in KS},
            }
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
    mean = {
        kind: {
            f"p@{k}": sum(v[kind][f"p@{k}"] for v in per_interest.values())
            / len(per_interest)
            for k in KS
        }
        for kind in ("strict", "lenient")
    }
    return {"headline": "strict", "mean": mean, "per_interest": per_interest}


def agreement(primary: list[dict], second: list[dict]) -> dict:
    """Compute percent agreement and Cohen's kappa on the pairs both judged.

    Kappa is None when both judges used one and the same label throughout, since the
    expected agreement is then 1. No overlap is an error.
    """
    first = {pair["pair_id"]: pair["label"] for pair in primary}
    couples = [(first[p["pair_id"]], p["label"]) for p in second]
    if not couples:
        raise ValueError("there is no overlap")
    n = len(couples)
    observed = sum(1 for a, b in couples if a == b) / n
    expected = sum(
        (sum(1 for a, _ in couples if a == label) / n)
        * (sum(1 for _, b in couples if b == label) / n)
        for label in LABELS
    )
    kappa = None if expected == 1.0 else (observed - expected) / (1 - expected)
    return {"overlap_pairs": n, "percent_agreement": observed, "cohen_kappa": kappa}


def disagreement_flags(primary: list[dict], second: list[dict]) -> list[dict]:
    """List each pair the two judges labelled differently, in primary file order.

    The flags are computed from the two blind labels, the primary judge's and the
    second judge's; no label is changed.
    """
    seconds = {pair["pair_id"]: pair["label"] for pair in second}
    return [
        {
            "pair_id": pair["pair_id"],
            "primary": pair["label"],
            "second": seconds[pair["pair_id"]],
        }
        for pair in primary
        if pair["pair_id"] in seconds and seconds[pair["pair_id"]] != pair["label"]
    ]


def owner_groups(
    primary: list[dict], second: list[dict], size: int, seed: int
) -> tuple[list[str], list[str]]:
    """Return the ids of the owner's random batch, and those of every disagreement.

    A pair can be in both. The batch is drawn by the first judge's label: in
    proportion, with at least MIN_PER_LABEL pairs of each or all that it has. It
    depends on the ids, those labels, the size and the seed.
    """
    batch = draw_ids(primary, size, seed, MIN_PER_LABEL)
    return batch, [flag["pair_id"] for flag in disagreement_flags(primary, second)]


def settled_disagreements(
    primary: list[dict], second: list[dict], review: list[dict]
) -> dict | None:
    """Count whose label the owner gave where the two judges differ.

    This is no error rate, because the disagreements are not a random draw. Return
    None when nothing was reviewed.
    """
    if not review:
        return None
    owner = {pair["pair_id"]: pair["label"] for pair in review}
    flags = disagreement_flags(primary, second)
    labels = [(owner[f["pair_id"]], f) for f in flags if f["pair_id"] in owner]
    as_primary = sum(label == flag["primary"] for label, flag in labels)
    as_second = sum(label == flag["second"] for label, flag in labels)
    return {
        "reviewed": len(labels),
        "as_primary": as_primary,
        "as_second": as_second,
        "as_neither": len(labels) - as_primary - as_second,
    }


def wilson_interval(errors: int, n: int, z: float = Z_95) -> tuple[float, float]:
    """Return the Wilson score interval for ``errors`` in ``n`` reviewed pairs."""
    if n < 1 or not 0 <= errors <= n:
        raise ValueError(f"no Wilson interval for {errors} errors in {n} pairs")
    p = errors / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return max(0.0, (centre - half) / scale), min(1.0, (centre + half) / scale)


def owner_review(primary: list[dict], review: list[dict]) -> dict | None:
    """Compare the primary labels with the owner's, with a 95% Wilson interval.

    The error rate is the primary judge's labels against the owner's, not judge
    against judge. ``by_label`` counts the pairs and the errors of each of the primary
    judge's labels, with no rate. ``review`` must be a random draw. Return None when
    nothing was reviewed.
    """
    if not review:
        return None
    first = {pair["pair_id"]: pair["label"] for pair in primary}
    changed = sum(1 for pair in review if first[pair["pair_id"]] != pair["label"])
    low, high = wilson_interval(changed, len(review))
    by_label = {label: {"reviewed": 0, "errors": 0} for label in LABELS}
    for pair in review:
        given = first[pair["pair_id"]]
        by_label[given]["reviewed"] += 1
        by_label[given]["errors"] += given != pair["label"]
    return {
        "reviewed": len(review),
        "errors": changed,
        "wilson_95": [low, high],
        "by_label": by_label,
    }


def length_check(
    texts: list[str],
    tokens_with_prompt: Callable[[str], int],
    prompt_tokens: int,
    max_tokens: int,
) -> dict:
    """Return the limit, the prompt's tokens and the longest text's, or refuse.

    The same prompt is put on the interest and on the record, so every text is
    measured with it. No text is cut: one that is over the limit is an error, and so is
    a prompt that alone fills the limit. The errors give counts, never a text.
    """
    if prompt_tokens >= max_tokens:
        raise ValueError(
            f"the prompt alone is {prompt_tokens} tokens, limit {max_tokens}"
        )
    counts = [tokens_with_prompt(text) for text in texts]
    longest = max(counts, default=0)
    over = sum(count > max_tokens for count in counts)
    if over:
        raise ValueError(
            f"{over} of {len(counts)} texts are longer than {max_tokens} tokens with "
            f"the default prompt ({prompt_tokens} tokens) on them; "
            f"the longest has {longest}"
        )
    return {
        "max_tokens": max_tokens,
        "prompt_tokens": prompt_tokens,
        "longest_tokens": longest,
    }
