# An Agent That Investigates Metric Alerts, and a Test of Whether It Is Right

When a weekly metric of an online shop moves, someone has to find out why.
This project gives that first pass to an agent. The agent queries the warehouse
through a read-only tool, names one cause out of ten and backs it with numbers.
A second step runs every number again. A person approves the memo before
anything is sent. A bench of 62 alerts with known causes measures how often the
agent is right, against a baseline without tools.

**Result, 28 December 2026.** On 31 held-out alerts the agent with its runbook
named the right cause every time, with each of two models. Without queries the
same models were right in 21 and in 25 cases. The alerts are of known kinds, and
I planted most of them myself. [Results](#results) and [Limits](#limits) say
more. The task, the cases, the measures and the bar were fixed before the first
model call, in [`docs/brief.md`](docs/brief.md).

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

![The approval page with a memo from the held-out half: the cause is a catalog outage, with three numbers and their queries, each marked as confirmed by the rerun, and the buttons to approve or reject](docs/approval_page.png)

This is what the person on call sees. The memo in the picture is from the
held-out half (case c036). The small model wrote it for 0.6 cents.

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

Half of the cases are for tuning the runbook and the prompts. The other half was
run once, at the end. The results below come from that half.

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

| System | Model | Right cause | 95% interval | False blame | All numbers confirmed | Queries | Cost per run |
|---|---|---:|---:|---:|---:|---:|---:|
| no_tools | haiku | 21 of 31 (68%) | 50% to 81% | 0 of 6 | n/a | 0.0 | $0.0008 |
| tools | haiku | 24 of 31 (77%) | 60% to 89% | 0 of 6 | 29 of 31 | 6.0 | $0.0028 |
| tools_runbook | haiku | 31 of 31 (100%) | 89% to 100% | 0 of 6 | 27 of 31 | 7.1 | $0.0034 |
| no_tools | sonnet | 25 of 31 (81%) | 64% to 91% | 0 of 6 | n/a | 0.0 | $0.0118 |
| tools | sonnet | 31 of 31 (100%) | 89% to 100% | 0 of 6 | 30 of 31 | 7.5 | $0.0451 |
| tools_runbook | sonnet | 31 of 31 (100%) | 89% to 100% | 0 of 6 | 29 of 31 | 9.8 | $0.0559 |

This is the held-out half, run once on 28 December 2026 at commit `8410591`: 31
cases, three systems, two models (`claude-haiku-5-5` and `claude-sonnet-5-6`),
186 investigations, 3.71 dollars. A lookup table that maps the alert's metric and
direction to the most common cause of the tune half gets 17 of the 31 cases.

**The bar is passed, with Sonnet.** With the runbook it names the right cause in
all 31 cases, against 25 without queries (p = 0.031). It blames a fault in none
of the six cases that have none. Every number is confirmed in 29 of its 31 memos.
Haiku with the runbook is also right in all 31 cases, against 21 without queries
(p = 0.002). It misses the last line of the bar by one memo: every number is
confirmed in 27, and the bar asks for 28.

**With the runbook the small model names as many causes as the large one.** With queries
alone Haiku is right in 24 cases. The runbook adds the other seven (p = 0.016),
and all three catalog outages are among them. Sonnet finds all 31 causes without
the runbook. An investigation costs 0.3 cents with Haiku and 5.6 cents with
Sonnet, and takes about 20 seconds with both.

**An example.** In case c036 a part of the catalog is gone for a week. Haiku
without the runbook looks at days, visitors and single items, sees a drop
everywhere and says `broad_change`. The runbook tells it to count the blocks of
item ids in both periods first. It finds ten before and eight now, and names the
outage ([the investigation, step by step](results/test/c036_tools_runbook_haiku.txt)).

**Six memos have a number that the rerun does not confirm.** Four are from Haiku
and two from Sonnet, out of 62 memos with the runbook. The cause was right in all
six. Of the seven numbers in question four are within 4 percent of what the query
gives, such as 24 for 25. The others are further off, such as 0 for 0.89. The page
marks such a memo, and nobody can approve it.

All tables are in [results/test/summary.md](results/test/summary.md).

## How the runbook was tuned

Haiku ran with the runbook on the tune half. Every wrong investigation was read
step by step, the runbook was changed, and Haiku ran again. Each version ran
twice, which shows how much the answers change by themselves.

| Runbook | Right cause, two runs | Cases that changed between the two runs |
|---|---:|---:|
| First version | 28 and 27 of 31 | 5 |
| Rewritten after reading the wrong runs | 30 and 30 of 31 | 2 |
| A few more sentences, the version of the held-out run | 29 and 29 of 31 | 2 |

The wrong investigations had these reasons:

- **A group without events has no row.** A day or an item block with no events is
  missing from the result of a `GROUP BY`. The agent did not see that a weekend
  was gone, and later that whole item blocks were gone. The runbook now says to
  count the days and the blocks first.
- **The window was too short.** The runbook looked for repeated purchases within
  five seconds. The doubled orders came 5 to 25 seconds after the first.
- **The baseline was the odd one.** The agent compared the week with the four
  weeks before it, and those were high. The months before showed the usual level.
- **"Almost no extra orders" was not clear.** Visitors and orders had both
  risen, and the agent called a promotion a visitor surge. The runbook now
  compares the two changes in percent.

The last few sentences did not raise the score, and differences of one or two
cases are within what two runs of the same runbook show. In both runs of the
last version Haiku missed the same promotion, because it skipped the query per
item that the runbook asks for. So 31 of 31 is better than what the small model
does on average: over all three runs of this version it is right in 89 of 93.

What each run said about every case that was ever wrong is in
[results/tune/rounds.md](results/tune/rounds.md).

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
| `evals/rounds.py` | Puts several runs over the same cases next to each other |
| `evals/show.py` | Prints saved runs as text, to read what an investigation did |
| `results/` | The tables of the held-out half and of the tuning rounds, and one investigation in full |
| `tests/` | 61 tests. None needs the API or the real data |
| `docs/handoff.md` | What a team needs to know to run this on its own warehouse |

## Run it on the real log

```
# download events.csv from https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset into data/
read -s ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY     # paste the key; it is not shown and not saved

python -m evals.run_bench --data data/events.csv --out out --phase pilot    # 3 cases, about $0.40
python -m evals.run_bench --data data/events.csv --out out --phase tune     # 31 cases, about $3.70
python -m evals.run_bench --data data/events.csv --out out --phase test --final

python -m investigator.replay --data data/events.csv --queue out/queue --from 2015-06-29 --to 2015-08-10
python -m investigator.app --queue out/queue
```

The pilot prints the cost per investigation and what a full half would cost at
that rate. `python -m bench.make_cases --data data/events.csv` rebuilds
`bench/cases.json` from the log and stops if a case does not raise the alert it
is meant to raise.

## Limits

- **31 held-out cases are few.** Even with 31 right out of 31 the 95% interval
  starts at 89%. The test can tell a system that works from one that does not. It
  cannot rank two good systems.
- **I made the faults.** 58 of the 62 cases are planted by my own code, and I
  wrote the runbook too. The held-out cases have other weeks, sizes and places
  in the week, but the same ten causes. The bench measures known kinds of fault.
  It says nothing about a kind nobody thought of.
- **The reviewer checks numbers, not reasoning.** It confirms that each number
  is what its query returns. Whether those numbers support the cause is for
  the person who approves.
- **One cause per case.** Real alerts can have two causes at once.
- **One run per held-out case.** On the tune half two runs with the same runbook
  differ in 2 to 5 of 31 cases.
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
