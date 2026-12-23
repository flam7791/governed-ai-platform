#!/usr/bin/env python3
"""Run one fictional group through six tools, each using what the one before it produced.

    python northwind/run_case.py --repos .. --out northwind/results
    python northwind/run_case.py --repos .. --out DIR --export    # also refresh each tool's example

company.json is the only description of the group. The gateway meters the model calls; the tracker
reads the usage log and the metered cost; the value register takes its volumes from that log and
its run cost from the gateway; the AI Act screening and the control register look at the same eight
use cases; and the policy council's November control tests are read off the other five results.

Synthetic data. The combined page proposes; the board decides.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = {
    "gateway": "governed-llm-gateway",
    "tracker": "ai-adoption-tracker",
    "value": "ai-value-realisation",
    "act": "ai-act-readiness",
    "tower": "bank-agent-control-tower",
    "policy": "policy-controls-lifecycle",
}
PHONES = ["+34 612 345 678", "06 12 34 56 78", "+39 347 1234567", "0034 611 222 333"]
IBANS = ["ES91 2100 0418 4502 0005 1332", "IT60 X054 2811 1010 0000 0123 456"]


# ------------------------------------------------------------------------------- helpers


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def write_csv(path: Path, columns: list[str], rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run_tool(repo: Path, module: str, *args) -> None:
    """The tool's own command line, exactly as a user would call it."""
    env = {**os.environ, "PYTHONPATH": str(repo / "src"), "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-m", module, *map(str, args)]
    done = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit(f"{module} failed:\n{done.stdout}{done.stderr}")


def months(start: str, end: str) -> list[str]:
    y, m = int(start[:4]), int(start[5:7])
    out = []
    while f"{y}-{m:02d}" <= end[:7]:
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# ----------------------------------------------------------------------------- usage log


def usage_log(company: dict) -> list[dict]:
    """Every completed task and every rating since each use case went live."""
    end = date.fromisoformat(company["as_of"])
    events = []
    for uc in company["use_cases"]:
        u, rng = uc["usage"], random.Random(uc["id"])
        workdays = [sorted(rng.sample(range(5), u["days_a_week"])) for _ in range(u["active"])]
        day = date.fromisoformat(uc["live_since"])
        while day <= end:
            for n, days in enumerate(workdays, 1):
                if day.weekday() not in days:
                    continue
                row = {
                    "date": day.isoformat(),
                    "use_case_id": uc["id"],
                    "user_id": f"{uc['id'].lower()}-u{n:02d}",
                }
                events += [{**row, "action": "task_completed"}] * u["tasks_a_day"]
                if rng.random() < u["rating_share"]:
                    liked = "positive" if rng.random() < u["positive"] else "negative"
                    events.append({**row, "action": f"feedback_{liked}"})
            day += timedelta(days=1)
    return sorted(events, key=lambda e: (e["date"], e["use_case_id"], e["user_id"], e["action"]))


def tasks_per_month(events: list[dict]) -> Counter:
    done = (e for e in events if e["action"] == "task_completed")
    return Counter((e["use_case_id"], e["date"][:7]) for e in done)


# ------------------------------------------------------------------------------ 1 gateway


def gateway_config(company: dict) -> dict:
    from llmgw.config import EXAMPLE_CONFIG

    teams = [
        {
            "name": uc["llm"]["team"],
            "monthly_budget_usd": uc["llm"]["budget_usd"],
            "allowed_models": ["*"],
            "data_policy": uc["llm"]["policy"],
            "on_budget_exhausted": "degrade",
        }
        for uc in company["use_cases"]
        if uc["llm"]
    ]
    return {**EXAMPLE_CONFIG, "teams": teams}


def meter(company: dict, events: list[dict], work: Path) -> list[dict]:
    """Send every November task through the real gateway; only the model behind it is a stand-in."""
    from llmgw.config import GatewayConfig
    from llmgw.gateway import ChatRequest, Gateway
    from llmgw.ledger import Ledger
    from llmgw.providers import Completion

    size: dict = {}

    class StandIn:
        def complete(self, model, messages, max_tokens, temperature):
            return Completion("Done.", size["in"], size["out"], latency_ms=0)

    config_path = work / "gateway.json"
    write_json(config_path, gateway_config(company))
    config = GatewayConfig.load(config_path)
    now = {"ts": 0.0}
    ledger = Ledger(work / "ledger.db")
    gateway = Gateway(config, dict.fromkeys(config.models, StandIn()), ledger, lambda: now["ts"])
    llm = {uc["id"]: uc["llm"] for uc in company["use_cases"] if uc["llm"]}
    month = company["as_of"][:7]
    todo = [e for e in events if e["action"] == "task_completed" and e["date"][:7] == month]
    for n, e in enumerate(e for e in todo if e["use_case_id"] in llm):
        spec = llm[e["use_case_id"]]
        size.update({"in": spec["input_tokens"], "out": spec["output_tokens"]})
        noon = datetime.fromisoformat(e["date"]).replace(hour=12, tzinfo=timezone.utc)
        now["ts"] = noon.timestamp()
        prompt = spec["prompt"].format(
            n=f"T-{n:05d}", phone=PHONES[n % len(PHONES)], iban=IBANS[n % len(IBANS)]
        )
        request = ChatRequest([{"role": "user", "content": prompt}], model=spec["model"])
        gateway.chat(config.teams[spec["team"]], request)
    return ledger.monthly_report(month)


def metered(company: dict, chargeback: list[dict]) -> dict[str, dict]:
    """The gateway's bill per use case: requests, euros, personal data values masked."""
    out = {}
    for uc in company["use_cases"]:
        rows = [r for r in chargeback if uc["llm"] and r["team"] == uc["llm"]["team"]]
        out[uc["id"]] = {
            "requests": sum(r["requests"] for r in rows),
            "cost_eur": round(sum(r["cost_usd"] for r in rows) * company["eur_per_usd"], 2),
            "masked": sum(r["pii_values_masked"] for r in rows),
            "models": {r["model"]: r["requests"] for r in rows},
        }
    return out


# ------------------------------------------------------------------------- 2 to 6: inputs


def run_cost(uc: dict, bill: dict) -> int:
    return round(uc["costs"]["fixed_per_month"] + bill[uc["id"]]["cost_eur"])


def tracker_inputs(company: dict, events: list[dict], bill: dict, folder: Path) -> None:
    stage = {"pilot": "pilot", "scaled": "scale"}
    register = [
        {
            "id": uc["id"],
            "name": uc["name"],
            "business_unit": uc["unit"],
            "owner_role": uc["owner"] or "none recorded",
            "stage": stage[uc["stage"]],
            "launch_date": uc["live_since"],
            "target_users": uc["usage"]["target_users"],
            "minutes_saved_per_task": uc["usage"]["minutes_saved_assumed"],
            "monthly_cost_eur": run_cost(uc, bill),
        }
        for uc in company["use_cases"]
    ]
    write_csv(folder / "register.csv", list(register[0]), register)
    # The tracker looks back twelve weeks.
    first = (date.fromisoformat(company["as_of"]) - timedelta(days=84)).isoformat()
    recent = [e for e in events if e["date"] > first]
    write_csv(folder / "events.csv", ["date", "use_case_id", "user_id", "action"], recent)
    write_json(folder / "config.json", {"hourly_cost_eur": company["hourly_cost_eur"]})


def value_inputs(company: dict, volumes: Counter, bill: dict, folder: Path) -> None:
    use_cases, measured, validated = [], [], []
    for uc in company["use_cases"]:
        b, system = uc["benefit"], uc["system"]
        financial = b["type"] != "non_financial"
        benefit = {k: b[k] for k in ("id", "kpi_id", "kpi", "type", "direction", "target")}
        benefit["baseline"] = {"value": b["baseline"], "source": "time study before go-live"}
        benefit["control_baseline"] = b["control_baseline"]
        if financial:
            benefit |= {"unit_value": b["unit_value"], "unit_value_agreed_with_finance": True}
            benefit["annual_claim"] = b["annual_claim"]
        for key in ("minutes_per_unit", "full_run_rate_from"):
            if key in b:
                benefit[key] = b[key]
        use_cases.append(
            {
                "id": uc["id"],
                "name": uc["name"],
                "sponsor": uc["sponsor"],
                "benefit_owner": uc["owner"] or None,
                "stage": uc["stage"],
                "stage_since": uc["stage_since"],
                "go_live": uc["live_since"],
                "triage": {
                    "personal_data": system["personal_data"],
                    "customer_facing": system["customer_facing"],
                    "autonomy": system["autonomy"],
                    "regulated_use": bool(uc["screening"]["annex_iii_area"]),
                },
                "risk_signoff": uc.get("risk_signoff"),
                "costs": {
                    "build_budget": uc["costs"]["build_budget"],
                    "build_actual": uc["costs"]["build_actual"],
                    "run_per_month": run_cost(uc, bill),
                },
                "benefits": [benefit],
            }
        )
        for i, month in enumerate(months(uc["live_since"], company["as_of"])):
            volume = volumes[uc["id"], month]
            for group in ("treated", "control"):
                row = {"month": month, "kpi_id": b["kpi_id"], "group": group, "value": b[group][i]}
                measured.append({**row, "volume": volume})
        if b.get("validated"):
            v = b["validated"]
            row = {"benefit": b["id"], "month_from": v["from"], "month_to": v["to"]}
            row |= {"validated_by": "Group Controlling", "evidence": "Month-end review"}
            validated.append({**row, "cash_released_per_month": v["cash_per_month"] or ""})
    portfolio = {"organisation": company["name"], "currency": "EUR", "pools": []}
    write_json(folder / "portfolio.json", {**portfolio, "use_cases": use_cases})
    write_csv(
        folder / "measurements.csv", ["month", "kpi_id", "group", "value", "volume"], measured
    )
    columns = ["benefit", "month_from", "month_to", "validated_by", "cash_released_per_month"]
    write_csv(folder / "validations.csv", [*columns, "evidence"], validated)


def act_inputs(company: dict, folder: Path) -> None:
    use_cases = [
        {
            "id": uc["id"],
            "name": uc["name"],
            "business_unit": uc["unit"],
            "owner_role": uc["owner"] or "none recorded",
            "purpose": uc["purpose"],
            "in_service_since": uc["live_since"],
            **uc["screening"],
        }
        for uc in company["use_cases"]
    ]
    write_json(folder / "portfolio.json", {"organisation": company["name"], "use_cases": use_cases})
    evidence = [
        {
            "use_case_id": e["use_case"],
            "obligation_id": o,
            "status": "done",
            "evidence_ref": e["ref"],
        }
        for e in company["act_evidence"]
        for o in e["obligations"]
    ]
    columns = ["use_case_id", "obligation_id", "status", "evidence_ref"]
    write_csv(folder / "evidence.csv", columns, evidence)
    literacy = [
        {
            "role_group": g["role_group"],
            "staff_in_scope": g["staff"],
            "completed": g["trained"],
            "measures": g["measures"],
            "operates_high_risk": "yes" if g["high_risk"] else "no",
        }
        for g in company["literacy"]
    ]
    write_csv(folder / "literacy.csv", list(literacy[0]), literacy)


def system_id(use_case: str) -> str:
    return use_case.replace("UC", "AI-")


def tower_inputs(company: dict, volumes: Counter, folder: Path) -> None:
    month = company["as_of"][:7]
    systems = [
        {
            "id": system_id(uc["id"]),
            "name": uc["name"],
            "owner": uc["owner"],
            "business_line": uc["unit"],
            "decisions_per_month": volumes[uc["id"], month],
            "notes": uc["purpose"],
            **uc["system"],
        }
        for uc in company["use_cases"]
    ]
    write_json(
        folder / "inventory.json",
        {"bank": company["name"], "as_of": company["as_of"], "systems": systems},
    )
    write_json(folder / "providers.json", {"providers": company["providers"]})
    evidence = [
        {"system": system_id(uc["id"]), "control": c, "status": "done", "date": day}
        for uc in company["use_cases"]
        for c, day in uc["evidence"].items()
    ]
    write_csv(folder / "evidence.csv", ["system", "control", "status", "date"], evidence)


def policy_inputs(company: dict, seen: dict, folder: Path) -> None:
    """The November control tests are not typed in: each one is read off another tool's result."""
    source = json.loads((HERE / "policies.json").read_text(encoding="utf-8"))
    framework = {
        "organisation": company["name"],
        "business_units": sorted({uc["unit"] for uc in company["use_cases"]}),
        "policies": source["policies"],
        "controls": source["controls"],
    }
    write_json(folder / "framework.json", framework)
    tests = [
        {
            "date": "2026-10-30",
            "control": c,
            "result": result,
            "tested_by": "second line",
            "evidence": "October test",
        }
        for c, result in source["october_results"].items()
    ]
    for control, (passed, evidence) in november_tests(seen).items():
        tests.append(
            {
                "date": company["as_of"],
                "control": control,
                "result": "pass" if passed else "fail",
                "tested_by": "second line",
                "evidence": evidence,
            }
        )
    write_csv(folder / "tests.csv", list(tests[0]), tests)
    write_csv(folder / "exceptions.csv", list(source["exceptions"][0]), source["exceptions"])
    write_csv(folder / "issues.csv", list(source["issues"][0]), source["issues"])
    write_csv(
        folder / "attestations.csv",
        ["policy", "business_unit", "period", "in_scope", "attested"],
        [
            {
                "policy": "POL-01",
                "business_unit": g["role_group"],
                "period": company["as_of"][:4],
                "in_scope": g["staff"],
                "attested": g["trained"],
            }
            for g in company["literacy"]
        ],
    )


def november_tests(seen: dict) -> dict[str, tuple[bool, str]]:
    systems = seen["tower"]["systems"]
    value = seen["value"]["use_cases"]

    def with_control(control: str) -> list[str]:
        high = (s for s in systems for f in s["findings"] if f["severity"] == "high")
        found = {s["id"] for s in high for f in s["findings"] if f["control"] == control}
        return sorted(found)

    def with_gate(code: str) -> list[str]:
        return [u["id"] for u in value if any(f["code"] == code for f in u["findings"])]

    banned = [u["id"] for u in seen["act"]["use_cases"] if u["category"] == "prohibited"]
    untrained = [g["role_group"] for g in seen["act"]["literacy"] if g["coverage"] < 0.8]
    ledger = sum(b["requests"] for b in seen["bill"].values())
    log = seen["llm_tasks"]

    def named(source: str, ids: list[str]) -> tuple[bool, str]:
        return not ids, f"{source}: {', '.join(ids) or 'none'}"

    return {
        "C01": named("control register, systems without an owner", with_control("C01")),
        "C02": named("AI Act screening, prohibited practices", banned),
        "C03": named("AI Act pack, role groups below 80%", untrained),
        "C04": named("control register, tier 1 without current validation", with_control("C02")),
        "C05": named("control register, acting without approval", with_control("AUTONOMY")),
        "C06": (ledger == log, f"gateway ledger {ledger} requests, usage log {log} tasks"),
        "C07": named("value register, scaled without Finance sign-off", with_gate("G4")),
        "C08": named("value register, pilots past six months", with_gate("G6")),
    }


# --------------------------------------------------------------------------- the one page


def board_row(uc: dict, seen: dict) -> dict:
    uid = uc["id"]
    tracker = next(u for u in seen["tracker"]["use_cases"] if u["id"] == uid)
    value = next(u for u in seen["value"]["use_cases"] if u["id"] == uid)
    act = next(u for u in seen["act"]["use_cases"] if u["id"] == uid)
    tower = next(s for s in seen["tower"]["systems"] if s["id"] == system_id(uid))
    benefit = value["benefits"][0]
    serious = (f for f in tower["findings"] if f["severity"] == "high")
    high = [f["text"] for f in serious if f["control"] != "AIACT"]  # the law has its own gate
    row = {
        "id": uid,
        "name": uc["name"],
        "unit": uc["unit"],
        "stage": uc["stage"],
        "adoption_pct": round(100 * tracker["metrics"]["adoption"]),
        "satisfaction_pct": round(100 * (tracker["metrics"]["satisfaction"] or 0)),
        "tracker_says": tracker["recommendation"],
        "measured_eur_year": value["value"]["measured_run_rate_annual"],
        "claim_eur_year": value["value"]["claimed_annual"] or None,
        "value_status": benefit.get("status"),
        "ai_act": act["category"],
        "open_ai_act_duties": sum(o["evidence"] != "done" for o in act["obligations"]),
        "control_status": tower["rag"],
        "high_control_findings": high,
        "model_cost_eur_month": seen["bill"][uid]["cost_eur"],
        "run_cost_eur_month": run_cost(uc, seen["bill"]),
    }
    row["held_at"], row["question"] = question(row)
    return row


GATES = ("law", "control", "value", "use")


def question(r: dict, gates: tuple[str, ...] = GATES) -> tuple[str | None, str]:
    """The first gate a use case does not pass decides what the board is asked. Law comes first.

    The board page can leave gates out, to show what the board would miss without them.
    """
    if "law" in gates and r["ai_act"] == "prohibited":
        return "law", "Stop it, or stop it while counsel confirms whether the prohibition applies?"
    if "control" in gates and r["high_control_findings"]:
        gaps = [text.rsplit(": ", 1)[-1] for text in r["high_control_findings"]]
        if len(gaps) == 1:
            return "control", f"Close the serious control gap ({gaps[0]}), or pause it?"
        return "control", f"Fund the fix for {len(gaps)} serious control gaps, or pause it?"
    if "value" in gates and r["value_status"] in ("at risk", "off track"):
        return "value", "Change it, or stop it: the measured value is below the claim?"
    if "use" in gates and r["tracker_says"] in ("Stop", "Iterate", "At risk"):
        return "use", "Change it, or stop it: too few of the intended people use it?"
    if "law" in gates and r["ai_act"] == "high-risk":
        return None, f"Keep it, and fund the {r['open_ai_act_duties']} AI Act duties still open?"
    if r["stage"] == "scaled":
        return None, "Nothing to decide: keep it running."
    return None, "Scale it?"


def check_story(company: dict, seen: dict, rows: list[dict]) -> list[str]:
    """What has to agree between tools. Each line is a place where two of them could contradict."""
    problems = []
    ledger = sum(b["requests"] for b in seen["bill"].values())
    if ledger != seen["llm_tasks"]:
        problems.append(
            f"gateway metered {ledger} requests, the usage log holds {seen['llm_tasks']}"
        )
    strict = {"prohibited": "prohibited practice (proposed)", "high-risk": "high-risk (proposed)"}
    for r in rows:
        tower = next(s for s in seen["tower"]["systems"] if s["id"] == system_id(r["id"]))
        theirs = tower["ai_act"]["category"]
        if strict.get(r["ai_act"], "") != (theirs if theirs in strict.values() else ""):
            problems.append(f"{r['id']}: screening says {r['ai_act']}, control register {theirs}")
        in_value = next(u for u in seen["value"]["use_cases"] if u["id"] == r["id"])
        if in_value["costs"]["run_per_month"] != r["run_cost_eur_month"]:
            problems.append(f"{r['id']}: run cost differs between the value register and the bill")
    if {r["id"] for r in rows} != {uc["id"] for uc in company["use_cases"]}:
        problems.append("a use case was lost on the way")
    return problems


def euros(x) -> str:
    return "-" if x is None else f"{x:,.0f}"


def page(company: dict, rows: list[dict], seen: dict) -> str:
    bill = seen["bill"]
    council = seen["policy"]["summary"]
    lines = [
        f"# {company['name']}: AI portfolio on one page, {company['as_of']}",
        "",
        "Synthetic data. Every figure is another tool's output; the page proposes and the board",
        "decides. A use case is held at the first gate it does not pass: law, then control, then",
        "value, then use.",
        "",
        "| Use case | Used by (adoption tracker) | Worth, EUR a year (value register) "
        "| EU AI Act (screening) | Controls (register) | Held at | Question for the board |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        worth = "not valued in money"
        if r["measured_eur_year"] is not None and r["claim_eur_year"]:
            measured, claim = euros(r["measured_eur_year"]), euros(r["claim_eur_year"])
            worth = f"{measured} measured, {claim} claimed"
        lines.append(
            f"| {r['id']} {r['name']} | {r['adoption_pct']}%, says {r['tracker_says'].lower()} "
            f"| {worth} | {r['ai_act']} | {r['control_status']} | {r['held_at'] or '-'} "
            f"| {r['question']} |"
        )
    requests = sum(b["requests"] for b in bill.values())
    cost = sum(b["cost_eur"] for b in bill.values())
    masked = sum(b["masked"] for b in bill.values())
    failed = [c["id"] for c in seen["policy"]["controls"] if c["status"] == "ineffective"]
    lines += [
        "",
        "## Behind the page",
        "",
        f"- **Gateway:** {requests:,} model calls in November for EUR {cost:,.2f}, "
        f"{masked:,} phone numbers and IBANs masked before any left the group. The usage log "
        "holds the same number of tasks.",
        f"- **Policy council:** {council['controls_by_status']['effective']} of "
        f"{council['controls']} controls work. These failed in November on what the other tools "
        f"found: {', '.join(failed)}. {council['decisions']} decisions are waiting.",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------------- running


def run_case(company: dict, repos: Path, work: Path) -> tuple[dict, list[dict]]:
    as_of = company["as_of"]
    where = {k: repos / name for k, name in TOOLS.items()}
    events = usage_log(company)
    volumes = tasks_per_month(events)
    chargeback = meter(company, events, work / "gateway")
    write_csv(work / "gateway" / "chargeback.csv", list(chargeback[0]), chargeback)
    bill = metered(company, chargeback)
    llm = [uc["id"] for uc in company["use_cases"] if uc["llm"]]
    seen: dict = {"bill": bill, "llm_tasks": sum(volumes[u, as_of[:7]] for u in llm)}

    def out(tool: str) -> Path:
        return work / tool / "results"

    def load(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))

    f = work / "tracker"
    tracker_inputs(company, events, bill, f)
    inputs = ["--register", f / "register.csv", "--events", f / "events.csv"]
    options = ["--config", f / "config.json", "--as-of", as_of, "--out", out("tracker")]
    run_tool(where["tracker"], "adoption_tracker.cli", "review", *inputs, *options)
    seen["tracker"] = load(next(out("tracker").glob("*.json")))

    f = work / "value"
    value_inputs(company, volumes, bill, f)
    inputs = ["--portfolio", f / "portfolio.json", "--measurements", f / "measurements.csv"]
    inputs += ["--validations", f / "validations.csv"]
    options = ["--as-of", as_of, "--out", out("value"), "--sample"]
    run_tool(where["value"], "avr", "run", *inputs, *options)
    seen["value"] = load(out("value") / "facts.json")

    f = work / "act"
    act_inputs(company, f)
    inputs = ["--portfolio", f / "portfolio.json", "--evidence", f / "evidence.csv"]
    inputs += ["--literacy", f / "literacy.csv"]
    run_tool(
        where["act"], "ai_act_readiness", "report", *inputs, "--as-of", as_of, "--out", out("act")
    )
    seen["act"] = load(next(out("act").glob("*.json")))

    f = work / "tower"
    tower_inputs(company, volumes, f)
    inputs = ["--inventory", f / "inventory.json", "--providers", f / "providers.json"]
    inputs += ["--evidence", f / "evidence.csv"]
    options = ["--as-of", as_of, "--out", out("tower"), "--sample"]
    run_tool(where["tower"], "agentct", "run", *inputs, *options)
    seen["tower"] = load(out("tower") / "facts.json")

    f = work / "policy"
    policy_inputs(company, seen, f)
    names = ("tests", "exceptions", "attestations", "issues")
    inputs = ["--framework", f / "framework.json"]
    for name in names:
        inputs += [f"--{name}", f / f"{name}.csv"]
    options = ["--as-of", as_of, "--out", out("policy"), "--sample"]
    run_tool(where["policy"], "pcl", "run", *inputs, *options)
    seen["policy"] = load(out("policy") / "facts.json")
    return seen, [board_row(uc, seen) for uc in company["use_cases"]]


def export(work: Path, repos: Path, company: dict, seen: dict) -> None:
    """Refresh examples/northwind in each tool's repository: its inputs and its result."""
    for tool, name in TOOLS.items():
        target = repos / name / "examples" / "northwind"
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(work / tool, target, ignore=shutil.ignore_patterns("*.db"))
        text = chapter(tool, company, seen)
        (target / "README.md").write_text(text, encoding="utf-8", newline="\n")


def chapter(tool: str, company: dict, seen: dict) -> str:
    """The page that introduces a tool's Northwind example, with links to the chapters around it."""
    book = json.loads((HERE / "chapters.json").read_text(encoding="utf-8"))
    chapters = book["chapters"]
    here = next(c for c in chapters if c["tool"] == tool)
    owner = "https://github.com/flam7791"
    lines = [
        f"# Northwind, chapter {here['n']} of {len(chapters)}: {here['question'].lower()}",
        "",
        f"{company['name']} runs eight AI use cases. Six tools look at the same eight, each using",
        f"what the others produced, as of {company['as_of']}. Synthetic data.",
        "",
        f"- **Takes:** {here['takes']}.",
        f"- **Finds:** {finding(tool, seen)}",
        f"- **Gives:** {here['gives']}.",
        "",
        f"Try it in the browser: [{here['question']}]({book['site']}/{here['repo']}/)",
        "",
        "| Chapter | Question | Repository |",
        "|---|---|---|",
    ]
    for c in chapters:
        name = "this one" if c is here else f"[{c['repo']}]({owner}/{c['repo']})"
        lines.append(f"| {c['n']} | {c['question']} | {name} |")
    lines += [
        "",
        f"The board reads all six on [one page]({book['site']}/{book['board']}/). These files are",
        f"written by [run_case.py]({owner}/{book['board']}/blob/main/northwind/run_case.py), and",
        "its CI fails if two tools contradict each other. Do not edit them by hand.",
        "",
    ]
    return "\n".join(lines)


def finding(tool: str, seen: dict) -> str:
    """One sentence per chapter, from the results."""
    if tool == "gateway":
        bill = seen["bill"].values()
        return (
            f"{sum(b['requests'] for b in bill):,} model calls cost EUR "
            f"{sum(b['cost_eur'] for b in bill):,.0f} in November, and "
            f"{sum(b['masked'] for b in bill):,} phone numbers and IBANs were masked "
            "before they left."
        )
    if tool == "tracker":
        best = max(seen["tracker"]["use_cases"], key=lambda u: u["metrics"]["adoption"])
        share, name = best["metrics"]["adoption"], best["name"]
        return f"{name} is the most used of the eight: {share:.0%} of the people it is for."
    if tool == "value":
        v = seen["value"]["portfolio"]["value"]
        return (
            f"business cases claim EUR {v['claimed_annual']:,} a year; EUR "
            f"{v['measured_run_rate_annual']:,} is measured, and Finance has signed off EUR "
            f"{v['validated_total_to_date']:,} so far."
        )
    if tool == "act":
        banned = [u["name"] for u in seen["act"]["use_cases"] if u["category"] == "prohibited"]
        risky = [u["name"] for u in seen["act"]["use_cases"] if u["category"] == "high-risk"]
        return f"{', '.join(banned)} looks prohibited; {' and '.join(risky)} are high-risk."
    if tool == "tower":
        p = seen["tower"]["portfolio"]
        n = len(seen["tower"]["decisions_for_committee"])
        return (
            f"{p['by_rag']['red']} of {p['systems']} systems are red, so {n} go to the committee."
        )
    s = seen["policy"]["summary"]
    broken = s["controls_by_status"]["ineffective"]
    return f"{broken} of {s['controls']} controls failed in November on what the other tools found."


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repos", type=Path, default=HERE.parents[1], help="folder with the tools")
    ap.add_argument("--out", type=Path, default=HERE / "results")
    ap.add_argument("--export", action="store_true", help="refresh examples/northwind in each tool")
    ap.add_argument("--check-examples", action="store_true", help="compare them instead")
    args = ap.parse_args()
    repos = args.repos.resolve()
    sys.path.insert(0, str(repos / TOOLS["gateway"] / "src"))
    company = json.loads((HERE / "company.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "gateway").mkdir()
        seen, rows = run_case(company, repos, work)
        problems = check_story(company, seen, rows)
        if args.export:
            export(work, repos, company, seen)
        if args.check_examples:
            problems += compare_examples(work, repos)
    args.out.mkdir(parents=True, exist_ok=True)
    write_json(args.out / "board.json", {"as_of": company["as_of"], "use_cases": rows})
    (args.out / "board.md").write_text(page(company, rows, seen), encoding="utf-8", newline="\n")
    for p in problems:
        print("FAIL:", p)
    print(f"{len(rows)} use cases through {len(TOOLS)} tools; {len(problems)} contradiction(s)")
    return 1 if problems else 0


def compare_examples(work: Path, repos: Path) -> list[str]:
    """The inputs each tool publishes as its Northwind chapter are the ones this run produced."""
    problems = []
    for tool, name in TOOLS.items():
        for made in sorted((work / tool).glob("*.*")):
            if made.suffix == ".db":
                continue
            published = repos / name / "examples" / "northwind" / made.name
            if not published.exists() or published.read_bytes() != made.read_bytes():
                problems.append(f"{name}: examples/northwind/{made.name} is not what this run made")
    # The pages share one kit: a change in one repository has to reach all of them.
    ours = HERE.parent / "site"
    for shared in ("app.js", "style.css", "index.html", "demo_page.py", "chapters.json"):
        for name in TOOLS.values():
            if (repos / name / "site" / shared).read_bytes() != (ours / shared).read_bytes():
                problems.append(f"{name}: site/{shared} differs from the platform's copy")
    if (HERE / "chapters.json").read_bytes() != (ours / "chapters.json").read_bytes():
        problems.append("site/chapters.json differs from northwind/chapters.json")
    return problems


if __name__ == "__main__":
    sys.exit(main())
