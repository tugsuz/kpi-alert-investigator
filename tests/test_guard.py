from investigator import guard

ALLOWED = [
    "SELECT 1",
    "select count(*) from events where event = 'view';",
    "WITH a AS (SELECT 1 AS x) SELECT * FROM a",
    "SELECT 'drop table events' AS text",                 # a word inside a string is only text
    "SELECT * FROM events -- delete nothing\nLIMIT 5",    # a word inside a comment is only a comment
    "SELECT week, value FROM alerts ORDER BY week OFFSET 2",
]

REFUSED = [
    "",
    "DROP TABLE events",
    "SELECT 1; DELETE FROM events",
    "INSERT INTO events SELECT * FROM events",
    "WITH a AS (SELECT 1) UPDATE events SET event = 'x'",
    "COPY events TO 'out.csv'",
    "ATTACH 'other.duckdb' AS o",
    "PRAGMA database_list",
    "SET enable_external_access = true",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM read_parquet('x.parquet')",
    "CREATE TABLE t AS SELECT 1",
    "EXPLAIN SELECT 1",
]


def test_read_only_queries_pass():
    for sql in ALLOWED:
        assert guard.reason_to_refuse(sql) is None, sql


def test_everything_else_is_refused_with_a_reason():
    for sql in REFUSED:
        reason = guard.reason_to_refuse(sql)
        assert reason and reason.endswith("."), sql


def test_long_query_is_refused():
    assert guard.reason_to_refuse("SELECT " + "1," * 5000 + "1")
