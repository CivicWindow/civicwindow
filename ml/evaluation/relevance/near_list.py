"""Write the near list: the topic of an interest, but another place, time or body.

    python -m ml.evaluation.relevance.near_list --corpus CORPUS --seed 41 --out NEAR

A fixed rule finds the records. No person and no model picks one. A record is listed for
an interest if the word rules of ml/labelling give it the interest's topic, and

- it comes from another government than the one the interest is about, which makes the
  place or the body another one, or
- it comes from that government, the interest names a year, and the title names other
  years only.

A judge sees the government and the title, so the rule uses nothing else that a judge
would not see. The records of the two kinds stand in turn, each in an order set by the
seed. The labels come from judging, never from this rule.

The list holds ids and no title. It tells how a pair was found, so nobody who judges
the pairs may see it.
"""

import argparse
import itertools
import re
import sys

from ml.evaluation.relevance import interests, judgments, pair_loop, pairs, top_list
from ml.labelling import join_items, weak_labels

# The government that each interest is about, by its name in the corpus. i12 names a
# school board and no place, and the corpus has one school district.
HOME = {
    "i01": "austintexas",
    "i02": "seattle",
    "i03": "charlottenc",
    "i04": "atlantaga",
    "i05": "madison",
    "i06": "seattle",
    "i07": "miamidade",
    "i08": "austintexas",
    "i09": "wake",
    "i10": "harriscountytx",
    "i11": "houstonisd",
    "i12": "houstonisd",
    "i13": "seminolecountyfl",
    "i14": "madison",
    "i15": "charlottenc",
}
# The year that an interest names.
YEARS = {"i06": "2026", "i08": "2026", "i09": "2026"}
YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")


def near_records(
    titles: dict[str, str],
    clients: dict[str, str],
    topics: dict[str, list[str]],
    interest: dict,
    seed: int,
) -> list[str]:
    """Return the source ids that the rule finds for one interest.

    ``titles``, ``clients`` and ``topics`` are given by source id.
    """
    name = interest["interest_id"]
    other_time, other_place = [], []
    for source_id in sorted(
        titles, key=lambda i: judgments.seeded_key(seed, "near", name, i)
    ):
        if interest["topic"] not in topics[source_id]:
            continue
        if clients[source_id] != HOME[name]:
            other_place.append(source_id)
        elif name in YEARS:
            years = YEAR.findall(titles[source_id])
            if years and YEARS[name] not in years:
                other_time.append(source_id)
    turns = itertools.zip_longest(other_time, other_place)
    return [i for i in itertools.chain.from_iterable(turns) if i is not None]


def main(argv: list[str] | None = None) -> int:
    """Write the list. Exit 0 when it is written, 1 with the error."""
    parser = argparse.ArgumentParser(description="Write the near-match candidates.")
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        corpus, digest = join_items.read_rows(
            args.corpus, "corpus", pairs.RECORD_FIELDS
        )
        rules, rules_digest = weak_labels.read_rules(weak_labels.DEFAULT_RULES)
        titles = top_list.titles_of(corpus)
        clients = {i: corpus[i]["client"] for i in titles}
        topics = {
            i: weak_labels.label_record(corpus[i], rules)["labels"] for i in titles
        }
        rows, lines = [], []
        for interest in interests.INTERESTS:
            name = interest["interest_id"]
            found = near_records(titles, clients, topics, interest, args.seed)
            rows.extend({"interest_id": name, "source_id": i} for i in found)
            lines.append(f"{name}: {len(found)} records")
        count = pair_loop.write_pairs(rows, args.out)
    except (
        OSError,
        ValueError,
        join_items.JoinError,
        weak_labels.WeakLabelError,
    ) as error:
        print(error, file=sys.stderr)
        return 1
    print("\n".join(lines))
    print(f"corpus sha256: {digest}")
    print(f"rules sha256: {rules_digest}")
    print(f"OK: {count} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
