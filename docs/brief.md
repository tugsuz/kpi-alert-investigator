# Brief

Written on 27 December 2026, before the first model call. It fixes the task,
the cases, the measures and the bar, so that the results cannot shape them.
Later changes are listed at the end with their date and reason.

## The task

A data team watches weekly metrics of an online shop. A rule raises an alert
when a metric moves away from the average of the four weeks before. Someone
then has to find out why: open the warehouse, cut the metric by day, by event
type, by visitor group and by item, decide whether the data are broken or the
shop really changed, and write it up.

I did that by hand once, for the July 2015 visitor peak in
[ecommerce-product-metrics](https://github.com/tugsuz/ecommerce-product-metrics).
It took six queries.

This project asks whether an agent can do that first pass, and it measures the
answer. The agent reads the alert, queries the warehouse through a read-only
tool, and writes a memo that names one cause and gives the numbers behind it.
A second step reruns every number. A person approves the memo before it is
sent to anyone.

## Who would use it

The analyst on call for the data team. They get a checked memo to approve or
reject in place of a bare alert.

## Data

The public Retailrocket event log: 2.76 million views, add to carts and
purchases of an online shop from May to September 2015. Retailrocket publishes
it under CC BY-NC-SA 4.0. The data are not in this repository.

The shop is rebuilt from the log for every case (`worlds/shop/build.sql`):
cleaned events, sessions with a 30 minute gap rule, weekly metrics and the
alert table. Visitor and order ids are given new numbers in every build, so
rows that a fault added cannot be told apart by their ids.

## The alert rule

A metric raises an alert when it differs from the average of the four complete
weeks before by more than its threshold.

| Metric | Threshold |
|---|---:|
| active_visitors | 15% |
| views_per_session | 10% |
| cart_rate | 25% |
| session_conversion | 30% |
| orders | 35% |
| items_per_order | 15% |

The 15% for visitors comes from the earlier project. I set the other five
above the largest change that each metric shows in the real log, so that the
real log raises visitor alerts only. A real team could not look ahead like
that. It matters little here, because the question is what happens after an
alert, not when to raise one.

## Causes

The investigator has to pick one of ten causes. The list and its wording are
in `investigator/memo.py` and go into every prompt.

| Cause | How a case of it is made |
|---|---|
| duplicate_events | Every event (or every view) of two to five days is written a second time, one to four seconds later |
| tracking_outage | All events of 42 to 66 hours in a row are removed |
| missing_event_type | All add to carts, or all purchases, of three to five days are removed |
| bot_traffic | 1 to 40 new visitors request 1,200 to 45,000 item pages each, one every few seconds |
| new_visitor_surge | 20% to 35% extra first-time visitors with one or two views and no orders. As in the real July peak, more than half of them come on the weekend, and the shop's quiet hours (07:00 to 13:00 UTC) get more of them than usual |
| catalog_outage | All events on one block of item ids are removed for the week |
| promotion | 8% to 30% extra visitors who come for 5 to 40 items and buy them more often than usual |
| duplicate_orders | Every purchase of three to five days is written a second time under a new order number, 5 to 25 seconds later |
| baseline_artifact | Nothing in the alert week. Visitor surges are added to three of the four weeks before it |
| broad_change | 18% to 25% of the week's visitors, picked at random, are removed, or are copied as new visitors with the same behaviour |

The last two are controls: the alert is real, but there is no fault in the
alert week. Naming a fault on such a case is counted as false blame.

## Cases

62 cases in `bench/cases.json`, written by `bench/make_cases.py`.

| Kind | Cases | Where the answer comes from |
|---|---:|---|
| Real | 4 | The log raises four visitor alerts on its own. Two are the July peak, which the earlier project traced to new one-visit visitors (new_visitor_surge). Two are August weeks that are normal weeks measured against a baseline that still holds the peak (baseline_artifact). I fixed these answers in that project, before this one existed |
| Planted | 48 | Eight causes, six cases each, with different weeks, sizes and positions inside the week. Six are data faults. Two, the visitor surge and the promotion, are real changes in the shop |
| Control | 10 | Four with an inflated baseline, three with a broad drop, three with a broad rise |

Every case must raise the alert it is meant to raise, or the build stops.

The cases are split into two halves of 31 by taking the cases of each cause in
turn. Each half has 2 real, 24 planted and 5 control cases.

- **Tune half.** I may look at every run on it and change the runbook and the
  prompts as often as I like.
- **Test half.** Run once, at the end, at a fixed commit. The results in the
  README come from this half only.

## Checks on the cases before the first model call

`bench/check_cases.py` checks that every case can be decided from the data. It
runs nine queries per case and applies fixed rules in the order of the runbook.
The rules name the cause in 62 of 62 cases. They are no rival to the
investigator: I wrote them with the fault code in front of me and set their
thresholds on these same cases, so their score is a ceiling for known faults.

The check changed two faults before any model had seen them.

- The broad rise first moved its copied visitors by up to six hours. That
  pushed traffic into the shop's quiet hours, which is also a trace of the
  real July peak, so a control looked like a surge. The copies now move by one
  to ten minutes.
- The planted surge first put 70% of its visitors into the shop's six quiet
  hours. The real peak is milder: roughly 55% of its extra visitors came on
  the weekend and roughly 15% in those hours. The planted surge now follows
  the real one.

For this check I looked at summary signals of all 62 cases, the test half
included. No change to the runbook or the prompts came from it.

## Systems

All three get the same alert text and the same list of causes.

| System | What the model has |
|---|---|
| no_tools | The weekly metrics of the last nine weeks and the list of earlier alerts. One call, no queries |
| tools | Read-only SQL on the warehouse through the MCP server, at most 25 queries |
| tools_runbook | The same, plus the team runbook in `skills/alert-investigation/SKILL.md` |

Each is run with Claude Haiku 5.5 and Claude Sonnet 5.6.

One more reference needs no model: a lookup table that maps the alert's metric
and direction to the most common cause in the tune half. It gets 17 of the 31
test cases right. A system that cannot beat it has learned nothing from the
warehouse.

## Measures

1. **Right cause.** The memo names the case's cause. A run that ends without a
   memo counts as wrong. This is the main measure.
2. **False blame.** On the six test cases whose answer is baseline_artifact or
   broad_change, the share of memos that name a fault.
3. **Numbers confirmed.** The share of memos in which every evidence number
   comes out the same when its query is run again (within 1%).
4. **Cost.** Dollars, queries and model calls per investigation.

Accuracy is reported with a 95% Wilson interval. Two systems are compared on
the same cases with an exact McNemar test.

## The bar

I will call the investigator useful if the tools_runbook system, on the test
half, with at least one of the two models:

1. names the right cause in at least 24 of 31 cases,
2. beats the no_tools system of the same model, with p below 0.05,
3. names a fault on at most 1 of the 6 no-fault cases,
4. has every number confirmed in at least 28 of 31 memos.

If it misses a line, the README says which one.

## What this cannot show

- **31 cases are few.** At 24 of 31 the 95% interval runs from 60% to 89%.
  The test can tell a system that works from one that does not. It cannot rank
  two good systems.
- **I made the faults.** 58 of 62 cases are planted by my own code, and I also
  wrote the runbook. A team's runbook lists the faults the team has met before,
  so this is the normal use of a runbook, but it means the bench measures known
  kinds of fault. It says nothing about a kind nobody thought of.
- **The reviewer checks numbers, not reasoning.** A memo can have numbers that
  are all true and still name the wrong cause. Measure 3 says that the numbers
  can be trusted. Only measure 1 says that the conclusion is right.
- **One answer per case.** Real alerts can have two causes at once. No case
  here does.
- **One run per case.** Model answers vary from run to run. That spread is not
  measured.
- **No analysts.** Time saved for a person is not measured, because there is
  no team here. Only the memo is measured.
- **One shop, one log, 2015.**

## Changes after 27 December 2026

- **28 December, after the pilot** (18 runs on three cases of the tune half):
  `list_tables` names the columns of each table. In the pilot 9 of 91 queries
  failed because the model had guessed a column name.
- **28 December, tuning.** Three rounds on the tune half with the runbook, all
  with Haiku, the third also with Sonnet. Rounds one and two had the same
  runbook. It was rewritten after round two and got a few more sentences after
  round three. A fourth round with Haiku checks those sentences. The test half
  follows only if both of its runs name at least 29 of 31 causes and blame a
  fault on at most one of the six no-fault cases.
- **28 December, after round four.** Both runs named 29 of 31 causes and blamed no
  fault, so the test half was run, once, at commit `8410591`. The runbook, the
  prompts and the tools stay as they were in that commit.
