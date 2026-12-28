"""Builds one case database of the shop world.

A case is the event log up to the end of one week, with or without a planted
fault, turned into the tables that an analyst would query.
"""
import datetime
import os

import duckdb

from worlds.shop.faults import FAULTS

HERE = os.path.dirname(os.path.abspath(__file__))
COLUMNS = "ts_ms, visitor_id, event, item_id, transaction_id"


def week_start_ms(week):
    """Milliseconds since 1970 for Monday 00:00 UTC of an ISO date such as '2015-06-01'."""
    day = datetime.date.fromisoformat(week)
    if day.weekday() != 0:
        raise ValueError(f"{week} is not a Monday")
    return int(datetime.datetime(day.year, day.month, day.day, tzinfo=datetime.timezone.utc).timestamp() * 1000)


def prepare_base(csv_path, parquet_path):
    """Turn the public events.csv into a parquet file with plain column names. Done once."""
    con = duckdb.connect()
    con.execute(
        f"""
        COPY (
            SELECT "timestamp"::BIGINT AS ts_ms, visitorid::BIGINT AS visitor_id, event,
                   itemid::BIGINT AS item_id, transactionid::BIGINT AS transaction_id
            FROM read_csv_auto('{csv_path.replace("'", "''")}')
        ) TO '{parquet_path.replace("'", "''")}' (FORMAT parquet)
        """
    )
    con.close()


def ensure_base(data_path, cache_dir):
    """Return a parquet copy of the log. A .csv is converted once; a .parquet is used as it is."""
    if data_path.endswith(".parquet"):
        return data_path
    os.makedirs(cache_dir, exist_ok=True)
    out = os.path.join(cache_dir, "shop_base.parquet")
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(data_path):
        prepare_base(data_path, out)
    return out


def build_case(base_parquet, db_path, week, fault=None, params=None, seed="0"):
    """Write the case database and return the alerts of `week`, strongest first.

    Only events before the Monday after `week` are used, as if the week had just ended.
    """
    w0 = week_start_ms(week)
    as_of = datetime.date.fromisoformat(week) + datetime.timedelta(days=7)
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    for path in (db_path, db_path + ".wal"):
        if os.path.exists(path):
            os.remove(path)
    con = duckdb.connect(db_path)
    try:
        con.execute(
            f"CREATE TEMP TABLE raw AS SELECT {COLUMNS} FROM read_parquet('{base_parquet.replace(chr(39), chr(39) * 2)}') "
            "WHERE ts_ms < $end",
            {"end": w0 + 7 * 86_400_000},
        )
        if fault:
            FAULTS[fault](con, w0, str(seed), **(params or {}))
        con.execute(f"CREATE TEMP TABLE meta AS SELECT DATE '{as_of.isoformat()}' AS as_of")
        with open(os.path.join(HERE, "build.sql")) as f:
            con.execute(f.read())
        rows = con.execute(
            "SELECT metric, value, baseline, change, threshold FROM alerts "
            "WHERE week = $week AND fired ORDER BY ABS(change) / threshold DESC",
            {"week": week},
        ).fetchall()
        con.execute("CHECKPOINT")
    finally:
        con.close()
    names = ("metric", "value", "baseline", "change", "threshold")
    return [{name: (cell if name == "metric" else float(cell)) for name, cell in zip(names, row)} for row in rows]
