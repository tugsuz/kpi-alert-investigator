"""A read-only MCP server over one DuckDB database.

It offers three tools: list_tables, describe_table and run_query. Every query
is checked by guard.py, runs with a time limit and a row limit, and is written
to a log file.

    python -m investigator.server --db PATH/case.duckdb --log PATH/queries.jsonl

The server talks MCP over stdin and stdout, so any MCP client can use it.
"""
import argparse
import datetime
import decimal
import json
import threading
import time

import duckdb
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from investigator import guard

MAX_ROWS = 200          # the most rows that one call returns
DEFAULT_ROWS = 50
MAX_CELL = 200          # longer text cells are cut
MAX_CHARS = 6000        # a result larger than this is cut to its first rows
MAX_SECONDS = 20        # a query that runs longer is stopped


def plain(value):
    """Turn a database value into something JSON can hold, as short as is safe."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return float(f"{value:.6g}")
    if isinstance(value, decimal.Decimal):
        return float(f"{float(value):.6g}")
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat(sep=" ") if isinstance(value, datetime.datetime) else value.isoformat()
    text = str(value)
    return text if len(text) <= MAX_CELL else text[:MAX_CELL] + "..."


def connect(db_path):
    """Open a database read-only, with file and network access switched off and the settings locked."""
    con = duckdb.connect(
        db_path,
        read_only=True,
        config={"enable_external_access": "false", "memory_limit": "2GB", "threads": "2"},
    )
    try:
        con.execute("SET lock_configuration = true")
    except duckdb.InvalidInputException:
        pass    # already locked by an earlier connection of this process
    return con


class Warehouse:
    """One read-only connection, with the limits and the log."""

    def __init__(self, db_path, log_path=None, max_seconds=MAX_SECONDS):
        self.con = connect(db_path)
        self.log_path = log_path
        self.max_seconds = max_seconds
        self.lock = threading.Lock()

    def log(self, entry):
        if self.log_path:
            entry = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), **entry}
            with open(self.log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")

    def table_names(self):
        rows = self.con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_name <> 'table_notes' ORDER BY table_name"
        ).fetchall()
        return [r[0] for r in rows]

    def list_tables(self):
        with self.lock:
            names = self.table_names()
            notes = {}
            if self.con.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'table_notes'").fetchone()[0]:
                notes = dict(self.con.execute("SELECT table_name, note FROM table_notes").fetchall())
            tables = []
            for name in names:
                count = self.con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                columns = [r[0] for r in self.con.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'main' AND table_name = $t ORDER BY ordinal_position", {"t": name}).fetchall()]
                tables.append({"table": name, "rows": count, "columns": columns, "note": notes.get(name, "")})
            return {"tables": tables}

    def describe_table(self, table):
        with self.lock:
            if table not in self.table_names():
                raise ToolError(f"There is no table named {table}. Call list_tables to see the tables.")
            columns = self.con.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = 'main' AND table_name = $t ORDER BY ordinal_position", {"t": table}
            ).fetchall()
            cursor = self.con.execute(f'SELECT * FROM "{table}" LIMIT 3')
            sample = [[plain(v) for v in row] for row in cursor.fetchall()]
            return {"table": table, "columns": [{"name": c, "type": t} for c, t in columns], "first_rows": sample}

    def run_query(self, sql, max_rows=DEFAULT_ROWS):
        refusal = guard.reason_to_refuse(sql)
        if refusal:
            self.log({"sql": sql, "ok": False, "error": refusal})
            raise ToolError(refusal)
        max_rows = max(1, min(int(max_rows), MAX_ROWS))
        with self.lock:
            started = time.time()
            timer = threading.Timer(self.max_seconds, self.con.interrupt)
            timer.start()
            try:
                cursor = self.con.execute(sql)
                names = [d[0] for d in cursor.description]
                rows = cursor.fetchmany(max_rows + 1)
            except duckdb.InterruptException:
                self.log({"sql": sql, "ok": False, "error": "time limit"})
                raise ToolError(f"The query was stopped after {self.max_seconds} seconds. Make it smaller: "
                                "filter to fewer weeks or aggregate first.")
            except duckdb.Error as error:
                message = str(error).split("\n\n")[0][:600]
                self.log({"sql": sql, "ok": False, "error": message})
                raise ToolError(message)
            finally:
                timer.cancel()
            more = len(rows) > max_rows
            kept, size = [], 0
            for row in rows[:max_rows]:
                row = [plain(v) for v in row]
                size += len(json.dumps(row)) + 2
                if kept and size > MAX_CHARS:      # keep the answer small enough to read in one go
                    more = True
                    break
                kept.append(row)
            took = int((time.time() - started) * 1000)
            self.log({"sql": sql, "ok": True, "rows": len(kept), "ms": took})
            return {"columns": names, "rows": kept, "row_count": len(kept), "more_rows_exist": more}


def make_server(db_path, log_path=None, max_seconds=MAX_SECONDS):
    warehouse = Warehouse(db_path, log_path, max_seconds)
    server = MCPServer(
        "warehouse",
        instructions="Read-only access to one analytics database. Use list_tables first, then describe_table, then run_query.",
        log_level="WARNING",     # a failed query is an answer for the client, and the log file has it
    )

    @server.tool()
    def list_tables() -> dict:
        """List the tables of the database with their row counts, their columns and a note on what each one holds."""
        return warehouse.list_tables()

    @server.tool()
    def describe_table(table: str) -> dict:
        """Show the columns of one table, their types, and its first three rows."""
        return warehouse.describe_table(table)

    @server.tool()
    def run_query(sql: str, max_rows: int = DEFAULT_ROWS) -> dict:
        """Run one read-only SQL query (DuckDB dialect) and return its rows.

        Only a single SELECT statement is accepted. At most max_rows rows come back
        (default 50, limit 200), and a result is cut at about 6,000 characters, so
        aggregate in SQL and do not fetch raw rows in bulk. more_rows_exist says
        whether rows were left out. A query is stopped after 20 seconds.
        """
        return warehouse.run_query(sql, max_rows)

    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, help="path of the DuckDB database")
    parser.add_argument("--log", default=None, help="file that receives one line per query")
    args = parser.parse_args()
    make_server(args.db, args.log).run("stdio")


if __name__ == "__main__":
    main()
