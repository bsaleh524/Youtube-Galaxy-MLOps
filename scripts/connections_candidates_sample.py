"""Draw candidate mentions from the real dump for hand-labelling the connections test set (Plan 9).

Not part of the pipeline. Prints YAML items (label blank) to --out, which belongs outside the repo:

    uv run python -m scripts.connections_candidates_sample --n 400 --seed 9 --out <scratch file>

Stratified: ~35% sentences with collab/group/co-host words, ~35% with conflict words (collect() has
already dropped drama sections, so these are conflicts described elsewhere), ~30% random; plus every
candidate between the known pairs (VanossGaming's crew, Markiplier with Bob/Wade, H3h3Productions with
Jordan B Peterson / Keffals / HasanAbi, Mini Ladd with Terroriser). --all-out also writes every
candidate as JSON lines, for searching while labelling.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from dataclasses import asdict
from pathlib import Path

import yaml

from pipeline.connections_candidates import Mention, collect, load_config
from pipeline.snapshot import load_current
from pipeline.wikidump import iter_pages

DUMP = Path("data/dumps/x/20261124-cc194de3/youtube_pages_current.xml")
COLLAB = re.compile(
    r"collab|together|\bgroup|\bcrew|\bmember|co-?host|podcast|friend|roommate|lived with|\bduo\b"
    r"|\bfeat|\bjoined|\bband\b|\bteam\b|alongside|partner|girlfriend|boyfriend|married|\bwith\b",
    re.IGNORECASE,
)
CONFLICT = re.compile(
    r"respond|called out|call(?:ing)? out|criticis|criticiz|critic|expos|\bdiss|\bsued|\bsue\b"
    r"|lawsuit|accus|attack|insult|mock|roast|feud|beef|slam|conflict|fight|argument|copyright"
    r"|\bstrike|apolog|drama|controvers|hate|rival|\bvs\.?\b|versus|against|bully|harass|claim",
    re.IGNORECASE,
)
# Known pairs: (creator, partner title pattern). Every candidate either way between them is drawn.
KNOWN = [
    ("VanossGaming", r".*"),
    ("Markiplier", r"Bob|Wade|Muyskerm|LordMinion|Ethan|Crankgameplays|Tyler"),
    ("H3h3Productions", r"Jordan|Peterson|Keffals|Hasan|Ethan|Hila"),
    ("Mini Ladd", r"Terroriser|Vanoss"),
]


def is_known(m: Mention) -> bool:
    for name, partner in KNOWN:
        for a, b in ((m.src_title, m.dst_title), (m.dst_title, m.src_title)):
            if a == name and re.search(partner, b, re.IGNORECASE):
                return True
    return False


def sample(mentions: list[Mention], n: int, seed: int) -> list[tuple[str, Mention]]:
    rng = random.Random(seed)
    known = [m for m in mentions if is_known(m)]
    rest = [m for m in mentions if not is_known(m)]
    conflict = [m for m in rest if CONFLICT.search(m.sentence)]
    collab = [m for m in rest if COLLAB.search(m.sentence) and not CONFLICT.search(m.sentence)]
    picked: list[tuple[str, Mention]] = [("known", m) for m in known]
    seen = set(known)
    for stratum, pool, share in (("conflict", conflict, 0.35), ("collab", collab, 0.35), ("random", rest, 0.30)):
        pool = [m for m in pool if m not in seen]
        chosen = rng.sample(pool, min(len(pool), round(n * share)))
        seen.update(chosen)
        picked += [(stratum, m) for m in chosen]
    return picked


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--seed", type=int, default=9)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--all-out", type=Path)
    ap.add_argument("--dump", type=Path, default=DUMP)
    ap.add_argument("--raw", type=Path, default=Path("data/raw"))
    args = ap.parse_args(argv)

    records, _ = load_current(args.raw)
    live = {r["title"]: r["id"] for r in records if r["wiki_status"] == "live"}
    urls = {r["id"]: r["url"] for r in records}
    mentions = collect(iter_pages(args.dump), live, load_config())
    print(f"{len(mentions)} candidates", file=sys.stderr)
    if args.all_out:
        args.all_out.write_text("".join(json.dumps(asdict(m)) + "\n" for m in mentions), encoding="utf-8")
    items = [
        {**asdict(m), "label": None, "source": urls[m.src], "stratum": stratum}
        for stratum, m in sample(mentions, args.n, args.seed)
    ]
    args.out.write_text(yaml.safe_dump(items, sort_keys=False, allow_unicode=True, width=200), encoding="utf-8")
    print(f"{len(items)} items -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
