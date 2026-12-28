"""The approval queue. A memo waits here until a person approves or rejects it.

Nothing leaves the system without that decision. An approved memo is written
to the outbox folder, which stands in for the team's channel or ticket system.
A memo with a number that the reviewer could not confirm cannot be approved.
"""
import contextlib
import datetime
import json
import os
import sqlite3

from investigator import memo as memo_rules


class Refused(Exception):
    """The decision is not allowed. The message says why."""


class Queue:
    def __init__(self, folder):
        self.folder = folder
        self.outbox = os.path.join(folder, "outbox")
        os.makedirs(self.outbox, exist_ok=True)
        self.path = os.path.join(folder, "queue.sqlite")
        with self.open() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS memos ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, week TEXT, metric TEXT, cause TEXT, confidence TEXT, "
                "numbers_ok INTEGER, record TEXT, review TEXT, status TEXT, decided TEXT, decided_by TEXT, note TEXT)")
            con.commit()

    def open(self):
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return contextlib.closing(con)

    def add(self, record, checked):
        """Put the memo of a finished investigation into the queue and return its number."""
        if not record.get("memo"):
            raise Refused("The investigation ended without a memo.")
        with self.open() as con:
            cursor = con.execute(
                "INSERT INTO memos (created, week, metric, cause, confidence, numbers_ok, record, review, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
                (now(), record["week"], record["alert"]["metric"], record["memo"]["cause"], record["memo"]["confidence"],
                 int(bool(checked and checked["numbers_ok"])), json.dumps(record), json.dumps(checked)))
            con.commit()
            return cursor.lastrowid

    def has(self, week, metric):
        with self.open() as con:
            return con.execute("SELECT COUNT(*) FROM memos WHERE week = ? AND metric = ?", (week, metric)).fetchone()[0] > 0

    def items(self):
        """All memos, the waiting ones first, without the long fields."""
        with self.open() as con:
            rows = con.execute(
                "SELECT id, created, week, metric, cause, confidence, numbers_ok, status, decided, decided_by, note "
                "FROM memos ORDER BY status = 'pending' DESC, id DESC").fetchall()
        return [dict(row) for row in rows]

    def get(self, memo_id):
        with self.open() as con:
            row = con.execute("SELECT * FROM memos WHERE id = ?", (memo_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["record"], item["review"] = json.loads(item["record"]), json.loads(item["review"])
        return item

    def decide(self, memo_id, decision, who, note=""):
        """Approve or reject a waiting memo. Approval writes the memo to the outbox and returns the file's path."""
        who, note = (who or "").strip(), (note or "").strip()
        if decision not in ("approve", "reject"):
            raise Refused("The decision must be approve or reject.")
        if not who:
            raise Refused("A name is needed, so that the decision can be traced to a person.")
        item = self.get(memo_id)
        if item is None:
            raise Refused("There is no memo with this number.")
        if item["status"] != "pending":
            raise Refused(f"This memo was already {item['status']} by {item['decided_by']}.")
        if decision == "approve" and not item["numbers_ok"]:
            raise Refused("A memo with a number that could not be confirmed cannot be approved. Reject it.")
        sent = None
        if decision == "approve":
            record = item["record"]
            text = memo_rules.to_markdown(record["memo"], record["alert"], record["week"], item["review"])
            text += f"\n---\nApproved by {who} on {now()}." + (f" Note: {note}" if note else "") + "\n"
            sent = os.path.join(self.outbox, f"{item['week']}_{item['metric']}_{memo_id}.md")
            with open(sent, "w") as f:
                f.write(text)
        with self.open() as con:
            con.execute("UPDATE memos SET status = ?, decided = ?, decided_by = ?, note = ? WHERE id = ? AND status = 'pending'",
                        ("approved" if decision == "approve" else "rejected", now(), who, note, memo_id))
            con.commit()
        return sent


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
