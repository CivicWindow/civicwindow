"""Write the top list: the baseline model's best records for each interest.

    python -m ml.evaluation.relevance.top_list check --seed 1
    python -m ml.evaluation.relevance.top_list write --corpus CORPUS --seed 1 --out TOP

``check`` loads the model once, embeds one made-up sentence and prints the length limit.
It reads no record. ``write`` embeds the interests and the title of every corpus record
that has one, and lists the best records of each interest, best first. A title over the
limit stops the command before anything is embedded.

The list holds ids and no title. It tells how a pair was found, so nobody who judges
the pairs may see it.
"""

import argparse
import sys

from ml.evaluation.relevance import interests, pair_loop, pairs, rank, ranking
from ml.labelling import join_items

# make_pairs takes the first five. The others are spare, for a record that it refuses.
KEEP = 10
SAMPLE = "A made-up notice about a bus stop."


def titles_of(corpus: dict[str, dict]) -> dict[str, str]:
    """Return the title of every record that has one, by source id."""
    return {
        source_id: row["title"]
        for source_id, row in corpus.items()
        if isinstance(row["title"], str) and row["title"].strip()
    }


def rank_records(titles: dict[str, str], embed: rank.Embed, keep: int = KEEP) -> list:
    """Return the best ``keep`` records of each interest as rows, best first.

    Equal scores stand in the order of the source id.
    """
    vectors = {source_id: embed(title) for source_id, title in titles.items()}
    rows = []
    for name, text in interests.as_pairs():
        query = embed(text)
        scored = sorted(
            (-ranking.cosine(query, vector), source_id)
            for source_id, vector in vectors.items()
        )
        rows.extend({"interest_id": name, "source_id": i} for _, i in scored[:keep])
    return rows


def main(argv: list[str] | None = None) -> int:
    """Check the model or write the list. Exit 0 when done, 1 with the error."""
    parser = argparse.ArgumentParser(description="Write the model's top records.")
    steps = parser.add_subparsers(dest="step", required=True)
    check = steps.add_parser("check", help="load the model and print its limit")
    write = steps.add_parser("write", help="write the top list")
    for step in (check, write):
        step.add_argument("--seed", type=int, required=True)
    write.add_argument("--corpus", required=True)
    write.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    corpus, titles, lines = {}, {}, []
    try:
        if args.step == "write":
            corpus, digest = join_items.read_rows(
                args.corpus, "corpus", pairs.RECORD_FIELDS
            )
            titles = titles_of(corpus)
            lines.append(f"corpus sha256: {digest}")
            lines.append(f"records: {len(corpus)}")
            lines.append(f"records without a title: {len(corpus) - len(titles)}")
        embed, model, fit = rank.load_baseline(args.seed)
        texts = {text for _, text in interests.as_pairs()} | set(titles.values())
        lengths = ranking.length_check(sorted(texts), *fit)
        lines.append(f"model sha256: {model['sha256']}")
        lines.extend(f"{name}: {number}" for name, number in lengths.items())
        if args.step == "write":
            count = pair_loop.write_pairs(rank_records(titles, embed), args.out)
            lines.append(f"OK: {count} lines")
        else:
            lines.append(f"OK: a vector of {len(embed(SAMPLE))} numbers")
    except (OSError, ValueError, ImportError, join_items.JoinError) as error:
        print(error, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
