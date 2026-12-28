---
name: alert-investigation
description: How to investigate a weekly metric alert on the shop event log and decide between the known causes. Use it when an alert has fired and the cause is not known yet.
---

# Investigating a metric alert

Work from the top down. Each step either points to a cause or rules some out.
Compare the alert week with the four weeks before it, per day where you can.
Write DuckDB SQL. Aggregate in the query and keep results small.

## 1. Read the alert and the history

Look at every complete week in `weekly_metrics`, from the start of the log, and
at `alerts` for the earlier weeks. Take the metric that raised the alert and
find its usual level, the level that most weeks have. Compare the alert week
with that level, and then the four weeks before it.

- The alert week is at the usual level and the weeks before it are not: the
  baseline is the odd one, and the cause is `baseline_artifact`. The weeks
  before need not have raised alerts of their own.
- The alert week is away from the usual level: go on.

Check this before anything else when visitors are "down".

## 2. Size it by day

Count events, visitors, sessions and orders per day (`ts::DATE`) for the alert
week and the weeks before. Then per hour for any day that looks odd.

- Count the days first. A week has seven. A day without events has no row in a
  `GROUP BY`, so a gap at the start or the end of the week is easy to miss.
- Days or hours that are missing or have almost no events of any type:
  `tracking_outage`.
- Every day moves by about the same share: go on.

## 3. Split by event type

Count views, add to carts and transactions per day.

- One type falls to near zero on some days while views stay normal:
  `missing_event_type`.

## 4. Look for repeats

Count events that repeat the event before them: same visitor, same item, same
event type (use `LAG` over `PARTITION BY visitor_id, item_id, event ORDER BY
ts`). Give the share per day.

- Views and add to carts, at most five seconds apart. The share jumps on some
  days: `duplicate_events`.
- Purchases, at most one minute apart. Check them whenever orders are up and
  the number of sessions with an order is not. Look at the `transaction_id` of
  the repeat:
  - A new id: the same purchase is counted as two orders, `duplicate_orders`.
    In a normal week that happens once or not at all.
  - The same id: the row was written twice, but the number of orders is right.
    That belongs to `duplicate_events`.

## 5. Look for a few heavy visitors

List the visitors with the most views in the alert week, and compare the top
of that list with an earlier week.

- A handful of visitors with thousands of views each: `bot_traffic`. The rest
  of the traffic then looks normal once they are left out.
- Visitors with many orders and a normal number of views are not bots. Go back
  to the purchases in step 4.

## 6. Look at who came and what they did

Split the week's visitors into new (first seen in this week) and seen before.
For each group give visitors, sessions, the share of sessions with one view
only, and orders.

In every week most visitors are new and leave after one view, so look at the
changes. Put the change in orders next to the change in visitors, both in
percent against the four weeks before.

- Orders grow by less than half as much as visitors (visitors up 20%, orders up
  5%), and the share of one-view sessions goes up: `new_visitor_surge`. The
  extra visitors did not buy. They are often bunched on some days or hours.
- Orders grow about as much as visitors, or more: the extra visitors buy, so it
  is no surge. Go to step 7.

## 7. Look at the items

- Views per item, against the four weeks before. Several items that had almost
  no views and now have hundreds each: `promotion`. Count views for this. Even
  a promoted item can have fewer than ten orders, and all of them together can
  be a small part of the week's orders. One or two such items turn up in a
  normal week.
- Share of the top 20 items in views and in orders, against the weeks before.
  Find the top 20 of each week anew. A few items that take a much larger share,
  with many orders: `promotion`.
- Events per block of item ids (`item_id // 50000`), against the weeks before.
  Count the blocks of both periods first, because a block without events has no
  row in a `GROUP BY`. Blocks that are missing or near zero while the others are
  normal: `catalog_outage`. All blocks up or down by about the same share: go to
  step 8.

## 8. If nothing stands out

If days, hours, event types, visitors, new and returning visitors, items and
the rates per session all moved together or not at all, the cause is
`broad_change`. Say which splits you checked.

## The memo

- Name one cause. Say how sure you are.
- Give two to five numbers. Each must come from one query that returns a
  single number, not a date. To show a gap, count the days or hours without
  events. Run each query exactly as you hand it in and copy its answer. Do not
  add, divide or round by hand.
- Include one number that rules out the nearest other cause.
- Say what the data cannot tell (the log has no traffic source, no prices and
  no error logs).
- Suggest one next step for the team.
