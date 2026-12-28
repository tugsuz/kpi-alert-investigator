"""Writes bench/cases.json: every case of the bench, its answer and its split.

A case is one alert to investigate. Real cases use the log as it is. Planted
cases add a fault whose cause is known because this file put it there. Control
cases have an alert but no fault in the week itself.

    python -m bench.make_cases --data PATH/events.csv

The script builds every case once and stops if a case does not raise the alert
it is meant to raise. The numbers of each alert go into cases.json, so that a
later run can check that it works on the same data.
"""
import argparse
import json
import os

from worlds.shop import world
from worlds.shop.faults import CAUSE_OF

HERE = os.path.dirname(os.path.abspath(__file__))

A, B, C, D, E = "2015-06-01", "2015-06-08", "2015-06-15", "2015-06-22", "2015-06-29"
F, G, H = "2015-08-24", "2015-08-31", "2015-09-07"

# The four alerts that the real log raises on its own. The two July weeks are
# the visitor peak described in ecommerce-product-metrics. The two August weeks
# are normal weeks measured against a baseline that still holds the peak.
REAL = [
    ("2015-07-06", "new_visitor_surge"),
    ("2015-07-20", "new_visitor_surge"),
    ("2015-08-03", "baseline_artifact"),
    ("2015-08-10", "baseline_artifact"),
]

# (fault, week, parameters, metric and direction of the alert it must raise)
PLANTED = [
    ("duplicate_events", A, dict(first_day=1, days=3), "views_per_session", +1),
    ("duplicate_events", C, dict(first_day=4, days=2, only_views=True), "views_per_session", +1),
    ("duplicate_events", E, dict(first_day=0, days=5), "views_per_session", +1),
    ("duplicate_events", F, dict(first_day=2, days=2), "views_per_session", +1),
    ("duplicate_events", G, dict(first_day=3, days=4, only_views=True), "views_per_session", +1),
    ("duplicate_events", H, dict(first_day=5, days=2), "views_per_session", +1),

    ("tracking_outage", A, dict(first_hour=40, hours=48), "active_visitors", -1),
    ("tracking_outage", B, dict(first_hour=108, hours=60), "active_visitors", -1),
    ("tracking_outage", D, dict(first_hour=0, hours=42), "active_visitors", -1),
    ("tracking_outage", E, dict(first_hour=60, hours=54), "active_visitors", -1),
    ("tracking_outage", F, dict(first_hour=120, hours=48), "active_visitors", -1),
    ("tracking_outage", G, dict(first_hour=20, hours=66), "active_visitors", -1),

    ("missing_event_type", A, dict(event="addtocart", first_day=2, days=3), "cart_rate", -1),
    ("missing_event_type", D, dict(event="addtocart", first_day=0, days=4), "cart_rate", -1),
    ("missing_event_type", G, dict(event="addtocart", first_day=3, days=4), "cart_rate", -1),
    ("missing_event_type", C, dict(event="transaction", first_day=1, days=4), "session_conversion", -1),
    ("missing_event_type", F, dict(event="transaction", first_day=2, days=5), "session_conversion", -1),
    ("missing_event_type", H, dict(event="transaction", first_day=0, days=5), "session_conversion", -1),

    ("bot_traffic", B, dict(bots=12, views_each=4000, step_s=4), "views_per_session", +1),
    ("bot_traffic", C, dict(bots=3, views_each=20000, step_s=3), "views_per_session", +1),
    ("bot_traffic", D, dict(bots=40, views_each=1200, step_s=5), "views_per_session", +1),
    ("bot_traffic", E, dict(bots=6, views_each=9000, step_s=2), "views_per_session", +1),
    ("bot_traffic", G, dict(bots=20, views_each=2500, step_s=6), "views_per_session", +1),
    ("bot_traffic", H, dict(bots=1, views_each=45000, step_s=2), "views_per_session", +1),

    ("new_visitor_surge", A, dict(share=0.22), "active_visitors", +1),
    ("new_visitor_surge", C, dict(share=0.28), "active_visitors", +1),
    ("new_visitor_surge", D, dict(share=0.35), "active_visitors", +1),
    ("new_visitor_surge", E, dict(share=0.25), "active_visitors", +1),
    ("new_visitor_surge", F, dict(share=0.30), "active_visitors", +1),
    ("new_visitor_surge", H, dict(share=0.20), "active_visitors", +1),

    ("catalog_outage", A, dict(item_lo=100000, item_hi=240000), "active_visitors", -1),
    ("catalog_outage", B, dict(item_lo=0, item_hi=130000), "active_visitors", -1),
    ("catalog_outage", D, dict(item_lo=300000, item_hi=466867), "active_visitors", -1),
    ("catalog_outage", E, dict(item_lo=200000, item_hi=330000), "active_visitors", -1),
    ("catalog_outage", F, dict(item_lo=50000, item_hi=190000), "active_visitors", -1),
    ("catalog_outage", G, dict(item_lo=330000, item_hi=466867), "active_visitors", -1),

    ("promotion", A, dict(items=20, share=0.24, cart_p=0.03, buy_p=0.012), "active_visitors", +1),
    ("promotion", C, dict(items=8, share=0.30, cart_p=0.04, buy_p=0.015), "active_visitors", +1),
    ("promotion", D, dict(items=40, share=0.22, cart_p=0.025, buy_p=0.010), "active_visitors", +1),
    ("promotion", E, dict(items=15, share=0.11, cart_p=0.09, buy_p=0.055), "orders", +1),
    ("promotion", F, dict(items=5, share=0.08, cart_p=0.12, buy_p=0.080), "orders", +1),
    ("promotion", H, dict(items=30, share=0.13, cart_p=0.08, buy_p=0.050), "orders", +1),

    ("duplicate_orders", A, dict(first_day=2, days=4), "orders", +1),
    ("duplicate_orders", C, dict(first_day=0, days=3), "orders", +1),
    ("duplicate_orders", D, dict(first_day=1, days=5), "orders", +1),
    ("duplicate_orders", E, dict(first_day=3, days=4), "orders", +1),
    ("duplicate_orders", F, dict(first_day=0, days=4), "orders", +1),
    ("duplicate_orders", H, dict(first_day=2, days=5), "orders", +1),

    ("inflated_baseline", D, dict(share=0.32, weeks_back=[3, 2, 1]), "active_visitors", -1),
    ("inflated_baseline", E, dict(share=0.34, weeks_back=[4, 3, 2]), "active_visitors", -1),
    ("inflated_baseline", F, dict(share=0.36, weeks_back=[3, 2, 1]), "active_visitors", -1),
    ("inflated_baseline", G, dict(share=0.35, weeks_back=[3, 2, 1]), "active_visitors", -1),

    ("broad_drop", A, dict(share=0.22), "active_visitors", -1),
    ("broad_drop", E, dict(share=0.24), "active_visitors", -1),
    ("broad_drop", G, dict(share=0.20), "active_visitors", -1),
    ("broad_rise", F, dict(share=0.22), "active_visitors", +1),
    ("broad_rise", D, dict(share=0.25), "active_visitors", +1),
    ("broad_rise", H, dict(share=0.18), "active_visitors", +1),
]

CONTROL_CAUSES = ("baseline_artifact", "broad_change")


def all_cases():
    """The case list without alert numbers: id, kind, answer, week, fault, split."""
    cases = []
    for week, cause in REAL:
        cases.append(dict(kind="real", cause=cause, week=week, fault=None, params=None, expect=None))
    for fault, week, params, metric, sign in PLANTED:
        cause = CAUSE_OF[fault]
        kind = "control" if cause in CONTROL_CAUSES else "planted"
        cases.append(dict(kind=kind, cause=cause, week=week, fault=fault, params=params, expect=[metric, sign]))
    seen = {}
    for number, case in enumerate(cases, start=1):
        case["id"] = f"c{number:03d}"
        # Cases with the same answer go to the two halves in turn.
        seen[case["cause"]] = seen.get(case["cause"], 0) + 1
        case["split"] = "tune" if seen[case["cause"]] % 2 == 1 else "test"
    return cases


def build(case, base, db_path):
    """Build the database of one case and return its strongest alert plus all alerts of the week."""
    alerts = world.build_case(base, db_path, case["week"], case["fault"], case["params"], seed=case["id"])
    if not alerts:
        raise SystemExit(f"{case['id']} ({case['fault']}, {case['week']}) raises no alert")
    first = alerts[0]
    if case["expect"]:
        metric, sign = case["expect"]
        fired = {a["metric"]: a["change"] for a in alerts}
        if metric not in fired or fired[metric] * sign <= 0:
            raise SystemExit(f"{case['id']} ({case['fault']}, {case['week']}) should move {metric}, but raised {fired}")
    return first, alerts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="events.csv of the Retailrocket log")
    parser.add_argument("--cache", default=".cache")
    args = parser.parse_args()
    base = world.ensure_base(args.data, args.cache)
    db_path = os.path.join(args.cache, "make_cases.duckdb")
    out = []
    for case in all_cases():
        first, alerts = build(case, base, db_path)
        case = {k: v for k, v in case.items() if k != "expect"}
        case["alert"] = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in first.items()}
        case["other_alerts"] = [a["metric"] for a in alerts[1:]]
        out.append(case)
        print(f"{case['id']} {case['split']:4s} {case['kind']:7s} {case['cause']:18s} {case['week']} "
              f"{first['metric']:18s} {first['change'] * 100:+6.1f}%  also: {', '.join(case['other_alerts']) or '-'}")
    os.remove(db_path)
    with open(os.path.join(HERE, "cases.json"), "w") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    print(f"wrote {len(out)} cases")


if __name__ == "__main__":
    main()
