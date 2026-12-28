"""Turns the saved records of a bench run into the result tables.

    python -m evals.score --records PATH/test/records --write results/test

Writes summary.json and summary.md into the folder given by --write.
"""
import argparse
import collections
import glob
import json
import os

from evals import stats
from investigator.memo import NO_FAULT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYSTEM_ORDER = ["no_tools", "tools", "tools_runbook"]
MODEL_ORDER = ["haiku", "sonnet", "opus"]


def load(records_dir):
    records = []
    for path in sorted(glob.glob(os.path.join(records_dir, "*.json"))):
        with open(path) as f:
            records.append(json.load(f))
    return records


def lookup_floor(cases, score_on):
    """A rule with no model: the most common cause in the tune half for each alert metric and direction."""
    def key(case):
        return (case["alert"]["metric"], case["alert"]["change"] > 0)

    seen = collections.defaultdict(collections.Counter)
    for case in cases:
        if case["split"] == "tune":
            seen[key(case)][case["cause"]] += 1
    # ties go to the first cause in alphabetical order
    rule = {k: sorted(v.items(), key=lambda item: (-item[1], item[0]))[0][0] for k, v in seen.items()}
    right = sum(rule.get(key(case)) == case["cause"] for case in score_on)
    return {"right": right, "n": len(score_on)}


def config_order(config):
    system, model = config
    return (MODEL_ORDER.index(model) if model in MODEL_ORDER else 9, SYSTEM_ORDER.index(system) if system in SYSTEM_ORDER else 9)


def summarise(records, cases=None):
    by_config = collections.defaultdict(dict)
    for record in records:
        by_config[(record["system"], record["model_short"])][record["case_id"]] = record
    configs = sorted(by_config, key=config_order)

    rows = []
    for config in configs:
        runs = list(by_config[config].values())
        n = len(runs)
        right = sum(r["right"] for r in runs)
        low, high = stats.wilson(right, n)
        no_fault = [r for r in runs if r["truth"] in NO_FAULT]
        blamed = sum(1 for r in no_fault if r["memo"] and r["memo"]["cause"] not in NO_FAULT)
        with_evidence = [r for r in runs if r.get("review")]
        items = [c for r in with_evidence for c in r["review"]["checks"]]
        row = {
            "system": config[0], "model": config[1], "n": n, "right": right,
            "accuracy": right / n, "low": low, "high": high,
            "no_memo": sum(1 for r in runs if not r["memo"]),
            "no_fault_cases": len(no_fault), "false_blame": blamed,
            "memos_with_evidence": len(with_evidence),
            "memos_all_numbers_confirmed": sum(1 for r in with_evidence if r["review"]["numbers_ok"]),
            "right_and_confirmed": sum(1 for r in with_evidence if r["right"] and r["review"]["numbers_ok"]),
            "evidence_items": len(items), "evidence_items_confirmed": sum(1 for c in items if c["ok"]),
            "mean_queries": sum(r["queries"] for r in runs) / n,
            "mean_model_calls": sum(r["turns"] for r in runs) / n,
            "mean_usd": sum(r["usd"] for r in runs) / n,
            "total_usd": sum(r["usd"] for r in runs),
            "mean_seconds": sum(r.get("seconds", 0) for r in runs) / n,
            "tokens": {name: sum(r.get("tokens", {}).get(name, 0) for r in runs) for name in
                       ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")},
        }
        rows.append(row)

    def compare(first, second):
        a, b = by_config.get(first), by_config.get(second)
        if not a or not b:
            return None
        shared = sorted(set(a) & set(b))
        only_first = sum(1 for c in shared if a[c]["right"] and not b[c]["right"])
        only_second = sum(1 for c in shared if b[c]["right"] and not a[c]["right"])
        return {"first": list(first), "second": list(second), "cases": len(shared),
                "first_right": sum(a[c]["right"] for c in shared), "second_right": sum(b[c]["right"] for c in shared),
                "only_first_right": only_first, "only_second_right": only_second,
                "p": stats.mcnemar_exact(only_first, only_second)}

    pairs = []
    models = [m for m in MODEL_ORDER if any(c[1] == m for c in configs)]
    for model in models:
        pairs += [compare(("tools", model), ("no_tools", model)),
                  compare(("tools_runbook", model), ("tools", model)),
                  compare(("tools_runbook", model), ("no_tools", model))]
    for small, large in zip(models, models[1:]):
        pairs.append(compare(("tools_runbook", large), ("tools_runbook", small)))
    pairs = [p for p in pairs if p]

    causes = sorted({r["truth"] for r in records})
    by_cause = {}
    for cause in causes:
        by_cause[cause] = {}
        for config in configs:
            runs = [r for r in by_config[config].values() if r["truth"] == cause]
            by_cause[cause]["/".join(config)] = [sum(r["right"] for r in runs), len(runs)]

    out = {"configs": rows, "pairs": pairs, "by_cause": by_cause}
    if cases:
        ids = {r["case_id"] for r in records}
        out["lookup_floor"] = lookup_floor(cases, [c for c in cases if c["id"] in ids])
    return out


def percent(k, n):
    return f"{100 * k / n:.0f}%" if n else "n/a"


def to_markdown(summary):
    lines = ["| System | Model | Right cause | 95% interval | False blame | All numbers confirmed | Queries | Cost per run |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in summary["configs"]:
        confirmed = f"{r['memos_all_numbers_confirmed']} of {r['memos_with_evidence']}" if r["memos_with_evidence"] else "n/a"
        lines.append(
            f"| {r['system']} | {r['model']} | {r['right']} of {r['n']} ({percent(r['right'], r['n'])}) | "
            f"{100 * r['low']:.0f}% to {100 * r['high']:.0f}% | {r['false_blame']} of {r['no_fault_cases']} | "
            f"{confirmed} | {r['mean_queries']:.1f} | ${r['mean_usd']:.4f} |")
    if "lookup_floor" in summary:
        f = summary["lookup_floor"]
        lines += ["", f"Lookup table by alert metric and direction, no model: {f['right']} of {f['n']} ({percent(f['right'], f['n'])})."]
    if summary["pairs"]:
        lines += ["", "| Comparison on the same cases | Right | Only the first right | Only the second right | p (exact McNemar) |",
                  "|---|---:|---:|---:|---:|"]
        for p in summary["pairs"]:
            lines.append(f"| {p['first'][0]} ({p['first'][1]}) against {p['second'][0]} ({p['second'][1]}) | "
                         f"{p['first_right']} against {p['second_right']} of {p['cases']} | "
                         f"{p['only_first_right']} | {p['only_second_right']} | {p['p']:.3f} |")
    names = list(next(iter(summary["by_cause"].values()))) if summary["by_cause"] else []
    if names:
        lines += ["", "| Cause | " + " | ".join(n.replace("/", " ") for n in names) + " |", "|---|" + "---:|" * len(names)]
        for cause, cells in summary["by_cause"].items():
            lines.append(f"| {cause} | " + " | ".join(f"{cells[n][0]} of {cells[n][1]}" for n in names) + " |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", required=True, help="folder with the record files of one phase")
    parser.add_argument("--write", default=None, help="folder for summary.json and summary.md")
    parser.add_argument("--cases", default=os.path.join(ROOT, "bench", "cases.json"))
    args = parser.parse_args()
    records = load(args.records)
    if not records:
        raise SystemExit(f"No records in {args.records}")
    with open(args.cases) as f:
        cases = json.load(f)
    summary = summarise(records, cases)
    text = to_markdown(summary)
    print(text)
    if args.write:
        os.makedirs(args.write, exist_ok=True)
        with open(os.path.join(args.write, "summary.json"), "w") as f:
            json.dump(summary, f, indent=1)
            f.write("\n")
        with open(os.path.join(args.write, "summary.md"), "w") as f:
            f.write(text)


if __name__ == "__main__":
    main()
