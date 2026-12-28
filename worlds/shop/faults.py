"""Faults that can be planted into the raw event log of the shop world.

Each function changes the table `raw` for one target week. `w0` is the start of
that week in milliseconds (Monday 00:00 UTC). Random choices come from md5
hashes of a seed, so the same call always gives the same log.
"""

DAY = 86_400_000
HOUR = 3_600_000
WEEK = 7 * DAY


def u(key):
    """SQL for a number in [0, 1) that depends only on $seed and the key expression."""
    return f"(md5_number_lower(concat($seed, '|', {key})) % 1000000) / 1000000.0"


def visitors_in_week(con, w0):
    return con.execute(
        "SELECT COUNT(DISTINCT visitor_id) FROM raw WHERE ts_ms >= $a AND ts_ms < $b",
        {"a": w0, "b": w0 + WEEK},
    ).fetchone()[0]


def duplicate_events(con, w0, seed, first_day, days, only_views=False):
    """A logging bug sends every event of some days a second time, one to four seconds later."""
    where = "AND event = 'view'" if only_views else ""
    con.execute(
        f"""
        INSERT INTO raw
        SELECT ts_ms + 1000 + CAST(floor({u("concat('dup|', ts_ms, '|', visitor_id, '|', item_id, '|', event)")} * 3000) AS BIGINT),
               visitor_id, event, item_id, transaction_id
        FROM raw
        WHERE ts_ms >= $a AND ts_ms < $b {where}
        """,
        {"seed": seed, "a": w0 + first_day * DAY, "b": w0 + (first_day + days) * DAY},
    )


def tracking_outage(con, w0, seed, first_hour, hours):
    """No event at all is recorded for a stretch of hours."""
    con.execute(
        "DELETE FROM raw WHERE ts_ms >= $a AND ts_ms < $b",
        {"a": w0 + first_hour * HOUR, "b": w0 + (first_hour + hours) * HOUR},
    )


def missing_event_type(con, w0, seed, event, first_day, days):
    """One event type is not recorded for some days; the other types are."""
    con.execute(
        "DELETE FROM raw WHERE event = $event AND ts_ms >= $a AND ts_ms < $b",
        {"event": event, "a": w0 + first_day * DAY, "b": w0 + (first_day + days) * DAY},
    )


def bot_traffic(con, w0, seed, bots, views_each, step_s):
    """A few new visitor ids request item pages one after another, every few seconds."""
    span = WEEK - views_each * step_s * 1000 - HOUR
    con.execute(
        f"""
        INSERT INTO raw
        WITH top AS (SELECT MAX(visitor_id) AS v, MAX(item_id) AS i FROM raw),
        bots AS (
            SELECT b,
                   CAST(floor({u("concat('bot-start|', b)")} * $span) AS BIGINT) AS start_ms,
                   CAST(floor({u("concat('bot-item|', b)")} * 400000) AS BIGINT) AS first_item
            FROM range($bots) t(b)
        )
        SELECT $w0 + start_ms + k * $step_ms + CAST(floor({u("concat('bot-jitter|', b, '|', k)")} * 900) AS BIGINT),
               top.v + 1 + b, 'view', (first_item + k) % (top.i + 1), NULL
        FROM bots CROSS JOIN range($views_each) r(k) CROSS JOIN top
        """,
        {"seed": seed, "w0": w0, "bots": bots, "views_each": views_each, "step_ms": step_s * 1000, "span": span},
    )


def new_visitor_surge(con, w0, seed, share, week_offset=0):
    """Many first-time visitors who look at one item and leave.

    The pattern follows the real visitor peak of July 2015 in this log: more
    than half of the extra visitors come on the weekend, and the quiet hours
    of the shop (07:00 to 13:00 UTC) get more of them than usual. `share` is
    the number of extra visitors as a share of the week's own visitors.
    """
    w = w0 + week_offset * WEEK
    n = int(round(share * visitors_in_week(con, w)))
    con.execute("CREATE OR REPLACE TEMP TABLE item_list AS "
                "SELECT item_id, ROW_NUMBER() OVER (ORDER BY item_id) - 1 AS rn FROM (SELECT DISTINCT item_id FROM raw)")
    # The times of day of the week's own events. Most extra visitors take their time of day from here.
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE time_list AS "
        f"SELECT ts_ms % {DAY} AS in_day, ROW_NUMBER() OVER (ORDER BY ts_ms, visitor_id, item_id, event) - 1 AS rn "
        f"FROM raw WHERE ts_ms >= $a AND ts_ms < $b",
        {"a": w, "b": w + WEEK},
    )
    con.execute(
        f"""
        INSERT INTO raw
        WITH top AS (SELECT MAX(visitor_id) AS v FROM raw),
        n_items AS (SELECT COUNT(*) AS n FROM item_list),
        n_times AS (SELECT COUNT(*) AS n FROM time_list),
        people AS (
            SELECT j,
                   {u("concat('surge-day|', $w, '|', j)")}  AS u_day,
                   {u("concat('surge-hour|', $w, '|', j)")} AS u_hour,
                   {u("concat('surge-min|', $w, '|', j)")}  AS u_min,
                   {u("concat('surge-time|', $w, '|', j)")} AS u_time,
                   {u("concat('surge-item|', $w, '|', j)")} AS u_item,
                   {u("concat('surge-two|', $w, '|', j)")}  AS u_two
            FROM range($n) t(j)
        ),
        placed AS (
            SELECT j, u_two, u_item,
                   -- 27.5 percent Saturday, 27.5 percent Sunday, 9 percent each weekday
                   CASE WHEN u_day < 0.275 THEN 5 WHEN u_day < 0.55 THEN 6
                        ELSE CAST(floor((u_day - 0.55) / 0.09) AS BIGINT) END AS day,
                   -- 12 percent between 07:00 and 13:00 UTC, the rest at the time of day of a random event of the week
                   CASE WHEN u_hour < 0.12
                        THEN (7 + CAST(floor(u_hour / 0.12 * 6) AS BIGINT)) * {HOUR} + CAST(floor(u_min * {HOUR}) AS BIGINT)
                        ELSE time_list.in_day END AS in_day
            FROM people CROSS JOIN n_times
            JOIN time_list ON time_list.rn = LEAST(CAST(floor(people.u_time * n_times.n) AS BIGINT), n_times.n - 1)
        ),
        views AS (
            SELECT j, 0 AS k, $w + day * {DAY} + in_day AS ts_ms, u_item FROM placed
            UNION ALL
            SELECT j, 1 AS k, $w + day * {DAY} + in_day + 20000 + CAST(floor(u_item * 180000) AS BIGINT), 1 - u_item
            FROM placed WHERE u_two < 0.12
        )
        SELECT LEAST(views.ts_ms, $w + {WEEK} - 1), top.v + 1 + views.j, 'view', item_list.item_id, NULL
        FROM views CROSS JOIN top CROSS JOIN n_items
        JOIN item_list ON item_list.rn = LEAST(CAST(floor(views.u_item * n_items.n) AS BIGINT), n_items.n - 1)
        """,
        {"seed": seed, "w": w, "n": n},
    )


def inflated_baseline(con, w0, seed, share, weeks_back):
    """Surges in earlier weeks only. The target week itself is left as it is."""
    for back in weeks_back:
        new_visitor_surge(con, w0, seed, share, week_offset=-back)


def catalog_outage(con, w0, seed, item_lo, item_hi, first_day=0, days=7):
    """Every item in one block of item ids has no events (the pages were down or delisted)."""
    con.execute(
        "DELETE FROM raw WHERE item_id BETWEEN $lo AND $hi AND ts_ms >= $a AND ts_ms < $b",
        {"lo": item_lo, "hi": item_hi, "a": w0 + first_day * DAY, "b": w0 + (first_day + days) * DAY},
    )


def promotion(con, w0, seed, items, share, cart_p, buy_p):
    """Extra visitors come for a small set of items and buy them at a high rate."""
    n = int(round(share * visitors_in_week(con, w0)))
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE promo_items AS
        WITH ranked AS (
            SELECT item_id, ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC, item_id) AS popularity
            FROM raw WHERE event = 'view' GROUP BY item_id
        )
        SELECT item_id, ROW_NUMBER() OVER (ORDER BY {u("concat('promo-pick|', item_id)")}) - 1 AS rn
        FROM ranked WHERE popularity BETWEEN 200 AND 3000
        QUALIFY rn < $items
        """,
        {"seed": seed, "items": items},
    )
    con.execute(
        f"""
        INSERT INTO raw
        WITH top AS (SELECT MAX(visitor_id) AS v, COALESCE(MAX(transaction_id), 0) AS t FROM raw),
        people AS (
            SELECT j,
                   {u("concat('promo-day|', j)")}  AS u_day,
                   {u("concat('promo-hour|', j)")} AS u_hour,
                   {u("concat('promo-min|', j)")}  AS u_min,
                   {u("concat('promo-item|', j)")} AS u_item,
                   {u("concat('promo-two|', j)")}  AS u_two,
                   {u("concat('promo-buy|', j)")}  AS u_buy
            FROM range($n) t(j)
        ),
        placed AS (
            SELECT *,
                   $w0 + CAST(floor(u_day * 7) AS BIGINT) * {DAY}
                       + (8 + CAST(floor(u_hour * 14) AS BIGINT)) * {HOUR}
                       + CAST(floor(u_min * 3600000) AS BIGINT) AS t0,
                   CAST(floor(u_item * $items) AS BIGINT) AS pick
            FROM people
        ),
        rows AS (
            SELECT j, t0 AS ts_ms, 'view' AS event, pick, NULL::BIGINT AS tx FROM placed
            UNION ALL
            SELECT j, t0 + 30000 + CAST(floor(u_two * 270000) AS BIGINT), 'view', (pick + 1) % $items, NULL FROM placed WHERE u_two < 0.35
            UNION ALL
            SELECT j, t0 + 320000 + CAST(floor(u_buy * 90000) AS BIGINT), 'addtocart', pick, NULL FROM placed WHERE u_buy < $cart_p
            UNION ALL
            SELECT j, t0 + 480000 + CAST(floor(u_min * 540000) AS BIGINT), 'transaction', pick, j FROM placed WHERE u_buy < $buy_p
        )
        SELECT LEAST(rows.ts_ms, $w0 + {WEEK} - 1), top.v + 1 + rows.j, rows.event, promo_items.item_id,
               CASE WHEN rows.tx IS NULL THEN NULL ELSE top.t + 1 + rows.tx END
        FROM rows CROSS JOIN top JOIN promo_items ON promo_items.rn = rows.pick
        """,
        {"seed": seed, "w0": w0, "n": n, "items": items, "cart_p": cart_p, "buy_p": buy_p},
    )


def duplicate_orders(con, w0, seed, first_day, days):
    """Each order of some days is recorded a second time under a new order number, seconds later."""
    con.execute(
        f"""
        INSERT INTO raw
        WITH top AS (SELECT MAX(transaction_id) AS t FROM raw)
        SELECT ts_ms + 5000 + CAST(floor({u("concat('order2|', transaction_id)")} * 20000) AS BIGINT),
               visitor_id, 'transaction', item_id, transaction_id + top.t + 1
        FROM raw CROSS JOIN top
        WHERE event = 'transaction' AND ts_ms >= $a AND ts_ms < $b
        """,
        {"seed": seed, "a": w0 + first_day * DAY, "b": w0 + (first_day + days) * DAY},
    )


def broad_drop(con, w0, seed, share):
    """A share of the week's visitors, picked at random, is missing with all their events."""
    con.execute(
        f"DELETE FROM raw WHERE ts_ms >= $a AND ts_ms < $b AND {u('visitor_id')} < $share",
        {"seed": seed, "a": w0, "b": w0 + WEEK, "share": share},
    )


def broad_rise(con, w0, seed, share):
    """A share of the week's visitors, picked at random, appears a second time as new people.

    The copies keep what the originals did, moved by one to ten minutes, so the
    mix of days, hours, items and behaviour stays as it was.
    """
    con.execute(
        f"""
        INSERT INTO raw
        WITH top AS (SELECT MAX(visitor_id) AS v, COALESCE(MAX(transaction_id), 0) AS t FROM raw)
        SELECT GREATEST($a, LEAST($b - 1,
                   ts_ms + 60000 + CAST(floor({u("concat('shift|', visitor_id)")} * 540000) AS BIGINT))),
               visitor_id + top.v + 1, event, item_id, transaction_id + top.t + 1
        FROM raw CROSS JOIN top
        WHERE ts_ms >= $a AND ts_ms < $b AND {u('visitor_id')} < $share
        """,
        {"seed": seed, "a": w0, "b": w0 + WEEK, "share": share},
    )


FAULTS = {
    "duplicate_events": duplicate_events,
    "tracking_outage": tracking_outage,
    "missing_event_type": missing_event_type,
    "bot_traffic": bot_traffic,
    "new_visitor_surge": new_visitor_surge,
    "inflated_baseline": inflated_baseline,
    "catalog_outage": catalog_outage,
    "promotion": promotion,
    "duplicate_orders": duplicate_orders,
    "broad_drop": broad_drop,
    "broad_rise": broad_rise,
}

# The cause that an investigator should name for each fault.
CAUSE_OF = {
    "duplicate_events": "duplicate_events",
    "tracking_outage": "tracking_outage",
    "missing_event_type": "missing_event_type",
    "bot_traffic": "bot_traffic",
    "new_visitor_surge": "new_visitor_surge",
    "inflated_baseline": "baseline_artifact",
    "catalog_outage": "catalog_outage",
    "promotion": "promotion",
    "duplicate_orders": "duplicate_orders",
    "broad_drop": "broad_change",
    "broad_rise": "broad_change",
}
