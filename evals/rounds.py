"""Puts several runs of one system over the same cases next to each other.

    python -m evals.rounds --write results/tune first=PATH/round1/tune/records first_again=PATH/round2/tune/records

Each argument is NAME=FOLDER. The tables show how often each run was right, and
every case that at least one run got wrong. Two runs with the same runbook show
how much the answers change by themselves.
"""
import argparse
import json
import os

from evals import score
from investigator.memo import NO_FAULT


def pick(records_dir, system, model):
    return {r["case_id"]: r for r in score.load(records_dir) if r["system"] == system and r["model_short"] == model}


def compare(runs):
    """`runs` is a dict of name -> {case id: record}. All runs must hold the same cases."""
    ids = sorted(next(iter(runs.values())))
    for name, records in runs.items():
        if sorted(records) != ids:
            raise SystemExit(f"{name} does not hold the same cases as the first run")
    rows = []
    for name, records in runs.items():
        no_fault = [r for r in records.values() if r["truth"] in NO_FAULT]
        rows.append({
            "run": name, "commit": next(iter(records.values()))["commit"], "cases": len(ids),
            "right": sum(r["right"] for r in records.values()),
            "false_blame": sum(1 for r in no_fault if r["memo"] and r["memo"]["cause"] not in NO_FAULT), "no_fault_cases": len(no_fault),
            "numbers_confirmed": sum(1 for r in records.values() if r.get("review") and r["review"]["numbers_ok"]),
        })
    wrong = []
    for case in ids:
        if not all(records[case]["right"] for records in runs.values()):
            wrong.append({"case": case, "cause": next(iter(runs.values()))[case]["truth"],
                          "said": {name: "right" if records[case]["right"] else (records[case]["memo"] or {}).get("cause", "no memo")
                                   for name, records in runs.items()}})
    names = list(runs)
    changed = [{"runs": [a, b], "same_commit": rows[i]["commit"] == rows[i + 1]["commit"],
                "cases": [c for c in ids if runs[a][c]["right"] != runs[b][c]["right"]]}
               for i, (a, b) in enumerate(zip(names, names[1:]))]
    return {"runs": rows, "ever_wrong": wrong, "changed": changed}


def to_markdown(out):
    lines = ["| Run | Commit | Right cause | False blame | All numbers confirmed |", "|---|---|---:|---:|---:|"]
    for r in out["runs"]:
        lines.append(f"| {r['run']} | `{r['commit'][:7]}` | {r['right']} of {r['cases']} | {r['false_blame']} of {r['no_fault_cases']} | "
                     f"{r['numbers_confirmed']} of {r['cases']} |")
    names = [r["run"] for r in out["runs"]]
    lines += ["", "Every case that at least one run got wrong, and what the memo said:", "",
              "| Case | Cause | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    for w in out["ever_wrong"]:
        lines.append(f"| {w['case']} | {w['cause']} | " + " | ".join(w["said"][n] for n in names) + " |")
    lines += ["", "| Two runs | Same runbook | Cases that changed between right and wrong |", "|---|---|---:|"]
    for c in out["changed"]:
        lines.append(f"| {c['runs'][0]}, {c['runs'][1]} | {'yes' if c['same_commit'] else 'no'} | {len(c['cases'])} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", metavar="NAME=FOLDER", help="a records folder of evals.run_bench and a name for it")
    parser.add_argument("--system", default="tools_runbook")
    parser.add_argument("--model", default="haiku")
    parser.add_argument("--write", default=None, help="folder for rounds.md and rounds.json")
    args = parser.parse_args()
    out = compare({name: pick(folder, args.system, args.model) for name, folder in (r.split("=", 1) for r in args.runs)})
    text = to_markdown(out)
    print(text)
    if args.write:
        os.makedirs(args.write, exist_ok=True)
        with open(os.path.join(args.write, "rounds.md"), "w") as f:
            f.write(text)
        with open(os.path.join(args.write, "rounds.json"), "w") as f:
            json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
