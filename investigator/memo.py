"""The memo that ends an investigation: its fields, the list of causes, and the checks on it."""
from investigator import guard

# The causes an investigator may name. The same text goes into every prompt.
CAUSES = {
    "duplicate_events": "Events were recorded twice. The same visitor, item and event type repeat within a few seconds on some days.",
    "tracking_outage": "For a stretch of hours or days almost no events of any type were recorded.",
    "missing_event_type": "One event type (add to cart or purchase) was not recorded for some days, while the other types look normal.",
    "bot_traffic": "A handful of visitors produced a very large number of views, far more than a person does.",
    "new_visitor_surge": "Many extra first-time visitors with shallow visits (mostly one view, almost no orders), as from a campaign, a referral or other outside traffic.",
    "catalog_outage": "A block of items has no events in the week, while the other items look normal.",
    "promotion": "Extra demand for a small set of items: more visitors on these items and many more orders for them.",
    "duplicate_orders": "Orders were recorded twice: the same visitor buys the same item again seconds later under a new order number.",
    "baseline_artifact": "Nothing unusual happened in the alert week. The weeks in the baseline were unusual, so the comparison is off.",
    "broad_change": "Traffic rose or fell across the board. No time span, item group, event type or visitor group stands out, behaviour per session is unchanged, and the data look healthy.",
}

# Causes that mean "no fault in the alert week". Naming any other cause on such a case is false blame.
NO_FAULT = ("baseline_artifact", "broad_change")

MIN_EVIDENCE, MAX_EVIDENCE = 2, 6


def tool_schema(with_evidence=True):
    """The submit_memo tool as the model sees it."""
    properties = {
        "cause": {"type": "string", "enum": list(CAUSES), "description": "The one cause that fits best."},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "summary": {"type": "string", "description": "Two to four plain sentences: what happened and how you know."},
        "cannot_tell": {"type": "string", "description": "What the data cannot say. One or two sentences."},
        "next_step": {"type": "string", "description": "What the team should do next. One or two sentences."},
    }
    required = ["cause", "confidence", "summary", "cannot_tell", "next_step"]
    if with_evidence:
        properties["evidence"] = {
            "type": "array",
            "description": f"{MIN_EVIDENCE} to {MAX_EVIDENCE} numbers that carry the conclusion. "
                           "Each needs one query that returns a single number, and that number.",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string", "description": "One sentence that states the number in words."},
                    "sql": {"type": "string", "description": "A query that returns one row with one numeric column."},
                    "value": {"type": "number", "description": "The number that the query returned."},
                },
                "required": ["claim", "sql", "value"],
            },
        }
        required.append("evidence")
    return {
        "name": "submit_memo",
        "description": "Hand in the memo. Call this once, when the investigation is finished.",
        "input_schema": {"type": "object", "properties": properties, "required": required},
    }


def problems(memo, with_evidence=True):
    """Return a list of what is wrong with a memo. An empty list means it can be accepted."""
    found = []
    if not isinstance(memo, dict):
        return ["The memo must be an object."]
    if memo.get("cause") not in CAUSES:
        found.append("cause must be one of: " + ", ".join(CAUSES) + ".")
    if memo.get("confidence") not in ("high", "medium", "low"):
        found.append("confidence must be high, medium or low.")
    for field in ("summary", "cannot_tell", "next_step"):
        if not isinstance(memo.get(field), str) or not memo[field].strip():
            found.append(f"{field} is missing.")
    if with_evidence:
        evidence = memo.get("evidence")
        if not isinstance(evidence, list) or not MIN_EVIDENCE <= len(evidence) <= MAX_EVIDENCE:
            found.append(f"evidence must have {MIN_EVIDENCE} to {MAX_EVIDENCE} items.")
        else:
            for number, item in enumerate(evidence, start=1):
                if not isinstance(item, dict) or not isinstance(item.get("claim"), str) or not item["claim"].strip():
                    found.append(f"evidence {number}: claim is missing.")
                    continue
                if isinstance(item.get("value"), bool) or not isinstance(item.get("value"), (int, float)):
                    found.append(f"evidence {number}: value must be a number.")
                refusal = guard.reason_to_refuse(item.get("sql"))
                if refusal:
                    found.append(f"evidence {number}: {refusal}")
    return found


def alert_sentence(alert, week):
    direction = "above" if alert["change"] > 0 else "below"
    return (f"{alert['metric']} for the week starting {week} is {alert['value']:.6g}, "
            f"{abs(alert['change']) * 100:.1f}% {direction} the average of the four weeks before "
            f"({alert['baseline']:.6g}). The alert threshold for this metric is {alert['threshold'] * 100:.0f}%.")


def to_markdown(memo, alert, week, review=None):
    """The memo as a person reads it on the approval page and in the outbox."""
    lines = [f"# Alert memo: {alert['metric']}, week of {week}", "", alert_sentence(alert, week), "",
             f"**Cause:** {memo['cause']} ({memo['confidence']} confidence)", "", memo["summary"], ""]
    if memo.get("evidence"):
        lines += ["## Evidence", ""]
        checks = {c["number"]: c for c in (review or {}).get("checks", [])}
        for number, item in enumerate(memo["evidence"], start=1):
            mark = ""
            if number in checks:
                mark = " (checked)" if checks[number]["ok"] else f" (NOT CONFIRMED: {checks[number]['note']})"
            lines += [f"{number}. {item['claim']} Value: {item['value']}{mark}", "", "```sql", item["sql"].strip(), "```", ""]
    lines += ["## What the data cannot say", "", memo["cannot_tell"], "", "## Next step", "", memo["next_step"], ""]
    return "\n".join(lines)
