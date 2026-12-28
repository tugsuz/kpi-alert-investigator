# An Agent That Investigates Metric Alerts, and a Test of Whether It Is Right

When a weekly metric of an online shop moves, someone has to find out why.
This project gives that first pass to an agent. The agent queries the warehouse
through a read-only tool, names one cause out of ten and backs it with numbers.
A second step runs every number again. A person approves the memo before
anything is sent. A bench of 62 alerts with known causes measures how often the
agent is right, against a baseline without tools.

**Status, 27 December 2026.** Everything below runs and is tested without a
model: 54 tests and an offline demo. The model runs on the bench have not been
made yet, so the Results section is still empty. The task, the cases, the
measures and the bar the agent has to clear were fixed first, in
[`docs/brief.md`](docs/brief.md).

```mermaid
flowchart LR
    A[Weekly alert] --> B[Investigator<br>model + runbook]
    B <-->|read-only SQL over MCP| C[(Warehouse)]
    B --> D[Memo<br>one cause, numbers with their queries]
    D --> E[Reviewer<br>runs every query again]
    E --> F[Approval page<br>a person decides]
    F --> G[Outbox]
```

## Try it in a minute

No API key and no download needed. The demo writes a made-up event log, plants
bot traffic in one week and runs the real pieces on it. Only the model's
answers come from a script.

```
pip install -r requirements.txt
python -m investigator.demo
python -m investigator.app --queue demo_out/queue     # then open http://127.0.0.1:8000
pytest
```

![The approval page with the memo of the offline demo: the cause, three numbers with their queries, each marked as confirmed by the rerun, and the buttons to approve or reject](docs/approval_page.png)

The picture shows the memo of the offline demo. The data are made up and the
text comes from a script. It shows what the person on call would see.

## Where the idea comes from

In [ecommerce-product-metrics](https://github.com/tugsuz/ecommerce-product-metrics)
I built weekly metrics and an alert from the public Retailrocket event log, and
traced the July 2015 visitor peak by hand: six queries that cut the metric by
visitor type, day, hour and product. That is the work this agent is meant to do.
The same log is the warehouse here.

## How it is measured

A case is one alert with a known cause.

| Kind | Cases | Where the answer comes from |
|---|---:|---|
| Real | 4 | Alerts that the real log raises on its own. I traced them by hand in the earlier project |
| Planted | 48 | Eight kinds of data fault or real change, written into the raw log by code: duplicate events, a tracking outage, a missing event type, bot traffic, a surge of new visitors, a catalog outage, a promotion, duplicate orders |
| Control | 10 | A real alert with no fault in the alert week: an inflated baseline, or a broad rise or fall in traffic |

Half of the cases are for tuning the runbook and the prompts. The other half
is run once at the end, and only that half is reported.

Three systems get the same alert and the same list of causes:

| System | What the model has |
|---|---|
| `no_tools` | The weekly metric table. No queries |
| `tools` | Read-only SQL on the warehouse, at most 25 queries |
| `tools_runbook` | The same, plus the team runbook in [`skills/alert-investigation/SKILL.md`](skills/alert-investigation/SKILL.md) |

Four things are measured: whether the memo names the right cause, how often a
fault is blamed when there is none, whether every number in the memo comes out
the same when its query is run again, and the cost of one investigation.

Before any model call I checked that every case can be decided from the data.
`bench/check_cases.py` runs nine fixed queries per case and applies fixed
rules. The check found two faults that left the wrong trace. One of them, a
control, pushed traffic into the shop's quiet hours and so looked like the real
July peak. Both were fixed before a model had seen them, and the rules now name
the cause in 62 of 62 cases. That number is a ceiling for known faults, not a
result: I wrote the rules with the fault code in front of me.

## Results

Not run yet. This section will hold, for each system and model, the right
causes out of the 31 held-out cases with a 95% interval, the false blame count,
the share of memos whose numbers were all confirmed, and the cost per
investigation.

One reference is fixed already. A lookup table that maps the alert's metric and
direction to the most common cause gets 17 of the 31 held-out cases right
without looking at the warehouse. An agent has to beat that.

## Design choices

**The agent can only read.** Two layers enforce it. `investigator/guard.py`
accepts a single SELECT statement and says why it refuses anything else. Under
it, the database connection is opened read-only, with file and network access
switched off and its settings locked. The tests check both layers: writes, file
reads and setting changes are refused even when the first layer is skipped.

**The memo is data, not prose.** The agent hands it in through a tool with a
fixed set of fields. Each piece of evidence is a claim, a query that returns one
number, and that number. A memo that does not fit is sent back to the agent.

**The reviewer is code.** It runs each evidence query again and compares the
result with the number in the memo. A rerun does not need a model, and it
cannot be talked into agreeing.

**A person decides.** Memos wait in a queue. Nothing reaches the outbox without
an approval with a name on it, and a memo with a number that the rerun did not
confirm cannot be approved at all. The server refuses it, not only the page.

**The loop is small and can be tested without a model.** It is about 200 lines
on the Messages API. A scripted stand-in for the model drives it in the tests,
so tool errors, the query limit, a rejected memo and the spending limit are all
covered offline. The warehouse tools are a separate MCP server and the runbook
is a skill file, so neither is tied to this loop.

**Every paid run has a dollar limit.** The bench stops at the limit, keeps what
is done and goes on from there when started again.

## How it is built

| File | What it does |
|---|---|
| `docs/brief.md` | The task, the cases, the measures and the bar, fixed before the first model call |
| `worlds/shop/build.sql` | Builds events, sessions, weekly metrics and the alert table from the raw log |
| `worlds/shop/faults.py` | Eleven ways to plant a fault or a control into the raw log |
| `worlds/shop/world.py` | Builds the database of one case: the log up to the end of one week, with or without a fault |
| `worlds/shop/synthetic.py` | A made-up log for the tests and the demo |
| `bench/make_cases.py`, `bench/cases.json` | The 62 cases, their answers and the split |
| `bench/check_cases.py` | Checks with fixed rules that every case can be decided from the data |
| `investigator/guard.py` | The rule for SQL that is accepted |
| `investigator/server.py` | The MCP server: `list_tables`, `describe_table`, `run_query`, with limits on time, rows and size, and a query log |
| `skills/alert-investigation/SKILL.md` | The team runbook, in Agent Skill format |
| `investigator/model.py` | The call to the model, the prices, the spending limit, and the scripted stand-in |
| `investigator/agent.py` | The investigation loop and the three systems |
| `investigator/memo.py` | The memo, the list of causes, and the checks on a memo |
| `investigator/review.py` | The reviewer |
| `investigator/queue.py`, `investigator/app.py` | The approval queue and its page |
| `investigator/replay.py` | The weekly job, replayed over past weeks |
| `investigator/demo.py` | The offline demo |
| `evals/run_bench.py` | Runs the systems over the cases, with resume and a spending limit |
| `evals/score.py`, `evals/stats.py` | The result tables, the Wilson interval and the exact McNemar test |
| `evals/show.py` | Prints saved runs as text, to read what an investigation did |
| `tests/` | 54 tests. None needs the API or the real data |
| `docs/handoff.md` | What a team needs to know to run this on its own warehouse |

## Run it on the real log

```
# download events.csv from https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset into data/
read -s ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY     # paste the key; it is not shown and not saved

python -m evals.run_bench --data data/events.csv --out out --phase pilot    # 3 cases, limit $3
python -m evals.run_bench --data data/events.csv --out out --phase tune     # 31 cases, limit $25
python -m evals.run_bench --data data/events.csv --out out --phase test --final

python -m investigator.replay --data data/events.csv --queue out/queue --from 2015-06-29 --to 2015-08-10
python -m investigator.app --queue out/queue
```

The pilot prints the cost per investigation and what a full half would cost at
that rate. `python -m bench.make_cases --data data/events.csv` rebuilds
`bench/cases.json` from the log and stops if a case does not raise the alert it
is meant to raise.

## Limits

- **31 held-out cases are few.** At 24 right out of 31, the 95% interval runs
  from 60% to 89%. The test can tell a system that works from one that does
  not. It cannot rank two good systems.
- **I made the faults.** 58 of the 62 cases are planted by my own code, and I
  wrote the runbook too. The bench measures known kinds of fault. It says
  nothing about a kind nobody thought of.
- **The reviewer checks numbers, not reasoning.** It confirms that each number
  is what its query returns. Whether those numbers support the cause is for
  the person who approves.
- **One cause per case.** Real alerts can have two causes at once.
- **One run per case.** How much a model's answer varies from run to run is not
  measured.
- **No time saved is measured.** There is no team here, so only the memo is
  scored.
- **The page has no login.** It listens on the local machine only. In a company
  it belongs behind the company's login, and the approver's name should come
  from that login.
- The data are not in this repository. Retailrocket publishes them under
  CC BY-NC-SA 4.0 (https://creativecommons.org/licenses/by-nc-sa/4.0/). This
  project is non-commercial and reports only aggregate results.

## Similar work

Two public projects do nearly the same task. Both publish how often they are
right.

- [Why Did It Drop?](https://github.com/AKSHAYKUMARDHAR/Why-Did-It-Drop) plants
  incidents into copies of real sessions from Google's demo store. It has 70
  cases and holds back 40 of them.
- [Metric Investigator](https://github.com/igorazevedo3/metric-investigator)
  works on made-up shop data, with 25 cases. A person approves its suspicions
  before it tests them.

In this project the agent writes its own SQL through a server that can only
read. Every query of the memo is run again before a person sees it. Four of the
alerts come from a real log, and ten cases have no fault at all.

## License

Code: MIT, see `LICENSE`. The data keep the licence of their source.
