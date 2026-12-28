"""Prints saved runs so that a person can read them.

    python -m evals.show PATH/tune/records                                 # one line per run
    python -m evals.show PATH/tune/records --wrong                         # only the wrong ones
    python -m evals.show PATH/tune/records/c005__tools_runbook__haiku.json # one investigation, step by step
"""
import argparse
import json
import os

from evals import score


def line(record):
    said = record["memo"]["cause"] if record["memo"] else "no memo"
    numbers = ""
    if record.get("review"):
        numbers = "numbers ok" if record["review"]["numbers_ok"] else "numbers NOT confirmed"
    return (f"{record['case_id']} {record['system']:13s} {record['model_short']:6s} {'right' if record['right'] else 'WRONG':5s} "
            f"is {record['truth']:18s} said {said:18s} queries {record['queries']:2d}  {numbers}")


def transcript(record, width=1200):
    """The investigation as text: the ticket, every query with the start of its answer, and the memo."""
    out = [line(record), ""]
    for step in record["steps"]:
        if step["type"] == "ticket":
            out += ["TICKET", step["text"], ""]
        elif step["type"] == "model":
            for block in step["content"]:
                if block.get("type") == "text" and block.get("text", "").strip():
                    out += ["MODEL: " + block["text"].strip(), ""]
        elif step["name"] == "submit_memo":
            out += ["MEMO" + (" (sent back: " + step["output"] + ")" if step["is_error"] else ""),
                    json.dumps(step["input"], indent=1), ""]
        else:
            asked = step["input"].get("sql") or json.dumps(step["input"]) if isinstance(step["input"], dict) else str(step["input"])
            out += [f"{step['name'].upper()}{' (error)' if step['is_error'] else ''}: {asked}", step["output"][:width], ""]
    for check in (record.get("review") or {}).get("checks", []):
        out.append(f"evidence {check['number']}: " + ("confirmed" if check["ok"] else "NOT confirmed, " + check["note"]))
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", help="a records folder, or one record file")
    parser.add_argument("--wrong", action="store_true", help="list only the runs with the wrong cause")
    args = parser.parse_args()
    if os.path.isdir(args.path):
        for record in score.load(args.path):
            if not args.wrong or not record["right"]:
                print(line(record))
    else:
        with open(args.path) as f:
            print(transcript(json.load(f)))


if __name__ == "__main__":
    main()
