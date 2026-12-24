"""``summary.md``: one per round, with the result checkpoint's figures.

The label error stands beside the figures and the threshold, so that neither is read
without it. No record id, title or record's labels appears; the topic table names the
topics.
"""

from pathlib import Path

HEADINGS = {"validation": "validation", "held_out": "held-out"}


def _cell(run: dict, name: str) -> str:
    value = f"{run['figures'][name]:.4f}"
    if name not in run["intervals"]:
        return value
    low, high = run["intervals"][name]
    return f"{value} [{low:.4f}, {high:.4f}]"


def _label_error_note(estimate: dict | None) -> str:
    """Return the one line that stands beside the figures and the threshold."""
    if estimate is None:
        return "Label error: not measured in this round."
    return (
        "Label error, measured on the held-out records: "
        f"{estimate['errors']} of {estimate['n']}, rate {estimate['rate']:.4f}, "
        f"95% Wilson interval [{estimate['low']:.4f}, {estimate['upper']:.4f}]."
    )


def _result_lines(split: str, run: dict, topics: list[str], note: str) -> list[str]:
    lines = [
        "",
        f"## Result checkpoint, {HEADINGS[split]} ({run['n']} records)",
        "",
        note,
        "",
        "Intervals are 95%, from drawing records again. ``records`` counts those with",
        "the topic: with none, its figures of 0.0000 say nothing, and the macro means",
        "still count it as 0. A precision of 0.0000 can also mean that the model",
        "gave the topic to no record. With few records of a topic, many draws hold",
        "none, so the intervals of that topic and of the macro means lean low.",
        "``given`` counts the records that the model gave the topic, rightly or not.",
        "",
        "| topic | records | given | precision | recall | F1 |",
        "|---|---|---|---|---|---|",
    ]
    for topic in topics:
        cells = [_cell(run, f"{n}:{topic}") for n in ("precision", "recall", "f1")]
        counts = f"{run['cases'][topic]} | {run['given'][topic]}"
        lines.append(f"| {topic} | {counts} | {' | '.join(cells)} |")
    lines += [
        "",
        f"- overall macro F1: {_cell(run, 'macro_f1')}",
        f"- overall macro precision: {_cell(run, 'macro_precision')}",
        f"- overall macro recall: {_cell(run, 'macro_recall')}",
        f"- overall micro F1: {_cell(run, 'micro_f1')}",
        f"- overall precision (micro): {_cell(run, 'micro_precision')}",
        f"- overall recall (micro): {_cell(run, 'micro_recall')}",
        f"- share of topic results below the threshold: {_cell(run, 'share_below')}",
        "- records with no topic at or above it: "
        f"{int(run['figures']['rows_without_topic'])} of {run['n']}",
    ]
    return lines


def _spread_lines(info: dict, note: str) -> list[str]:
    lines = ["", "## Spread between seeds", ""]
    if info["checkpoints"] == 1:
        lines.append("- one checkpoint: the spread between seeds was not measured")
    elif not info["spread"]:
        lines.append("- not measured: not every checkpoint finished")
    for split, figures in info["spread"].items():
        lines += [
            "",
            f"### {HEADINGS[split]}, {info['checkpoints']} checkpoints",
            "",
            note,
            "",
            "| figure | mean | sd | min | max |",
            "|---|---|---|---|---|",
        ]
        for name, value in figures.items():
            lines.append(
                f"| {name} | {value['mean']:.4f} | {value['sd']:.4f} "
                f"| {value['min']:.4f} | {value['max']:.4f} |"
            )
    return lines


def _label_error_lines(estimate: dict) -> list[str]:
    return [
        "",
        "## Label error (held-out records)",
        "",
        "- counted: the records whose blind answer differed from the label file before "
        "anything was settled, as the owner's file marks them; the settled file lists "
        "the same records. Not checked: that the label file the marks were made from "
        "was the one from before the settling",
        f"- records that differ: {estimate['errors']} of {estimate['n']}, "
        f"rate {estimate['rate']:.4f}, 95% Wilson interval "
        f"[{estimate['low']:.4f}, {estimate['upper']:.4f}]",
    ]


def _read_note_lines(info: dict) -> list[str]:
    """Return the line that says where this run noted the held-out read, if it did."""
    place = info.get("read_note")
    if not place:
        return []
    return [f"- note of the held-out read, from the repository: {place}"]


def render_summary(info: dict) -> str:
    """Render the summary text from a plain dict (see ``harness.run_round``)."""
    note = _label_error_note(info["label_error"])
    near, total = info["near_in_train"]
    lines = [
        f"# Round {info['round_id']}: classifier",
        "",
        f"- held-out records: {info['held_out']}",
        *_read_note_lines(info),
        "- held-out records with a near repeat on the training side: "
        f"{near} of {total}",
        f"- result checkpoint: seed {info['result_seed']}, "
        f"weights {info['result_sha256']}",
        f"- chosen threshold: {info['threshold']}. {note}",
    ]
    if not info["results"]:
        lines += ["", "No run of the result checkpoint finished."]
    for split in info["result_failed"]:
        lines += [
            "",
            f"The result checkpoint's run on the {HEADINGS[split]} records failed.",
        ]
    for split, run in info["results"].items():
        lines += _result_lines(split, run, info["topics"], note)
    lines += _spread_lines(info, note)
    if info["label_error"]:
        lines += _label_error_lines(info["label_error"])
    lines += ["", "## Checks", ""]
    lines += [f"- {check_id}: {result}" for check_id, result in info["checks"]]
    if info.get("morning_report"):
        lines += ["", info["morning_report"].rstrip("\n")]
    return "\n".join(lines) + "\n"


def write_summary(path: str | Path, info: dict) -> str:
    """Write ``summary.md`` with LF line ends and return its text."""
    text = render_summary(info)
    Path(path).write_bytes(text.encode("utf-8"))
    return text
