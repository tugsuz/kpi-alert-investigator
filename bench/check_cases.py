"""Checks that every case of the bench can be decided from the data.

For each case the script computes a handful of signals, one query each, and
applies fixed rules in the order of the runbook. If the rules cannot name the
case's cause, either the label is wrong or the fault does not leave the trace
it should.

    python -m bench.check_cases --data PATH/events.csv

The rules are no rival to the investigator. I wrote them with the fault code
in front of me and set their thresholds by eye on these same 62 cases, so
their score is a ceiling for known faults, not a result. The use of this file
is to find broken cases before any model is paid to look at them.
"""
import argparse
import datetime
import json
import os
import statistics

from investigator import server
from worlds.shop import world

HERE = os.path.dirname(os.path.abspath(__file__))


def signals(db_path, week):
    """The signals of one case database for the alert week, as a dict of numbers."""
    con = server.connect(db_path)

    def q(sql):
        return con.execute(sql.replace("{W}", f"DATE '{week}'")).fetchall()

    def shares(rows):
        """rows of (in_week, part, total) -> (share in the alert week, share in the four weeks before)."""
        got = {in_week: (part / total if total else 0.0) for in_week, part, total in rows}
        return float(got.get(True, 0.0)), float(got.get(False, 0.0))

    s = {}
    try:
        # hours of the week with at least one event (168 when nothing is missing)
        s["hours"] = q("SELECT COUNT(DISTINCT date_trunc('hour', ts)) FROM events WHERE ts >= {W} AND ts < {W} + 7")[0][0]

        # days with views but without add to carts, and without purchases
        days = q("SELECT ts::DATE, COUNT(*) FILTER (WHERE event = 'view'), COUNT(*) FILTER (WHERE event = 'addtocart'), "
                 "COUNT(*) FILTER (WHERE event = 'transaction') FROM events WHERE ts >= {W} AND ts < {W} + 7 GROUP BY 1")
        busy = [d for d in days if d[1] > 0.02 * sum(x[1] for x in days)]
        s["days_without_carts"] = sum(1 for d in busy if d[2] == 0)
        s["days_without_orders"] = sum(1 for d in busy if d[3] == 0)

        # views that repeat the view before them (same visitor and item) within five seconds
        s["repeat_share"], s["repeat_share_before"] = shares(q(
            "WITH e AS (SELECT ts, ts - LAG(ts) OVER (PARTITION BY visitor_id, item_id ORDER BY ts) AS gap "
            "FROM events WHERE event = 'view' AND ts >= {W} - 28 AND ts < {W} + 7) "
            "SELECT ts >= {W}, COUNT(*) FILTER (WHERE gap <= INTERVAL 5 SECOND), COUNT(*) FROM e GROUP BY 1"))

        # purchases that repeat the purchase before them within 30 seconds under another order number
        s["twin_order_share"], _ = shares(q(
            "WITH t AS (SELECT ts, transaction_id, LAG(ts) OVER w AS ts_before, LAG(transaction_id) OVER w AS order_before "
            "FROM events WHERE event = 'transaction' AND ts >= {W} - 28 AND ts < {W} + 7 "
            "WINDOW w AS (PARTITION BY visitor_id, item_id ORDER BY ts, transaction_id)) "
            "SELECT ts >= {W}, COUNT(*) FILTER (WHERE ts - ts_before <= INTERVAL 30 SECOND AND transaction_id <> order_before), COUNT(*) "
            "FROM t GROUP BY 1"))

        # share of views made by visitors with at least 1,000 views in a week
        s["heavy_share"], s["heavy_share_before"] = shares(q(
            "WITH v AS (SELECT date_trunc('week', ts) AS wk, visitor_id, COUNT(*) AS n FROM events "
            "WHERE event = 'view' AND ts >= {W} - 28 AND ts < {W} + 7 GROUP BY 1, 2) "
            "SELECT wk >= {W}, COALESCE(SUM(n) FILTER (WHERE n >= 1000), 0), SUM(n) FROM v GROUP BY 1"))

        # blocks of 10,000 item ids that had events before and have next to none now
        s["dead_item_blocks"] = q(
            "WITH b AS (SELECT item_id // 10000 AS block, ts >= {W} AS in_week, COUNT(*) AS n FROM events "
            "WHERE ts >= {W} - 28 AND ts < {W} + 7 GROUP BY 1, 2), "
            "p AS (SELECT block, COALESCE(SUM(n) FILTER (WHERE in_week), 0) AS now, "
            "COALESCE(SUM(n) FILTER (WHERE NOT in_week), 0) / 4.0 AS before FROM b GROUP BY 1) "
            "SELECT COUNT(*) FROM p WHERE before >= 200 AND now < 0.05 * before")[0][0]

        # share of views that go to the 20 most viewed items of each week
        top = q("WITH v AS (SELECT date_trunc('week', ts)::DATE AS wk, item_id, COUNT(*) AS n FROM events "
                "WHERE event = 'view' AND ts >= {W} - 28 AND ts < {W} + 7 GROUP BY 1, 2), "
                "r AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY wk ORDER BY n DESC, item_id) AS place, SUM(n) OVER (PARTITION BY wk) AS total FROM v) "
                "SELECT wk >= {W}, AVG(share) FROM (SELECT wk, SUM(n) FILTER (WHERE place <= 20) / MAX(total) AS share FROM r GROUP BY 1) GROUP BY 1")
        top = {in_week: float(share) for in_week, share in top}
        s["top20_share"], s["top20_share_before"] = top.get(True, 0.0), top.get(False, 0.0)

        # share of first-time visitors' sessions that start on a weekend day
        weekend = q("WITH first AS (SELECT visitor_id, MIN(ts) AS first_ts FROM events GROUP BY 1) "
                    "SELECT wk >= {W}, AVG(share) FROM (SELECT date_trunc('week', s.started_at) AS wk, "
                    "AVG((dayofweek(s.started_at) IN (0, 6))::INT) AS share FROM sessions s JOIN first f USING (visitor_id) "
                    "WHERE s.started_at >= {W} - 28 AND s.started_at < {W} + 7 "
                    "AND date_trunc('week', f.first_ts) = date_trunc('week', s.started_at) GROUP BY 1) GROUP BY 1")
        weekend = {in_week: float(share) for in_week, share in weekend}
        s["weekend_share_new"], s["weekend_share_new_before"] = weekend.get(True, 0.0), weekend.get(False, 0.0)

        # the alert week and its baseline against the four weeks before the baseline
        visitors = {str(w): float(v) for w, v in q(
            "SELECT week, active_visitors FROM weekly_metrics WHERE complete AND week >= {W} - 56 AND week <= {W}")}
        monday = datetime.date.fromisoformat(week)
        back = lambda k: visitors.get(str(monday - datetime.timedelta(days=7 * k)))
        baseline = [back(k) for k in range(1, 5) if back(k)]
        older = [back(k) for k in range(5, 9) if back(k)]
        s["baseline_against_older"] = statistics.median(baseline) / statistics.median(older) - 1 if older else None
        s["week_against_older"] = visitors[week] / statistics.median(older) - 1 if older else None
    finally:
        con.close()
    return s


def decide(s, metric, change):
    """Fixed rules in the order of the runbook. Returns one cause."""
    if s["hours"] <= 150:
        return "tracking_outage"
    if s["days_without_carts"] or s["days_without_orders"]:
        return "missing_event_type"
    if s["repeat_share"] > 0.05:
        return "duplicate_events"
    if s["twin_order_share"] > 0.10:
        return "duplicate_orders"
    if s["heavy_share"] > s["heavy_share_before"] + 0.08:
        return "bot_traffic"
    if s["dead_item_blocks"] >= 3:
        return "catalog_outage"
    if s["top20_share"] > 2 * s["top20_share_before"] + 0.01:
        return "promotion"
    if metric == "active_visitors" and change < 0:
        # The baseline weeks hold a surge: their new visitors came on the weekend more than this week's did.
        if s["weekend_share_new_before"] - s["weekend_share_new"] > 0.03:
            return "baseline_artifact"
        # Or the baseline is high and the alert week is in line with the weeks before the baseline.
        if s["baseline_against_older"] is not None and s["baseline_against_older"] > 0.10 and abs(s["week_against_older"]) < 0.12:
            return "baseline_artifact"
        return "broad_change"
    if metric == "active_visitors" and change > 0 and s["weekend_share_new"] - s["weekend_share_new_before"] > 0.04:
        return "new_visitor_surge"
    return "broad_change"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", required=True, help="events.csv of the Retailrocket log (or a parquet copy)")
    parser.add_argument("--cache", default=".cache")
    args = parser.parse_args()
    base = world.ensure_base(args.data, args.cache)
    db_path = os.path.join(args.cache, "check_cases.duckdb")
    with open(os.path.join(HERE, "cases.json")) as f:
        cases = json.load(f)
    right = {"tune": 0, "test": 0}
    for case in cases:
        world.build_case(base, db_path, case["week"], case["fault"], case["params"], seed=case["id"])
        said = decide(signals(db_path, case["week"]), case["alert"]["metric"], case["alert"]["change"])
        right[case["split"]] += said == case["cause"]
        if said != case["cause"]:
            print(f"{case['id']} {case['split']} {case['kind']:7s} is {case['cause']}, the rules say {said}")
    os.remove(db_path)
    print(f"The fixed rules name the cause in {sum(right.values())} of {len(cases)} cases "
          f"(tune half {right['tune']} of 31, test half {right['test']} of 31).")


if __name__ == "__main__":
    main()
