"""A made-up event log with the columns of the real one.

The tests and the offline demo use it, so that nothing needs the real data.
Its numbers say nothing about real shoppers. Every week has the same number
of new visitors, so the weekly metrics are flat and a planted fault stands out.
"""
import sys

import duckdb

START = 1430697600000  # Monday 4 May 2015, 00:00 UTC


def write(parquet_path, weeks=12, visitors_per_week=20000, items=30000, seed="synthetic"):
    def u(key):
        return f"(md5_number_lower(concat('{seed}|', {key})) % 1000000) / 1000000.0"

    con = duckdb.connect()
    con.execute(
        f"""
        COPY (
            WITH people AS (
                SELECT w, j, w * 1000000 + j AS visitor_id,
                       {u("concat('day|', w, '|', j)")}  AS u_day,
                       {u("concat('ms|', w, '|', j)")}   AS u_ms,
                       {u("concat('n|', w, '|', j)")}    AS u_views,
                       {u("concat('buy|', w, '|', j)")}  AS u_buy,
                       {u("concat('back|', w, '|', j)")} AS u_back,
                       {u("concat('item|', w, '|', j)")} AS u_item
                FROM range({weeks}) a(w) CROSS JOIN range({visitors_per_week}) b(j)
            ),
            visits AS (
                -- the first visit, and for one visitor in ten a second visit one week later
                SELECT visitor_id, u_views, u_buy, u_item,
                       {START} + w * 604800000 + CAST(floor(u_day * 7) AS BIGINT) * 86400000
                           + CAST(floor(u_ms * 82800000) AS BIGINT) AS t0
                FROM people
                UNION ALL
                SELECT visitor_id, 1 - u_views, (u_buy * 7.0) % 1.0, 1 - u_item,
                       {START} + (w + 1) * 604800000 + CAST(floor(u_ms * 7) AS BIGINT) * 86400000
                           + CAST(floor(u_day * 82800000) AS BIGINT)
                FROM people WHERE u_back < 0.10 AND w + 1 < {weeks}
            ),
            rows AS (
                SELECT visitor_id, t0 AS ts_ms, 'view' AS event, CAST(floor(u_item * {items}) AS BIGINT) AS item_id, NULL::BIGINT AS tx FROM visits
                UNION ALL
                SELECT visitor_id, t0 + 60000, 'view', CAST(floor(u_item * {items} * 0.37) AS BIGINT), NULL FROM visits WHERE u_views < 0.40
                UNION ALL
                SELECT visitor_id, t0 + 150000, 'view', CAST(floor(u_item * {items} * 0.71) AS BIGINT), NULL FROM visits WHERE u_views < 0.14
                UNION ALL
                SELECT visitor_id, t0 + 200000, 'addtocart', CAST(floor(u_item * {items}) AS BIGINT), NULL FROM visits WHERE u_buy < 0.026
                UNION ALL
                SELECT visitor_id, t0 + 500000, 'transaction', CAST(floor(u_item * {items}) AS BIGINT), 1 FROM visits WHERE u_buy < 0.009
            )
            SELECT ts_ms, visitor_id, event, item_id,
                   CASE WHEN tx IS NULL THEN NULL
                        ELSE ROW_NUMBER() OVER (PARTITION BY tx ORDER BY ts_ms, visitor_id) END AS transaction_id
            FROM rows
            ORDER BY ts_ms, visitor_id, event
        ) TO '{parquet_path}' (FORMAT parquet)
        """
    )
    con.close()


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "synthetic_events.parquet"
    write(out)
    print("wrote", out)
