"""The weekly job: look for new alerts, investigate each one, check the memo, queue it for approval.

In use this would run once a week, after the week's data have landed. Here it
replays past weeks: for each week it builds the warehouse as it stood when
that week ended, so the investigator never sees later data.

    python -m investigator.replay --data PATH/events.csv --queue PATH --from 2015-06-29 --to 2015-08-10 --dry-run
    python -m investigator.replay --data PATH/events.csv --queue PATH --from 2015-06-29 --to 2015-08-10

With --dry-run it only lists the alerts and makes no model call.
"""
import argparse
import datetime
import os

from investigator import agent, model, review
from investigator.queue import Queue
from worlds.shop import world


def mondays(first, last):
    day, end = datetime.date.fromisoformat(first), datetime.date.fromisoformat(last)
    while day <= end:
        yield day.isoformat()
        day += datetime.timedelta(days=7)


def replay(base, queue, weeks, call_model, model_name, budget=None, cache=".cache", say=print):
    """Run the weekly job for each week in turn. Returns the numbers of the memos that were queued."""
    queued = []
    db = os.path.join(cache, "replay.duckdb")
    for week in weeks:
        alerts = world.build_case(base, db, week)
        if not alerts:
            say(f"{week}  no alert")
            continue
        first = alerts[0]
        line = f"{week}  {first['metric']} {first['change'] * 100:+.1f}%"
        if queue.has(week, first["metric"]):
            say(line + "  already in the queue")
        elif call_model is None:
            say(line + "  (dry run, not investigated)")
        else:
            record = agent.run(call_model, model_name, "tools_runbook", db, first, week,
                               [a["metric"] for a in alerts[1:]], budget=budget,
                               log_path=os.path.join(queue.folder, "queries.jsonl"))
            if record["status"] != "memo":
                say(line + f"  no memo ({record.get('error') or record['status']})")
                if record["status"] in ("budget", "error"):
                    break
                continue
            checked = review.review(record["memo"], db)
            number = queue.add(record, checked)
            queued.append(number)
            say(line + f"  memo {number}: {record['memo']['cause']}, "
                       f"numbers {'confirmed' if checked['numbers_ok'] else 'NOT confirmed'}, ${record['usd']:.4f}")
    for path in (db, db + ".wal"):
        if os.path.exists(path):
            os.remove(path)
    return queued


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", required=True, help="events.csv of the Retailrocket log (or a parquet copy)")
    parser.add_argument("--queue", required=True, help="folder of the approval queue")
    parser.add_argument("--from", dest="first", required=True, help="first week, a Monday, as YYYY-MM-DD")
    parser.add_argument("--to", dest="last", default=None, help="last week; default is the first week")
    parser.add_argument("--model", default="haiku", choices=list(model.NAMES))
    parser.add_argument("--budget", type=float, default=2.0, help="spending limit in US dollars")
    parser.add_argument("--cache", default=".cache")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    call_model = None
    if not args.dry_run:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise SystemExit("ANTHROPIC_API_KEY is not set. Use --dry-run to list the alerts without model calls.")
        call_model = model.ApiModel(key)
    base = world.ensure_base(args.data, args.cache)
    numbers = replay(base, Queue(args.queue), list(mondays(args.first, args.last or args.first)), call_model,
                     model.NAMES[args.model], model.Budget(args.budget), args.cache)
    if numbers:
        print(f"{len(numbers)} memos wait for approval. Open the page with: python -m investigator.app --queue {args.queue}")


if __name__ == "__main__":
    main()
