"""Runs the investigator over the cases of the bench and saves one record per run.

    python -m evals.run_bench --data PATH/events.csv --out PATH --phase pilot
    python -m evals.run_bench --data PATH/events.csv --out PATH --phase tune
    python -m evals.run_bench --data PATH/events.csv --out PATH --phase test --final

The API key is read from the environment variable ANTHROPIC_API_KEY. A run
that was saved is not run again, so an interrupted run can be started again
with the same command. Every phase has a spending limit (--budget).
"""
import argparse
import asyncio
import datetime
import json
import os
import subprocess

from evals import score
from investigator import agent, model, review
from worlds.shop import world

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUDGET = {"pilot": 3.0, "tune": 25.0, "test": 25.0}     # US dollars


def git_state():
    """The commit of the code and whether files were changed since. None outside a git checkout."""
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        changed = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout.strip()
        return commit, bool(changed)
    except (OSError, subprocess.CalledProcessError):
        return None, False


def pick_cases(cases, phase, only=None):
    if only:
        return [c for c in cases if c["id"] in only]
    if phase == "pilot":       # one real, one planted and one control case of the tune half
        picked = []
        for kind in ("real", "planted", "control"):
            picked.append(next(c for c in cases if c["split"] == "tune" and c["kind"] == kind))
        return picked
    return [c for c in cases if c["split"] == phase]


def same_alert(built, saved):
    return built["metric"] == saved["metric"] and abs(built["value"] - saved["value"]) <= 1e-5 * max(1.0, abs(saved["value"]))


async def run(data, out, phase, call_model, cases, systems, models, budget_usd, parallel=2, cache=None, say=print,
              settings=None):
    """Run every missing (case, system, model) of the phase. Returns the reason for an early stop, or None.

    `settings` is a dict of run settings (for example the effort level) that is saved with every record.
    """
    records_dir = os.path.join(out, phase, "records")
    os.makedirs(records_dir, exist_ok=True)
    cache = cache or os.path.join(out, "cache")
    base = world.ensure_base(data, cache)
    budget = model.Budget(budget_usd)
    stop = {"reason": None}
    gate = asyncio.Semaphore(parallel)
    commit, changed = git_state()

    def record_path(case, system, short):
        return os.path.join(records_dir, f"{case['id']}__{system}__{short}.json")

    async def run_one(case, db, system, short):
        record = await agent.investigate(call_model, model.NAMES[short], system, db, case["alert"], case["week"],
                                         case["other_alerts"], budget=budget)
        if record["status"] in ("budget", "error"):
            stop["reason"] = stop["reason"] or record.get("error") or f"the spending limit of ${budget_usd:.2f} was reached"
            return
        checked = None
        if record["memo"] and record["memo"].get("evidence"):
            checked = await asyncio.to_thread(review.review, record["memo"], db)
        record.update(case_id=case["id"], kind=case["kind"], truth=case["cause"], model_short=short, phase=phase,
                      review=checked, right=bool(record["memo"]) and record["memo"]["cause"] == case["cause"],
                      commit=commit, uncommitted_changes=changed, settings=settings or {},
                      finished=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        path = record_path(case, system, short)
        with open(path + ".part", "w") as f:
            json.dump(record, f, indent=1)
        os.replace(path + ".part", path)
        named = record["memo"]["cause"] if record["memo"] else "no memo"
        numbers = "" if checked is None else ("  numbers ok" if checked["numbers_ok"] else "  NUMBERS NOT CONFIRMED")
        say(f"{case['id']} {system:13s} {short:6s} {'right' if record['right'] else 'wrong':5s} "
            f"said {named:18s} queries {record['queries']:2d}  ${record['usd']:.4f}{numbers}   spent ${budget.spent:.2f}")

    async def run_case(case):
        todo = [(s, m) for m in models for s in systems if not os.path.exists(record_path(case, s, m))]
        if not todo:
            return
        async with gate:
            if stop["reason"]:
                return
            db = os.path.join(cache, f"{case['id']}.duckdb")
            alerts = await asyncio.to_thread(world.build_case, base, db, case["week"], case["fault"], case["params"], case["id"])
            try:
                if not alerts or not same_alert(alerts[0], case["alert"]):
                    stop["reason"] = (f"{case['id']} does not give the alert that bench/cases.json holds. "
                                      "The data file is not the one the cases were made from.")
                    return
                await asyncio.gather(*(run_one(case, db, s, m) for s, m in todo))
            finally:
                for path in (db, db + ".wal"):
                    if os.path.exists(path):
                        os.remove(path)

    await asyncio.gather(*(run_case(case) for case in cases))
    return stop["reason"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", required=True, help="events.csv of the Retailrocket log (or a parquet copy)")
    parser.add_argument("--out", required=True, help="folder for the records; one subfolder per phase")
    parser.add_argument("--phase", required=True, choices=["pilot", "tune", "test"])
    parser.add_argument("--final", action="store_true", help="needed for --phase test, which is meant to be run once")
    parser.add_argument("--allow-uncommitted", action="store_true", help="run the test half although files differ from the last commit")
    parser.add_argument("--systems", default=",".join(agent.SYSTEMS))
    parser.add_argument("--models", default="haiku,sonnet")
    parser.add_argument("--budget", type=float, default=None, help="spending limit of this command in US dollars")
    parser.add_argument("--parallel", type=int, default=2, help="cases investigated at the same time")
    parser.add_argument("--only", default=None, help="comma separated case ids, for a closer look")
    parser.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    parser.add_argument("--cases", default=os.path.join(ROOT, "bench", "cases.json"))
    parser.add_argument("--cache", default=os.path.join(ROOT, ".cache"),
                        help="folder for the parquet copy of the log and the case databases, which are deleted after use")
    args = parser.parse_args()

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit("ANTHROPIC_API_KEY is not set. In the same Terminal window run\n"
                         "    read -s ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY\n"
                         "paste the key, press Enter, and start this command again.")
    if args.phase == "test":
        if not args.final:
            raise SystemExit("The test half is meant to be run once, after all tuning is done. Add --final to run it.")
        if git_state()[1] and not args.allow_uncommitted:
            raise SystemExit("Files differ from the last commit. Commit first, so that the test results belong to one commit.")
    with open(args.cases) as f:
        cases = json.load(f)
    chosen = pick_cases(cases, args.phase, set(args.only.split(",")) if args.only else None)
    systems, models = args.systems.split(","), args.models.split(",")
    budget = args.budget if args.budget is not None else BUDGET[args.phase]
    print(f"{args.phase}: {len(chosen)} cases x {len(systems)} systems x {len(models)} models, spending limit ${budget:.2f}")
    reason = asyncio.run(run(args.data, args.out, args.phase, model.ApiModel(key, effort=args.effort), chosen,
                             systems, models, budget, parallel=args.parallel, cache=args.cache,
                             settings={"effort": args.effort}))
    records = score.load(os.path.join(args.out, args.phase, "records"))
    if records:
        summary = score.summarise(records, cases)
        print()
        print(score.to_markdown(summary))
        total = sum(r["total_usd"] for r in summary["configs"])
        print(f"Cost of the saved runs: ${total:.2f}")
        read = sum(r["tokens"]["cache_read_input_tokens"] for r in summary["configs"])
        sent = read + sum(r["tokens"]["input_tokens"] + r["tokens"]["cache_creation_input_tokens"] for r in summary["configs"])
        if sent:
            print(f"Input tokens read from the prompt cache: {100 * read / sent:.0f}%")
        if args.phase == "pilot":
            full = sum(r["mean_usd"] * 31 for r in summary["configs"])
            print(f"At these costs per run, one half of the bench (31 cases) would cost about ${full:.2f}.")
    if reason:
        raise SystemExit(f"Stopped early: {reason}\nSaved runs are kept. Start the same command again to go on.")


if __name__ == "__main__":
    main()
