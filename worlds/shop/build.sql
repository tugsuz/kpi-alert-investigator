-- Builds the tables of the shop world from the raw event log.
--
-- Input tables:
--   raw(ts_ms, visitor_id, event, item_id, transaction_id)   the log, time in milliseconds (UTC)
--   meta(as_of)                                              the Monday after the last week in the log
--
-- Output tables: events, sessions, weekly_metrics, alerts, table_notes.
-- The definitions follow github.com/tugsuz/ecommerce-product-metrics.

-- Visitor and order numbers are replaced by new numbers in a random order.
-- The raw numbers would give away which rows a planted fault added.
CREATE OR REPLACE TEMP TABLE visitor_map AS
SELECT visitor_id AS old_id,
       ROW_NUMBER() OVER (ORDER BY md5_number_lower(concat('visitor|', visitor_id)), visitor_id) AS new_id
FROM (SELECT DISTINCT visitor_id FROM raw);

CREATE OR REPLACE TEMP TABLE order_map AS
SELECT transaction_id AS old_id,
       ROW_NUMBER() OVER (ORDER BY md5_number_lower(concat('order|', transaction_id)), transaction_id) AS new_id
FROM (SELECT DISTINCT transaction_id FROM raw WHERE transaction_id IS NOT NULL);

-- Clean events. Exact duplicate rows are dropped. A session is a visitor's
-- events with no gap longer than 30 minutes.
CREATE OR REPLACE TABLE events AS
WITH clean AS (
    SELECT DISTINCT
           make_timestamp(r.ts_ms * 1000) AS ts,
           v.new_id AS visitor_id, r.event, r.item_id, o.new_id AS transaction_id
    FROM raw r
    JOIN visitor_map v ON v.old_id = r.visitor_id
    LEFT JOIN order_map o ON o.old_id = r.transaction_id
    WHERE r.event IN ('view', 'addtocart', 'transaction')
),
gaps AS (
    SELECT *,
           ts - LAG(ts) OVER (PARTITION BY visitor_id ORDER BY ts, event, item_id) AS gap
    FROM clean
)
SELECT ts,
       visitor_id,
       SUM(CASE WHEN gap IS NULL OR gap > INTERVAL 30 MINUTE THEN 1 ELSE 0 END) OVER (
           PARTITION BY visitor_id ORDER BY ts, event, item_id
           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
       )::INTEGER AS session_no,
       event, item_id, transaction_id
FROM gaps;

CREATE OR REPLACE TABLE sessions AS
SELECT visitor_id,
       session_no,
       MIN(ts)                                        AS started_at,
       MAX(ts)                                        AS ended_at,
       COUNT(*) FILTER (WHERE event = 'view')         AS views,
       COUNT(*) FILTER (WHERE event = 'addtocart')    AS carts,
       COUNT(DISTINCT transaction_id)                 AS orders,
       COUNT(*) FILTER (WHERE event = 'transaction')  AS items_bought
FROM events
GROUP BY visitor_id, session_no;

-- Weekly metrics. Weeks start on Monday (UTC). A week is complete when the
-- log covers all seven days of it.
CREATE OR REPLACE TABLE weekly_metrics AS
WITH bounds AS (
    SELECT MIN(ts) AS first_ts FROM events
),
by_week AS (
    SELECT date_trunc('week', started_at)::DATE           AS week,
           COUNT(DISTINCT visitor_id)                     AS active_visitors,
           COUNT(*)                                       AS sessions,
           SUM(views)                                     AS views,
           SUM(orders)                                    AS orders,
           SUM(items_bought)                              AS items_bought,
           COUNT(*) FILTER (WHERE carts > 0)              AS sessions_with_cart,
           COUNT(*) FILTER (WHERE orders > 0)             AS sessions_with_order
    FROM sessions
    GROUP BY 1
)
SELECT w.week,
       (w.week >= date_trunc('week', b.first_ts + INTERVAL 6 DAY)::DATE
        AND w.week + 7 <= m.as_of)                        AS complete,
       w.active_visitors,
       w.sessions,
       w.views,
       w.views / w.sessions                               AS views_per_session,
       w.sessions_with_cart / w.sessions                  AS cart_rate,
       w.sessions_with_order / w.sessions                 AS session_conversion,
       w.orders,
       w.items_bought / NULLIF(w.orders, 0)               AS items_per_order
FROM by_week w CROSS JOIN bounds b CROSS JOIN meta m
ORDER BY w.week;

-- Alerts. A metric raises an alert in a complete week when it is further from
-- the average of the four complete weeks before than its threshold allows.
-- The thresholds sit above the largest change that each metric shows in the
-- quiet weeks of the real log.
CREATE OR REPLACE TABLE alerts AS
WITH long AS (
    SELECT week, 'active_visitors'    AS metric, active_visitors::DOUBLE    AS value, 0.15 AS threshold FROM weekly_metrics WHERE complete
    UNION ALL
    SELECT week, 'views_per_session'  AS metric, views_per_session::DOUBLE  AS value, 0.10 AS threshold FROM weekly_metrics WHERE complete
    UNION ALL
    SELECT week, 'cart_rate'          AS metric, cart_rate::DOUBLE          AS value, 0.25 AS threshold FROM weekly_metrics WHERE complete
    UNION ALL
    SELECT week, 'session_conversion' AS metric, session_conversion::DOUBLE AS value, 0.30 AS threshold FROM weekly_metrics WHERE complete
    UNION ALL
    SELECT week, 'orders'             AS metric, orders::DOUBLE             AS value, 0.35 AS threshold FROM weekly_metrics WHERE complete
    UNION ALL
    SELECT week, 'items_per_order'    AS metric, items_per_order::DOUBLE    AS value, 0.15 AS threshold FROM weekly_metrics WHERE complete
),
with_baseline AS (
    SELECT *,
           AVG(value) OVER (PARTITION BY metric ORDER BY week ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS baseline,
           COUNT(*)   OVER (PARTITION BY metric ORDER BY week ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING) AS baseline_weeks
    FROM long
)
SELECT week,
       metric,
       value,
       baseline,
       value / baseline - 1                                              AS change,
       threshold,
       COALESCE(baseline_weeks = 4 AND ABS(value / baseline - 1) > threshold, FALSE) AS fired
FROM with_baseline
ORDER BY week, metric;

CREATE OR REPLACE TABLE table_notes AS
SELECT * FROM (VALUES
    ('events',         'One row per logged event. event is view, addtocart or transaction. ts is UTC. session_no counts a visitor''s sessions (a new session starts after 30 minutes without an event). transaction_id is set on transaction rows; one order can have several rows, one per item. The log starts on '
                       || (SELECT strftime(MIN(ts), '%Y-%m-%d') FROM events)
                       || '. Nothing is known about visitors before that day, so in the first weeks of the log almost every visitor looks new and the number of returning visitors grows for that reason alone.'),
    ('sessions',       'One row per visitor and session: start and end time, views, carts, orders (distinct transaction ids) and items_bought (transaction rows).'),
    ('weekly_metrics', 'One row per week (Monday start, UTC). A session belongs to the week in which it started. views_per_session = views / sessions. cart_rate = sessions with an add to cart / sessions. session_conversion = sessions with an order / sessions. items_per_order = transaction rows / orders. complete is false for a week that the log does not cover in full.'),
    ('alerts',         'One row per complete week and metric: value, baseline (average of the four complete weeks before), change (value / baseline - 1), threshold, and fired (true when the change is larger than the threshold in either direction).')
) AS t(table_name, note);
