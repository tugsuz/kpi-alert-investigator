"""The rule for SQL that the warehouse server accepts: one read-only statement.

This is the first of two layers. It gives a clear reason when it refuses.
The second layer is the database connection itself, which is opened read-only
with file and network access switched off (see server.py). A query that slips
past this file still cannot change or leave the database.
"""
import re

MAX_LENGTH = 8000

FORBIDDEN_WORDS = (
    "insert", "update", "delete", "drop", "create", "alter", "attach", "detach", "copy",
    "export", "import", "install", "load", "pragma", "set", "reset", "call", "checkpoint",
    "vacuum", "truncate", "grant", "revoke", "use",
)

# Functions that read files, the network or the server's own settings.
FORBIDDEN_FUNCTIONS = (
    "read_csv", "read_csv_auto", "read_parquet", "parquet_scan", "read_json", "read_json_auto",
    "read_ndjson", "read_text", "read_blob", "glob", "sniff_csv", "duckdb_secrets", "getenv",
)


def without_comments_and_strings(sql):
    """Blank out comments, string literals and quoted names, so that words inside them do not count."""
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    sql = re.sub(r'"(?:[^"]|"")*"', '""', sql)
    return sql


def reason_to_refuse(sql):
    """Return None if the statement may run, otherwise one sentence that says why not."""
    if not isinstance(sql, str) or not sql.strip():
        return "The query is empty."
    if len(sql) > MAX_LENGTH:
        return f"The query is longer than {MAX_LENGTH} characters."
    bare = without_comments_and_strings(sql).strip()
    if bare.endswith(";"):
        bare = bare[:-1].strip()
    if ";" in bare:
        return "Only one statement per call is allowed."
    words = re.findall(r"[A-Za-z_][A-Za-z_0-9]*", bare.lower())
    if not words or words[0] not in ("select", "with"):
        return "Only SELECT statements are allowed (the query must start with SELECT or WITH)."
    for word in words:
        if word in FORBIDDEN_WORDS:
            return f"The word {word.upper()} is not allowed. This server only reads."
        if word in FORBIDDEN_FUNCTIONS:
            return f"The function {word} is not allowed. This server reads only the tables of its database."
    return None
