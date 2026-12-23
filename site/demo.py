"""What the board page lets a visitor change, and how the answer is worked out."""

from __future__ import annotations

import json
from pathlib import Path

from northwind.run_case import GATES, question

REPO = "governed-ai-platform"
FILES = ["northwind/run_case.py", "northwind/results/board.json"]
QUESTION = "Which AI should the board stop?"
ABOUT = (
    "One fictional group, eight AI uses and six tools that check them. Leave a check out and see "
    "what the board would have approved."
)
CONTROLS_TITLE = "Leave a check out"
ROOT = Path(__file__).resolve().parents[1]
ROWS = json.loads((ROOT / "northwind/results/board.json").read_text(encoding="utf-8"))["use_cases"]
CHAPTER = {
    "law": ("Is it allowed?", "ai-act-readiness"),
    "control": ("Is it under control?", "bank-agent-control-tower"),
    "value": ("Is it worth it?", "ai-value-realisation"),
    "use": ("Do people use it?", "ai-adoption-tracker"),
}
STATE = dict.fromkeys(GATES, True)
CONTROLS = [
    {
        "name": "law",
        "type": "toggle",
        "label": "Is it allowed?",
        "hint": "Screened against the EU AI Act.",
    },
    {
        "name": "control",
        "type": "toggle",
        "label": "Is it under control?",
        "hint": "Owner, validation, permissions, a way to stop it.",
    },
    {
        "name": "value",
        "type": "toggle",
        "label": "Is it worth it?",
        "hint": "Measured against people who did not get the AI.",
    },
    {
        "name": "use",
        "type": "toggle",
        "label": "Do people use it?",
        "hint": "Share of the people it is for, and how they rate it.",
    },
]
TONE = {"law": "bad", "control": "bad", "value": "warn", "use": "warn"}
HELD = {
    "law": "Stopped by the law",
    "control": "Held by a control",
    "value": "Held on value",
    "use": "Held on use",
}
SITE = "https://flam7791.github.io"


def money(x) -> str:
    return "-" if x is None else f"€{x:,.0f}"


def verdict(state: dict) -> tuple[list[dict], list[tuple[str | None, str]]]:
    gates = tuple(g for g in GATES if state[g])
    return ROWS, [question(r, gates) for r in ROWS]


def view(state: dict) -> dict:
    rows, results = verdict(state)
    _, usual = verdict(STATE)
    missed = [
        r["name"]
        for r, (held, _), (before, _) in zip(rows, results, usual, strict=True)
        if held is None and before is not None
    ]
    table = []
    for r, (held, asked), (before, _) in zip(rows, results, usual, strict=True):
        slipped = held is None and before is not None
        label = HELD[held] if held else "Goes ahead"
        tone = TONE[held] if held else ("bad" if slipped else "good")
        link = {"text": r["name"], "sub": r["unit"]}
        if held:
            link["href"] = f"{SITE}/{CHAPTER[held][1]}/"
        table.append(
            {
                "picked": slipped,
                "cells": [
                    link,
                    f"{r['adoption_pct']}%",
                    money(r["measured_eur_year"]),
                    {"text": label, "tone": tone, "sub": asked},
                ],
            }
        )
    if missed:
        names = ", ".join(missed[:-1]) + (" and " if len(missed) > 1 else "") + missed[-1]
        off = sum(not on for on in state.values())
        checks = "that check" if off == 1 else "those checks"
        answer = f"Without {checks} the board would let {names} go ahead."
        if "Contact-centre voice coaching" in missed:
            answer += (
                " Voice coaching is the group's most used AI and it nearly delivers what it "
                "promised. It also reads the emotions of staff at work, which EU law bans."
            )
    else:
        answer = (
            "The most popular one. Voice coaching is used by 92% of the advisers it is for and "
            "delivers 98% of the value it promised. It also reads the emotions of staff at work, "
            "which EU law bans. No single report shows both."
        )
    columns = [
        {"text": "Use"},
        {"text": "Used by", "num": True},
        {"text": "Measured a year", "num": True},
        {"text": "What the board is asked"},
    ]
    return {
        "answer": answer,
        "blocks": [
            {
                "type": "table",
                "title": "Eight AI uses, checked in this order: law, control, value, use",
                "columns": columns,
                "rows": table,
            }
        ],
    }
