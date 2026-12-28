---
name: alert-investigation
description: How to investigate a weekly metric alert on the shop event log and decide between the known causes. Use it when an alert has fired and the cause is not known yet.
---

# Investigating a metric alert

Work from the top down. Each step either points to a cause or rules some out.
Compare the alert week with the four weeks before it, per day where you can.
Write DuckDB SQL. Aggregate in the query and keep results small.

## 1. Read the alert and the history

Look at `weekly_metrics` for the last nine weeks and at `alerts` for the earlier
weeks. Ask first whether the alert week is the odd one, or the baseline is.
If the alert week looks like the weeks before the baseline window, and the
baseline weeks themselves stand out (for example they raised alerts of their
own), the cause is `baseline_artifact`. Check this before anything else when
visitors are "down".

## 2. Size it by day

Count events, visitors, sessions and orders per day (`ts::DATE`) for the alert
week and the weeks before. Then per hour for any day that looks odd.

- Hours or days with almost no events of any type: `tracking_outage`.
- Every day moves by about the same share: keep going.

## 3. Split by event type

Count views, add to carts and transactions per day.

- One type falls to near zero on some days while views stay normal:
  `missing_event_type`.

## 4. Look for repeats

Count events that repeat the event before them: same visitor, same item, same
event type, at most five seconds apart (use `LAG` over
`PARTITION BY visitor_id, item_id, event ORDER BY ts`). Give the share per day.

- The share jumps on some days for views or for all types: `duplicate_events`.
- Only purchases repeat, each time under a new `transaction_id`:
  `duplicate_orders`. Check this when orders are up but the number of sessions
  with an order is not.

## 5. Look for a few heavy visitors

List the visitors with the most views in the alert week, and compare the top
of that list with an earlier week.

- A handful of visitors with thousands of views each: `bot_traffic`. The rest
  of the traffic then looks normal once they are left out.

## 6. Look at who came and what they did

Split the week's visitors into new (first seen in this week) and seen before.
For each group give visitors, sessions, the share of sessions with one view
only, and orders.

- Many more new visitors, mostly one view, almost no extra orders, often
  bunched on some days or hours: `new_visitor_surge`.
- More visitors and clearly more orders: go to step 7.

## 7. Look at the items

- Share of the top 20 items in views and in orders, against the weeks before.
  A few items that take a much larger share, with many orders: `promotion`.
- Events per block of item ids (`item_id // 50000`), against the weeks
  before. One block near zero while the others are normal: `catalog_outage`.

## 8. If nothing stands out

If days, hours, event types, visitors, new and returning visitors, items and
the rates per session all moved together or not at all, the cause is
`broad_change`. Say which splits you checked.

## The memo

- Name one cause. Say how sure you are.
- Give two to five numbers. Each must come from one query that returns a
  single number. Include one number that rules out the nearest other cause.
- Say what the data cannot tell (the log has no traffic source, no prices and
  no error logs).
- Suggest one next step for the team.
