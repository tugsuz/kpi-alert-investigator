"""The fixed rules that check the bench, on hand-made signals and on one built case."""
from bench import check_cases

QUIET = {"hours": 168, "days_without_carts": 0, "days_without_orders": 0, "repeat_share": 0.003, "repeat_share_before": 0.003,
         "twin_order_share": 0.0, "heavy_share": 0.0, "heavy_share_before": 0.0, "dead_item_blocks": 0,
         "top20_share": 0.017, "top20_share_before": 0.017, "weekend_share_new": 0.23, "weekend_share_new_before": 0.23,
         "baseline_against_older": 0.0, "week_against_older": -0.2}


def said(metric="active_visitors", change=-0.2, **signals):
    return check_cases.decide(dict(QUIET, **signals), metric, change)


def test_each_rule():
    assert said(hours=120) == "tracking_outage"
    assert said("cart_rate", -0.5, days_without_carts=3) == "missing_event_type"
    assert said("views_per_session", 0.4, repeat_share=0.3) == "duplicate_events"
    assert said("orders", 0.6, twin_order_share=0.35) == "duplicate_orders"
    assert said("views_per_session", 0.4, heavy_share=0.27) == "bot_traffic"
    assert said(dead_item_blocks=14) == "catalog_outage"
    assert said(change=0.25, top20_share=0.15) == "promotion"
    assert said(change=0.25, weekend_share_new=0.31) == "new_visitor_surge"
    assert said(change=0.25) == "broad_change"
    assert said() == "broad_change"
    assert said(weekend_share_new_before=0.29) == "baseline_artifact"
    assert said(baseline_against_older=0.12, week_against_older=-0.05) == "baseline_artifact"
    assert said(baseline_against_older=None, week_against_older=None) == "broad_change"


def test_signals_of_a_built_case(bot_case):
    db, alerts = bot_case
    s = check_cases.signals(db, "2015-06-29")
    assert s["hours"] == 168 and s["heavy_share"] > 0.25 and s["heavy_share_before"] == 0.0
    assert s["dead_item_blocks"] == 0 and s["repeat_share"] < 0.01 and abs(s["week_against_older"]) < 0.02
    assert check_cases.decide(s, alerts[0]["metric"], alerts[0]["change"]) == "bot_traffic"
