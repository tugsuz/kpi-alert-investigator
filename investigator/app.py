"""The approval page: a small web page on which a person reads each memo and approves or rejects it.

    python -m investigator.app --queue PATH

The page listens on this computer only (127.0.0.1) and has no login.
"""
import argparse
import html
import urllib.parse

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from investigator import memo as memo_rules
from investigator.queue import Queue, Refused

STYLE = """
body { font: 16px/1.5 system-ui, sans-serif; max-width: 860px; margin: 2rem auto; padding: 0 1rem; color: #1a1a1a; }
table { border-collapse: collapse; width: 100%; } th, td { text-align: left; padding: .4rem .6rem; border-bottom: 1px solid #ddd; }
pre { background: #f5f5f5; padding: .6rem; font-size: 13px; white-space: pre-wrap; overflow-wrap: anywhere; }
.ok { color: #0a6b2d; } .bad { color: #a40000; font-weight: 600; } .muted { color: #666; }
.box { border: 1px solid #ccc; padding: 1rem; margin: 1rem 0; }
input[type=text] { width: 100%; padding: .4rem; margin: .2rem 0 .6rem; box-sizing: border-box; }
button { padding: .5rem 1.2rem; margin-right: .5rem; font-size: 16px; }
"""


def page(title, body):
    return HTMLResponse(f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
                        f"<style>{STYLE}</style></head><body>{body}</body></html>")


def e(value):
    """Everything a model or a person wrote is escaped before it goes into the page."""
    return html.escape(str(value if value is not None else ""))


def create_app(queue_folder):
    queue = Queue(queue_folder)
    app = FastAPI(title="Alert memos", docs_url=None, redoc_url=None)

    @app.get("/", response_class=HTMLResponse)
    def index():
        rows = ""
        for item in queue.items():
            numbers = "<span class='ok'>confirmed</span>" if item["numbers_ok"] else "<span class='bad'>not confirmed</span>"
            who = f" by {e(item['decided_by'])}" if item["decided_by"] else ""
            rows += (f"<tr><td><a href='/memo/{item['id']}'>{e(item['week'])} {e(item['metric'])}</a></td>"
                     f"<td>{e(item['cause'])} ({e(item['confidence'])})</td><td>{numbers}</td>"
                     f"<td>{e(item['status'])}{who}</td></tr>")
        table = (f"<table><tr><th>Alert</th><th>Cause in the memo</th><th>Numbers</th><th>Status</th></tr>{rows}</table>"
                 if rows else "<p class='muted'>No memos yet.</p>")
        return page("Alert memos", "<h1>Alert memos</h1><p>Nothing is sent until a person approves it.</p>" + table)

    @app.get("/memo/{memo_id}", response_class=HTMLResponse)
    def show(memo_id: int, problem: str = ""):
        item = queue.get(memo_id)
        if item is None:
            return HTMLResponse("No such memo.", status_code=404)
        record, checked = item["record"], item["review"] or {"checks": []}
        memo, checks = record["memo"], {c["number"]: c for c in checked["checks"]}
        evidence = ""
        for number, piece in enumerate(memo.get("evidence") or [], start=1):
            check = checks.get(number)
            if check is None:
                mark = "<span class='muted'>not checked</span>"
            elif check["ok"]:
                mark = f"<span class='ok'>confirmed, the rerun gives {e(check['found'])}</span>"
            else:
                mark = f"<span class='bad'>not confirmed: {e(check['note'])}</span>"
            evidence += f"<li>{e(piece['claim'])} <b>{e(piece['value'])}</b> {mark}<pre>{e(piece['sql'])}</pre></li>"
        if item["status"] == "pending":
            cannot = "" if item["numbers_ok"] else "<p class='bad'>A number could not be confirmed, so this memo cannot be approved.</p>"
            approve = "<button name='decision' value='approve'>Approve and send</button>" if item["numbers_ok"] else ""
            decision = (f"<div class='box'><form method='post' action='/memo/{memo_id}/decide'>{cannot}"
                        "<label>Your name<input type='text' name='who' required></label>"
                        "<label>Note (optional)<input type='text' name='note'></label>"
                        f"{approve}<button name='decision' value='reject'>Reject</button></form></div>")
        else:
            note = f" Note: {e(item['note'])}" if item["note"] else ""
            decision = f"<div class='box'>{e(item['status']).capitalize()} by {e(item['decided_by'])} on {e(item['decided'])}.{note}</div>"
        warning = f"<p class='bad'>{e(problem)}</p>" if problem else ""
        body = (
            f"<p><a href='/'>All memos</a></p><h1>{e(record['alert']['metric'])}, week of {e(record['week'])}</h1>{warning}"
            f"<p>{e(memo_rules.alert_sentence(record['alert'], record['week']))}</p>"
            f"<h2>Cause: {e(memo['cause'])} <span class='muted'>({e(memo['confidence'])} confidence)</span></h2>"
            f"<p>{e(memo['summary'])}</p><h3>Evidence</h3><ol>{evidence}</ol>"
            f"<h3>What the data cannot say</h3><p>{e(memo['cannot_tell'])}</p>"
            f"<h3>Next step</h3><p>{e(memo['next_step'])}</p>"
            f"<p class='muted'>{e(record['model'])}, {e(record['queries'])} queries, {e(record['turns'])} model calls, "
            f"${float(record['usd']):.4f}. Written {e(item['created'])}.</p>{decision}")
        return page("Alert memo", body)

    @app.post("/memo/{memo_id}/decide")
    async def decide(memo_id: int, request: Request):
        form = urllib.parse.parse_qs((await request.body()).decode("utf-8", errors="replace"))
        field = lambda name: (form.get(name) or [""])[0]
        try:
            queue.decide(memo_id, field("decision"), field("who"), field("note"))
        except Refused as refusal:
            return RedirectResponse(f"/memo/{memo_id}?problem={urllib.parse.quote(str(refusal))}", status_code=303)
        return RedirectResponse("/", status_code=303)

    return app


def main():
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", required=True, help="folder of the approval queue")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    uvicorn.run(create_app(args.queue), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
