"""Render benchmark result JSON files as markdown tables.

    python bench/report.py bench/results/v5/*.json
"""
import json
import sys
from collections import defaultdict

SUITES = {
    "desktop": ["note", "form", "grid", "list"],
    "browser (local pages)": ["shop", "wiki", "booking", "kanban"],
    "real websites": ["google", "github", "gh-issues", "wikipedia", "hn"],
}


def main(paths):
    rows = [r for p in paths for r in json.load(open(p))]
    by_model = defaultdict(list)
    for r in rows:
        by_model[r["model"]].append(r)

    print("| model | suite | mode | success | mean time | model calls | median first-action latency |")
    print("|---|---|---|---|---|---|---|")
    for model, rs in by_model.items():
        for suite, tasks in SUITES.items():
            for mode in ("dive", "classic"):
                sel = [r for r in rs if r["task"] in tasks and r["mode"] == mode]
                if not sel:
                    continue
                ok = sum(r["success"] for r in sel)
                secs = [r["seconds"] for r in sel if r["seconds"]]
                calls = sum(r["model_calls"] or 0 for r in sel)
                lat = sorted(r["median_first_action_s"] for r in sel if r["median_first_action_s"])
                print(f"| {model} | {suite} | **{mode}** | {ok}/{len(sel)} | {sum(secs) / max(1, len(secs)):.1f} s "
                      f"| {calls} | {lat[len(lat) // 2] if lat else 0:.2f} s |")

    print()
    print("<details><summary>Per-task results</summary>\n")
    print("| model | task | mode | ok | seconds | model calls | actions | time in model / actions / settling |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['model']} | {r['task']} | {r['mode']} | {'✓' if r['success'] else '✗'} | {r['seconds']} "
              f"| {r['model_calls']} | {r['actions']} | {r.get('model_s')} / {r.get('act_s')} / {r.get('settle_s')} s |")
    print("\n</details>")


if __name__ == "__main__":
    main(sys.argv[1:])
