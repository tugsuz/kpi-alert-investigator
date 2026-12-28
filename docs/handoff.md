# Handoff: running the investigator on your own warehouse

This page is for the team that would take the investigator over. It says what
to change, what to watch and what can go wrong.

## What it needs

- A warehouse it can read, with a table of weekly metrics and the raw events
  behind them.
- An alert: metric, week, value, baseline, change and threshold.
- A model API key, kept in the environment of the job. The key is never passed
  to the warehouse server.
- A person who approves memos.

## What it costs and which model to take

Measured on 28 December 2026 on 31 held-out alerts:

| System | Right cause | Memos with every number confirmed | Cost per investigation | Time |
|---|---:|---:|---:|---:|
| Haiku 5.5, queries only | 24 | 29 | 0.3 cents | 17 s |
| Haiku 5.5 with the runbook | 31 | 27 | 0.3 cents | 18 s |
| Sonnet 5.6, queries only | 31 | 30 | 4.5 cents | 18 s |
| Sonnet 5.6 with the runbook | 31 | 29 | 5.6 cents | 21 s |

Start with the small model and a runbook of your own. Use the large model for the
time in which you have no runbook yet. Plan for some memos that come back: about
one in ten had a number that the rerun did not confirm, and those cannot be
approved.

## 1. Connect your warehouse

`investigator/server.py` serves three tools over MCP: `list_tables`,
`describe_table` and `run_query`. It reads a DuckDB file here. For another
database, replace `connect()` and the three methods of `Warehouse`, and keep
the rest.

Keep both layers of protection:

1. `investigator/guard.py` refuses everything except a single SELECT and gives
   the reason. It is there for clear error messages, not for safety.
2. The connection itself must not be able to write. Here that is a read-only
   connection with file and network access off. On a shared warehouse, give the
   server its own role with read access to the reporting tables and nothing
   else, a statement timeout, and no access to tables with personal data.

The server cuts every result to 200 rows and about 6,000 characters, stops a
query after 20 seconds and writes each query to a log file. Keep the log. It is
the record of what the agent looked at.

`table_notes` holds one sentence per table. The agent reads it first, so this
is where metric definitions belong.

## 2. Feed it your alerts

`investigator/replay.py` is the weekly job. It reads the `alerts` table and
investigates the strongest alert of the week. In this repository it first
rebuilds the warehouse from the raw log as it stood at the end of that week.
On a live warehouse that step falls away: point the server at the warehouse
and read its alert table. If your alerts come from another tool, build the
same six fields from its payload and call `agent.investigate`.

The weekly job is safe to run twice. A week and metric that already has a memo
is skipped.

```
# every Monday at 06:00, for the week that started seven days before
0 6 * * 1  cd /srv/alert-investigator && python -m investigator.replay --data /data/events.parquet --queue /srv/queue --from $(date -d '7 days ago' +\%F)
```

## 3. Put your own knowledge in the runbook

`skills/alert-investigation/SKILL.md` is the runbook. It is plain text in the
order an analyst would work. When the team meets a new kind of fault:

1. Add the cause and one sentence on what it looks like to `CAUSES` in
   `investigator/memo.py`.
2. Add the step that finds it to the runbook.
3. Add cases of it to the bench (`worlds/shop/faults.py` and
   `bench/make_cases.py`), and run the tune half again before trusting it.

Do not skip step 3. A runbook change that was not run on the bench is a guess.
Run each version twice. With the same runbook 2 to 5 of 31 answers changed here.
`python -m evals.rounds` puts the runs next to each other.

## 4. Put the approval page behind your login

`python -m investigator.app --queue PATH` listens on 127.0.0.1 and has no
login. The approver types a name. In a company, serve it behind the company
login and take the name from there.

An approved memo is written to `PATH/outbox` as a markdown file. Sending it to
a channel or a ticket system is one function to add at the end of
`Queue.decide`. Keep it after the approval, never before.

## What to watch

| Signal | Where | What it means |
|---|---|---|
| Memos with a number that was not confirmed | The page, column Numbers | The model wrote a number that its own query does not give. These cannot be approved. If the share grows, something changed in the model or the data |
| Memos rejected by people | `queue.sqlite`, column `status` and `note` | The cause was wrong or the memo was not useful. Read the notes. They are the next cases for the bench |
| Refused queries | `queries.jsonl` in the queue folder, lines with `"ok": false` | The model tried something the guard does not allow. A few are normal. Many mean the prompt or the table notes are unclear |
| Cost per investigation | Every memo and record carries `usd` | The weekly job has a spending limit (`--budget`). It stops when the limit is reached |
| Runs that end without a memo | Output of the weekly job | The query limit or the limit on model calls was hit |

## What it does not do

- It does not fix anything. It reads and writes a memo.
- It picks one cause from a fixed list. A cause that is not on the list will be
  forced into the nearest one. The memo field "what the data cannot say" is the
  place where that should show.
- It investigates one alert per week, the strongest. Other alerts of the same
  week are named in the ticket but get no memo of their own.
- It was tested on one shop log with faults that I planted. See the limits in
  the README.
