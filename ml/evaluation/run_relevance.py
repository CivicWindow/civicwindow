"""Run one relevance command from the ml folder.

    python evaluation/run_relevance.py STEP [the arguments of that step]

The commands import the package ml, so the root of the repository has to be on the
import path. This script puts it there and hands the arguments on unchanged.
"""

import importlib
import sys
from pathlib import Path

STEPS = (
    "top_list",
    "near_list",
    "make_pairs",
    "sheet",
    "judge_record",
    "judgments",
    "owner_sheet",
    "public_pairs",
    "rank",
)


def main(argv: list[str] | None = None) -> int:
    """Run the step and return its exit code, or 1 for an unknown step."""
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] not in STEPS:
        print(f"the first argument must be one of {', '.join(STEPS)}", file=sys.stderr)
        return 1
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    module = importlib.import_module(f"ml.evaluation.relevance.{args[0]}")
    return module.main(args[1:])


if __name__ == "__main__":
    sys.exit(main())
