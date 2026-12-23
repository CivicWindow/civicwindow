"""The ranking command: offline, seeded, with the model's hash in the output.

    python -m ml.evaluation.relevance.rank --judgments PRIMARY --second SECOND
        [--review FILE --batch-size N --batch-seed S] --seed 1 --out report.json

The baseline is the unadapted embedding model, loaded by ``ml/conversion``'s own
``load_gemma`` from its local source folder. Nothing is downloaded. To run, the
command needs ``ml.conversion.convert_models``, which ``load_baseline`` imports, the
packages of the optional ``conversion`` extra, which install on Linux only, and the
model files in ``ml/checkpoints/L110/source/embeddinggemma-2/``. The judgment checks
and the metrics do not need these.

The second judge is required in every run and labels every pair. Without that judge's
file the command stops before it loads the model, and a file that leaves out a pair is
refused; no report is written in either case. The second judge only flags
disagreements and is never a label source; its agreement with the primary judge is
always in the report. The judge is a value in each file's ``judge_id``, not a name in
this code. The embedding model's default prompt is put on both the interest and the
record, so the command measures each text with that prompt on it, before it embeds any,
and refuses a run with a text over the model's limit. No text is cut. The limit is
MAX_TOKENS, the context window that the model card states.

The owner's review holds a random batch and every pair that the two judges labelled
differently. The command works out both groups from the judges' files and from the
size and the seed of the batch, and refuses a review with other pairs. The owner's
label counts in both groups. The error rate comes from the batch alone, because the
disagreements are not a random draw. The batch is drawn by the first judge's label
(see ``ranking.owner_groups``), and the report also counts it by that label.

The options --interests, --pairs-per-interest, --min-pairs and --min-near-match are
only printed and written into the report, marked PROPOSED. They draw nothing and
change no pair, and no pass or fail rides on them.
"""

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from ml.evaluation.relevance import interests, judgments, ranking

Embed = Callable[[str], Sequence[float]]
# What identifies the length limit: tokens of a text with the default prompt on it, the
# tokens of the prompt alone, and the model's limit.
Fit = tuple[Callable[[str], int], int, int]
# The Context Window row in the card of the pinned model, README.md in its folder.
MAX_TOKENS = 8192
SIDES = ("interest_text", "record_text")
# The proposed values: option name, type and default. The final values are not set.
PROPOSED = (
    ("interests", int, 15),
    ("pairs_per_interest", int, 12),
    ("min_pairs", int, 150),
    ("min_near_match", int, 30),
)


def sha256_file(path: str | Path) -> str:
    """Return the sha256 of a file, read in chunks."""
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def load_baseline(seed: int) -> tuple[Embed, dict, Fit]:
    """Return the embedding function, what identifies the model and its length limit."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    import torch

    from ml.conversion import convert_models

    torch.manual_seed(seed)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    encoder = convert_models.load_gemma()
    weights = convert_models.source_folder(convert_models.GEMMA) / "model.safetensors"
    name = encoder.default_prompt_name
    prompt = encoder.prompts.get(name, "") if name else ""

    def with_prompt(text: str) -> int:
        """Count the tokens of a text with the default prompt on it."""
        return len(encoder.tokenizer(prompt + text)["input_ids"])

    model = {
        "name": convert_models.GEMMA,
        "sha256": sha256_file(weights),
        "prompt_name": name,
    }
    fit = (with_prompt, with_prompt(""), MAX_TOKENS)
    return (lambda text: encoder.encode(text).tolist()), model, fit


def run(
    primary: list[dict],
    review: list[dict],
    second: list[dict],
    embed: Embed,
    seed: int,
    fit: Fit | None = None,
    batch: tuple[int, int] | None = None,
) -> dict:
    """Embed each text once, score every pair and compute the figures.

    A text over the length limit is refused before any text is embedded. ``batch`` is
    the size and the seed of the owner's random batch: the review must then hold that
    batch and every disagreement, and the error rate comes from the batch alone.
    Without it, the whole review is taken as a random draw.
    """
    if not second:
        raise ValueError("the second judge's file is required")
    errors = judgments.overlap_errors(primary, review)
    errors += judgments.second_errors(primary, second)
    if errors:
        raise ValueError("; ".join(errors))
    drawn = {pair["pair_id"] for pair in review}
    if batch:
        ids, disputed = ranking.owner_groups(primary, second, *batch)
        wanted = {*ids, *disputed}
        if drawn != wanted:
            raise ValueError(
                f"the review lacks {len(wanted - drawn)} pairs of the two groups "
                f"and has {len(drawn - wanted)} others"
            )
        drawn = set(ids)
    check = None
    if fit:
        texts = {pair[side] for pair in primary for side in SIDES}
        check = ranking.length_check(sorted(texts), *fit)
    vectors: dict[str, Sequence[float]] = {}

    def vector(text: str) -> Sequence[float]:
        """Return the text's vector, embedding it on first use."""
        if text not in vectors:
            vectors[text] = embed(text)
        return vectors[text]

    scores = {}
    for pair in primary:
        query, record = vector(pair["interest_text"]), vector(pair["record_text"])
        scores[pair["pair_id"]] = ranking.cosine(query, record)
    # The label path reads the primary file and the owner's review only.
    labels = ranking.final_labels(primary, review)
    report = ranking.evaluate(primary, labels, scores, seed)
    report["seed"] = seed
    report["interest_format"] = interests.STATUS
    report["pairs"] = len(primary)
    report["near_match_pairs"] = sum(1 for v in labels.values() if v == "near_match")
    report["reviewed_pairs"] = len(review)
    report["owner_batch"] = {"size": batch[0], "seed": batch[1]} if batch else None
    report["owner_review"] = ranking.owner_review(
        primary, [pair for pair in review if pair["pair_id"] in drawn]
    )
    report["owner_disagreements"] = ranking.settled_disagreements(
        primary, second, review
    )
    report["agreement"] = ranking.agreement(primary, second)
    report["flags"] = ranking.disagreement_flags(primary, second)
    report["judges"] = {
        name: sorted({pair["judge_id"] for pair in pairs})
        for name, pairs in (
            ("primary", primary),
            ("second", second),
            ("review", review),
        )
        if pairs
    }
    report["length_check"] = check
    report["scores"] = scores
    return report


def figure(value: float | None, n: int) -> str:
    """Return a figure to 4 places with its count, or "undefined" with the count."""
    if value is None:
        return f"undefined (n={n})"
    return f"{value:.4f} (n={n})"


def summary_lines(report: dict) -> list[str]:
    """Return the lines the command prints: headline, figures, flags and plan."""
    head, at = ranking.HEADLINE
    lines = [f"headline: {head} {at}={report['mean'][head][at]:.4f}"]
    for name in ("strict", "lenient"):
        values = report["mean"][name].items()
        lines.append(f"{name}: " + " ".join(f"{k}={v:.4f}" for k, v in values))
    agreed = report["agreement"]
    n = agreed["overlap_pairs"]
    lines.append(f"agreement: {figure(agreed['percent_agreement'], n)}")
    lines.append(f"kappa: {figure(agreed['cohen_kappa'], n)}")
    lines.append(f"flags: {len(report['flags'])} of {n}")
    owner = report["owner_review"]
    if owner:
        low, high = owner["wilson_95"]
        lines.append(
            f"owner review: {owner['errors']} errors in {owner['reviewed']}, "
            f"95% Wilson {low:.4f} to {high:.4f}"
        )
        counts = ", ".join(
            f"{label} {c['errors']} of {c['reviewed']}"
            for label, c in owner["by_label"].items()
        )
        lines.append(f"owner gave another label, by the first judge's: {counts}")
    else:
        lines.append("owner review: none")
    settled = report["owner_disagreements"]
    if settled:
        lines.append(
            f"disagreements reviewed: {settled['reviewed']}, "
            f"owner as primary {settled['as_primary']}, "
            f"as second {settled['as_second']}, as neither {settled['as_neither']}"
        )
    lines.append(f"interest format: {report['interest_format']}")
    plan = report.get("run_parameters", {})
    if plan:
        values = " ".join(f"{k}={v}" for k, v in plan.items() if k != "status")
        lines.append(f"run parameters ({plan['status']}): {values}")
    return lines


def main(argv: list[str] | None = None) -> int:
    """Write the report; exit 1 with the reason when an input is refused."""
    parser = argparse.ArgumentParser(description="Rank judged records by interest.")
    parser.add_argument("--judgments", required=True)
    parser.add_argument("--second", required=True)
    parser.add_argument("--review")
    parser.add_argument("--batch-size", type=int, help="the size of the owner's batch")
    parser.add_argument("--batch-seed", type=int, help="the seed that drew the batch")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", required=True)
    for name, kind, default in PROPOSED:
        option = "--" + name.replace("_", "-")
        parser.add_argument(option, type=kind, default=default, help="PROPOSED")
    args = parser.parse_args(argv)
    batch = (args.batch_size, args.batch_seed)
    if any((value is None) != (args.review is None) for value in batch):
        parser.error("--review, --batch-size and --batch-seed go together")
    try:
        primary = judgments.load(args.judgments)
        review = judgments.load(args.review) if args.review else []
        second = judgments.load(args.second)
        embed, model, fit = load_baseline(args.seed)
        groups = batch if args.review else None
        report = run(primary, review, second, embed, args.seed, fit, groups)
    except (OSError, ValueError, ImportError) as error:
        print(error, file=sys.stderr)
        return 1
    report["model"] = model
    plan = {name: getattr(args, name) for name, _, _ in PROPOSED}
    report["run_parameters"] = {"status": "PROPOSED", **plan}
    report["input_sha256"] = {
        name: sha256_file(path)
        for name, path in (
            ("judgments", args.judgments),
            ("review", args.review),
            ("second", args.second),
        )
        if path
    }
    text = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    Path(args.out).write_bytes(text.encode("utf-8"))
    for line in summary_lines(report):
        print(line)
    print(f"model sha256: {model['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
