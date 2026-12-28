"""The weekly job and the offline demo, end to end, with the server as its own process."""
import duckdb

from investigator import demo, model, replay
from investigator.model import ScriptedModel, tool_use
from investigator.queue import Queue
from worlds.shop import faults, world

QUIET, LOUD = "2015-06-22", "2015-06-29"
COUNT = "SELECT COUNT(*) FROM events"


def log_with_bots(base, path):
    con = duckdb.connect()
    con.execute(f"CREATE TEMP TABLE raw AS SELECT * FROM read_parquet('{base}')")
    faults.bot_traffic(con, world.week_start_ms(LOUD), "r", bots=5, views_each=3000, step_s=3)
    con.execute(f"COPY raw TO '{path}' (FORMAT parquet)")
    con.close()


def one_investigation():
    def write_memo(messages):
        events = demo.number_in(messages)
        return [tool_use("submit_memo", {
            "cause": "bot_traffic", "confidence": "medium", "summary": "s", "cannot_tell": "c", "next_step": "n",
            "evidence": [{"claim": "Events.", "sql": COUNT, "value": events}, {"claim": "One.", "sql": "SELECT 1", "value": 1}]})]
    return [[tool_use("run_query", {"sql": COUNT})], write_memo]


def test_weekly_job_queues_new_alerts_only_once(base, tmp_path):
    log = str(tmp_path / "log.parquet")
    log_with_bots(base, log)
    queue, cache, lines = Queue(str(tmp_path / "queue")), str(tmp_path / "cache"), []

    assert replay.replay(log, queue, [QUIET, LOUD], None, None, cache=cache, say=lines.append) == []
    assert lines[0] == f"{QUIET}  no alert" and "views_per_session" in lines[1] and "dry run" in lines[1]

    script = ScriptedModel(one_investigation())
    numbers = replay.replay(log, queue, [QUIET, LOUD], script, model.HAIKU, model.Budget(1.0), cache=cache, say=lines.append)
    assert len(numbers) == 1 and "numbers confirmed" in lines[-1]
    item = queue.get(numbers[0])
    assert item["status"] == "pending" and item["week"] == LOUD and item["numbers_ok"] == 1 and item["record"]["queries"] == 1

    # the job can run twice without a second memo and without a model call
    again = ScriptedModel([])
    assert replay.replay(log, queue, [LOUD], again, model.HAIKU, cache=cache, say=lines.append) == []
    assert "already in the queue" in lines[-1] and again.calls == 0
    assert list(replay.mondays("2015-06-22", "2015-07-06")) == ["2015-06-22", "2015-06-29", "2015-07-06"]


def test_offline_demo(tmp_path):
    lines = []
    record, checked, queue_folder = demo.main(str(tmp_path / "demo"), say=lines.append)
    assert record["status"] == "memo" and record["queries"] == 4 and checked["numbers_ok"]
    assert [c["found"] for c in checked["checks"]][0] == 5
    assert Queue(queue_folder).items()[0]["status"] == "pending"
    text = "\n".join(lines)
    assert "bot_traffic" in text and "(checked)" in text and "investigator.app" in text
    assert (tmp_path / "demo" / "queries.jsonl").read_text().count("\n") == 4
