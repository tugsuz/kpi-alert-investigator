"""Holds the numbers of the README to the result files."""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def text(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


def flat(s):
    return " ".join(s.split())


README = text("README.md")
SUMMARY = json.loads(text("results", "test", "summary.json"))
ROUNDS = json.loads(text("results", "tune", "rounds.json"))
ROW = {(r["system"], r["model"]): r for r in SUMMARY["configs"]}
PAIR = {(tuple(p["first"]), tuple(p["second"])): p for p in SUMMARY["pairs"]}


def test_the_result_table_is_the_one_the_scorer_wrote():
    assert text("results", "test", "summary.md").split("\n\n")[0] in README


def test_the_bar_and_what_the_readme_says_about_it():
    said = flat(README)
    sonnet, haiku = ROW["tools_runbook", "sonnet"], ROW["tools_runbook", "haiku"]
    against = lambda model, other: PAIR[("tools_runbook", model), (other, model)]
    assert (sonnet["right"], sonnet["n"], ROW["no_tools", "sonnet"]["right"]) == (31, 31, 25)
    assert f"all 31 cases, against 25 without queries (p = {against('sonnet', 'no_tools')['p']:.3f})" in said
    assert sonnet["false_blame"] == 0 and sonnet["no_fault_cases"] == 6 and "in none of the six cases that have none" in said
    assert f"Every number is confirmed in {sonnet['memos_all_numbers_confirmed']} of its 31 memos." in said
    assert (haiku["right"], ROW["no_tools", "haiku"]["right"]) == (31, 21)
    assert f"all 31 cases, against 21 without queries (p = {against('haiku', 'no_tools')['p']:.3f})" in said
    assert haiku["memos_all_numbers_confirmed"] == 27 and "confirmed in 27, and the bar asks for 28" in said
    # the four lines of the bar in docs/brief.md, for the model that passes
    assert sonnet["right"] >= 24 and against("sonnet", "no_tools")["p"] < 0.05 and sonnet["memos_all_numbers_confirmed"] >= 28
    assert ROW["tools", "haiku"]["right"] == 24 and f"adds the other seven (p = {against('haiku', 'tools')['p']:.3f})" in said
    assert ROW["tools", "sonnet"]["right"] == 31
    assert SUMMARY["by_cause"]["catalog_outage"]["tools/haiku"] == [0, 3] and SUMMARY["by_cause"]["catalog_outage"]["tools_runbook/haiku"] == [3, 3]
    assert SUMMARY["lookup_floor"] == {"right": 17, "n": 31} and "gets 17 of the 31 cases" in said


def test_costs_and_counts():
    said = flat(README)
    assert sum(r["n"] for r in ROW.values()) == 186 and "186 investigations" in said
    assert f"{sum(r['total_usd'] for r in ROW.values()):.2f} dollars" in said
    cents = lambda model: f"{100 * ROW['tools_runbook', model]['mean_usd']:.1f} cents"
    assert f"An investigation costs {cents('haiku')} with Haiku and {cents('sonnet')} with Sonnet" in said
    assert all(15 <= ROW["tools_runbook", m]["mean_seconds"] <= 25 for m in ("haiku", "sonnet"))
    open_memos = [r["memos_with_evidence"] - r["memos_all_numbers_confirmed"] for k, r in ROW.items() if k[0] == "tools_runbook"]
    assert sorted(open_memos) == [2, 4] and "**Six memos have a number that the rerun does not confirm.**" in README


def test_the_tuning_rounds():
    right = [r["right"] for r in ROUNDS["runs"]]
    assert right == [28, 27, 30, 30, 29, 29] and all(r["cases"] == 31 for r in ROUNDS["runs"])
    changed = [len(c["cases"]) for c in ROUNDS["changed"] if c["same_commit"]]
    for name, (a, b), n in zip(("First version", "Rewritten after reading the wrong runs",
                                "A few more sentences, the version of the held-out run"), zip(right[::2], right[1::2]), changed):
        assert f"| {name} | {a} and {b} of 31 | {n} |" in README
    assert f"differ in {min(changed)} to {max(changed)} of 31 cases" in flat(README)
    assert f"right in {right[4] + right[5] + ROW['tools_runbook', 'haiku']['right']} of 93" in flat(README)
    assert ROUNDS["runs"][-1]["commit"].startswith("8410591") and "at commit `8410591`" in README
    missed = [w["case"] for w in ROUNDS["ever_wrong"] if w["said"]["final"] != "right" and w["said"]["final_again"] != "right"]
    assert missed == ["c041"] and [w["cause"] for w in ROUNDS["ever_wrong"] if w["case"] == "c041"] == ["promotion"]


def test_every_file_the_readme_links_exists():
    for link in re.findall(r"\]\((?!http|#)([^)]+)\)", README):
        assert os.path.exists(os.path.join(ROOT, link)), link
