"""The reviewer: runs every evidence query of a memo again and compares the numbers.

This step is plain code on purpose. A rerun does not need a model, and a
check that cannot be talked out of its result is worth more than a second
opinion.
"""
from investigator import guard, server

RELATIVE = 0.01      # a number may differ from the rerun by one percent
ABSOLUTE = 0.005     # or by this much, for numbers close to zero


def same(claimed, found):
    return abs(claimed - found) <= max(ABSOLUTE, RELATIVE * abs(found))


def review(memo, db_path):
    """Return {'numbers_ok': bool, 'checks': [...]} for a memo with evidence."""
    warehouse = server.Warehouse(db_path)
    checks = []
    try:
        for number, item in enumerate(memo.get("evidence") or [], start=1):
            check = {"number": number, "ok": False, "found": None, "note": ""}
            refusal = guard.reason_to_refuse(item.get("sql"))
            if refusal:
                check["note"] = refusal
            else:
                try:
                    answer = warehouse.run_query(item["sql"], max_rows=2)
                except Exception as error:     # the query fails on a rerun
                    check["note"] = f"the query failed: {str(error)[:200]}"
                else:
                    rows = answer["rows"]
                    if len(rows) != 1 or len(rows[0]) != 1 or answer["more_rows_exist"]:
                        check["note"] = "the query does not return a single number"
                    elif isinstance(rows[0][0], bool) or not isinstance(rows[0][0], (int, float)):
                        check["note"] = f"the query returned {rows[0][0]!r}, not a number"
                    else:
                        check["found"] = rows[0][0]
                        check["ok"] = same(float(item["value"]), float(rows[0][0]))
                        if not check["ok"]:
                            check["note"] = f"the memo says {item['value']}, the rerun gives {rows[0][0]}"
            checks.append(check)
    finally:
        warehouse.con.close()
    return {"numbers_ok": bool(checks) and all(c["ok"] for c in checks), "checks": checks}
