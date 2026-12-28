"""The shop world on the made-up log: quiet weeks stay quiet, and each fault raises its alert."""
import duckdb
import pytest

from investigator import server
from worlds.shop import world

WEEK = "2015-06-29"

# fault, parameters, the metric that must fire, and the direction
FAULTS = [
    ("duplicate_events", dict(first_day=1, days=3), "views_per_session", +1),
    ("duplicate_events", dict(first_day=4, days=2, only_views=True), "views_per_session", +1),
    ("tracking_outage", dict(first_hour=40, hours=36), "active_visitors", -1),
    ("missing_event_type", dict(event="addtocart", first_day=2, days=3), "cart_rate", -1),
    ("missing_event_type", dict(event="transaction", first_day=1, days=4), "session_conversion", -1),
    ("bot_traffic", dict(bots=12, views_each=2000, step_s=4), "views_per_session", +1),
    ("new_visitor_surge", dict(share=0.25), "active_visitors", +1),
    ("inflated_baseline", dict(share=0.32, weeks_back=[3, 2, 1]), "active_visitors", -1),
    ("catalog_outage", dict(item_lo=0, item_hi=9000), "active_visitors", -1),
    ("promotion", dict(items=20, share=0.24, cart_p=0.03, buy_p=0.012), "active_visitors", +1),
    ("promotion", dict(items=15, share=0.11, cart_p=0.09, buy_p=0.055), "orders", +1),
    ("duplicate_orders", dict(first_day=2, days=4), "orders", +1),
    ("broad_drop", dict(share=0.22), "active_visitors", -1),
    ("broad_rise", dict(share=0.22), "active_visitors", +1),
]


def test_quiet_weeks_raise_no_alert(base, tmp_path):
    db = str(tmp_path / "quiet.duckdb")
    assert world.build_case(base, db, WEEK) == []
    con = duckdb.connect(db, read_only=True)
    fired = con.execute("SELECT COUNT(*) FROM alerts WHERE fired").fetchone()[0]
    last, complete = con.execute("SELECT MAX(week)::VARCHAR, bool_and(complete) FROM weekly_metrics WHERE week >= DATE '2015-05-04'").fetchone()
    tables = [r[0] for r in con.execute("SELECT table_name FROM information_schema.tables ORDER BY 1").fetchall()]
    con.close()
    assert fired == 0 and last == WEEK and complete
    assert tables == ["alerts", "events", "sessions", "table_notes", "weekly_metrics"]


@pytest.mark.parametrize("fault, params, metric, sign", FAULTS, ids=[f"{f[0]}-{n}" for n, f in enumerate(FAULTS)])
def test_each_fault_raises_its_alert(base, tmp_path, fault, params, metric, sign):
    alerts = world.build_case(base, str(tmp_path / "case.duckdb"), WEEK, fault, params, seed="t")
    fired = {a["metric"]: a["change"] for a in alerts}
    assert metric in fired and fired[metric] * sign > 0, fired


def test_same_seed_gives_the_same_case(base, tmp_path):
    args = (WEEK, "new_visitor_surge", dict(share=0.25))
    first = world.build_case(base, str(tmp_path / "a.duckdb"), *args, seed="x")
    again = world.build_case(base, str(tmp_path / "b.duckdb"), *args, seed="x")
    other = world.build_case(base, str(tmp_path / "c.duckdb"), *args, seed="y")
    assert first == again and first[0]["metric"] == other[0]["metric"]


def test_planted_rows_cannot_be_told_by_their_ids(bot_case):
    """The five bots get the highest raw visitor ids. After the build their ids are spread over the whole range."""
    db, _ = bot_case
    con = server.connect(db)     # other tests hold this database open with the server's settings
    bots = [r[0] for r in con.execute(
        "SELECT visitor_id FROM events WHERE event = 'view' GROUP BY visitor_id HAVING COUNT(*) >= 1000").fetchall()]
    visitors = con.execute("SELECT COUNT(DISTINCT visitor_id), MAX(visitor_id) FROM events").fetchone()
    con.close()
    assert len(bots) == 5 and visitors[0] == visitors[1]
    assert min(bots) < visitors[0] * 0.8          # not all at the top end
    assert max(bots) - min(bots) > 5              # and not five numbers in a row


def test_a_week_that_is_not_a_monday_is_refused():
    with pytest.raises(ValueError):
        world.week_start_ms("2015-06-30")
