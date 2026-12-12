"""Dev harness: diff a generated sample run against the worked sample output.

Usage: ``python3 code/tools/compare_sample.py [--csv PATH]``
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from code import config  # noqa: E402
from code.agent import run  # noqa: E402
from code.data.loader import load_dataset  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default=None)
    args = parser.parse_args()
    path = Path(args.csv) if args.csv else config.REPO_ROOT / "sample_output_generated.csv"
    run(config.RunOptions(requests_csv=config.SAMPLE_REQUESTS_CSV, output_csv=path,
                          sample_mode=True, trace=False))
    ds = load_dataset(config.SAMPLE_REQUESTS_CSV, sample_mode=True)
    with config.SAMPLE_OUTPUT_CSV.open(newline="", encoding="utf-8") as handle:
        gold = {row["case_id"]: row for row in csv.DictReader(handle)}
    with path.open(newline="", encoding="utf-8") as handle:
        got = {row["case_id"]: row for row in csv.DictReader(handle)}
    diffs = 0
    for case_id in sorted(gold):
        g, m = gold[case_id], got.get(case_id)
        if m is None:
            print(f"{case_id}: MISSING")
            diffs += 1
            continue
        ga = json.loads(g["allocations_json"])
        ma = json.loads(m["allocations_json"])
        if ga != ma:
            print(f"{case_id}: alloc gold={ga} got={ma}")
            diffs += 1
        if abs(float(g["unallocated_budget_usd"]) - float(m["unallocated_budget_usd"])) > 0.02:
            print(f"{case_id}: unalloc gold={g['unallocated_budget_usd']} got={m['unallocated_budget_usd']}")
            diffs += 1
        gm = {(r["ad_variant_id"], r["scope"]["scope_id"]): r for r in json.loads(g["decision_metrics_json"])}
        mm = {(r["ad_variant_id"], r["scope"]["scope_id"]): r for r in json.loads(m["decision_metrics_json"])}
        if set(gm) != set(mm):
            print(f"{case_id}: pairs gold_only={sorted(set(gm) - set(mm))} got_only={sorted(set(mm) - set(gm))}")
            diffs += 1
        for key in set(gm) & set(mm):
            for side in ("primary", "secondary"):
                gv, mv = gm[key][side]["value"], mm[key][side]["value"]
                if (gv is None) != (mv is None) or (gv is not None and abs(gv - mv) > 0.011):
                    print(f"{case_id}: {key} {side} gold={gv} got={mv}")
                    diffs += 1
            if gm[key]["secondary"]["meets_limit"] != mm[key]["secondary"]["meets_limit"]:
                print(f"{case_id}: {key} meets_limit gold={gm[key]['secondary']['meets_limit']} "
                      f"got={mm[key]['secondary']['meets_limit']}")
                diffs += 1
    print(f"cases={len(gold)} diffs={diffs}")
    return 1 if diffs else 0


if __name__ == "__main__":
    raise SystemExit(main())
