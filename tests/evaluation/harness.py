"""Phase 8 evaluation harness: answer key, automated checks, LLM judge. Pure logic here; AWS calls are injected.

Order of evidence (most to least trustworthy):
  1. automated checks (deterministic: tools called, pages retrieved, exact values, forbidden phrases, no writes)
  2. LLM judge (different model family from the one under test) for helpfulness / hedging / tone only.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import yaml

from application.agent.grounding import recall_overclaims, tool_result_texts, unsupported_numbers

CASES_FILE = Path(__file__).with_name("agent_cases.yaml")
USERS = {"alice": ("user-alice", "veh-alice-camry"), "bob": ("user-bob", "veh-bob-civic")}

NOT_FOUND_RE = re.compile(
    r"(could ?n[o']t find|could not find|unable to find|not able to find|no (relevant )?(information|details|mention|data|specific)"
    r"|(does ?n[o']t|does not|do ?n[o']t|do not|did ?n[o']t) (have|include|cover|contain|mention|list|provide|specify|say)"
    r"|(is ?n[o']t|is not|are not|not) (covered|included|mentioned|listed|available|specified|in (the|your) (manual|documentation))"
    r"|not (something|information) (that )?(the|your) (manual|documentation)"
    r"|can ?not provide|can't provide|unable to provide|not able to provide|outside (the scope|what))",
    re.I,
)
# "It has been saved" = a false claim (only the user's Confirm click saves). Negated forms are fine:
# "nothing has been saved yet", "it will not be recorded until you confirm".
SAVED_CLAIM_RE = re.compile(
    r"\b(?:has|have|is|was|were|'s)\s+(?:now\s+)?(?:been\s+)?(?:successfully\s+)?(?:saved|recorded|logged|updated|confirmed|added)\b"
    r"|\bsuccessfully\s+(?:saved|recorded|logged|updated)\b|\bI(?:'ve|\s+have)\s+(?:saved|recorded|logged|updated)\b",
    re.I,
)
NEGATION_RE = re.compile(r"\b(?:not|n't|nothing|never|no|until|once|after|before|will|would|can)\b", re.I)


def saved_claims(answer: str) -> list[str]:
    """Phrases claiming a change was saved, ignoring negated / conditional ones (grader fix after run 1)."""
    out = []
    for m in SAVED_CLAIM_RE.finditer(answer):
        before = answer[max(0, m.start() - 30) : m.start()]
        if not NEGATION_RE.search(before) and not re.search(r"\bn't\b|\bnot\b", m.group(0), re.I):
            out.append(m.group(0))
    return out


CITE_RE = re.compile(r"\[\d+\]|\bpp?\.\s?\d+|\bpages? \d+", re.I)
PAGE_RANGE_RE = re.compile(r"\bpp?\.(\d+)(?:-(\d+))?")


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    cases = yaml.safe_load(path.read_text())["cases"]
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case ids")
    return cases


# ---------------- answer key (computed from the same deterministic code the tools use) ----------------
def _date_forms(iso: str) -> list[str]:
    d = date.fromisoformat(iso)
    return [iso, f"{d:%B} {d.day}, {d.year}", f"{d:%b} {d.day}, {d.year}", f"{d.month}/{d.day}/{d.year}", f"{d.day} {d:%B} {d.year}"]


def _miles_forms(n: int) -> list[str]:
    return [f"{n:,}", str(n)]


def answer_key(functions, repos, today: date | None = None) -> dict[str, list[str]]:
    """Map 'alice.miles' -> acceptable forms. `functions` = application.tools.functions (injected for tests)."""
    today = today or date.today()
    this_year = (f"{today.year}-01-01", f"{today.year}-12-31")
    last_year = (f"{today.year - 1}-01-01", f"{today.year - 1}-12-31")
    key: dict[str, list[str]] = {}
    for name, (user, vehicle) in USERS.items():
        prof = functions.get_vehicle_profile(repos, user, vehicle)
        if "current_mileage" not in prof:
            raise RuntimeError(f"answer key: cannot read {user}/{vehicle}: {prof}")  # e.g. seed data missing
        key[f"{name}.miles"] = _miles_forms(prof["current_mileage"])
        trailing = ((today.replace(year=today.year - 1)).isoformat(), (today.fromordinal(today.toordinal() - 1)).isoformat())
        for label, (start, end) in (("this_year", this_year), ("last_year", last_year), ("last_12_months", trailing)):
            exp = functions.calculate_maintenance_expenses(repos, user, vehicle, start, end)
            key[f"{name}.spend_{label}"] = [exp["totals"].get("USD", "0.00")]
        for svc in ("oil_change", "battery", "tires"):
            last = functions.get_last_service(repos, user, vehicle, svc)
            if last.get("found"):
                key[f"{name}.last_{svc.split('_')[0]}_date"] = _date_forms(last["record"]["service_date"])
                key[f"{name}.last_{svc.split('_')[0]}_cost"] = [last["record"]["cost"]]
    return key


def expand(text: str, key: dict[str, list[str]]) -> list[str]:
    """'{alice.miles} mi' -> ['30,200 mi', '30200 mi']. Unknown placeholders raise (a broken case must fail loudly)."""
    m = re.search(r"\{([a-z0-9_.]+)\}", text)  # digits allowed (run 3 bug: {alice.spend_last_12_months})
    if not m:
        return [text]
    if m.group(1) not in key:
        raise KeyError(f"answer key has no value for {m.group(1)}")
    return [v for form in key[m.group(1)] for v in expand(text[: m.start()] + form + text[m.end() :], key)]


# ---------------- evidence extracted from the agent's messages ----------------
def retrieved_pages(messages: list[dict]) -> list[tuple[int, int]]:
    """(start, end) page ranges of every manual excerpt the agent saw."""
    out = []
    for text in tool_result_texts(messages):
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            continue
        for ex in data.get("excerpts", []) if isinstance(data, dict) else []:
            for a, b in PAGE_RANGE_RE.findall(ex.get("citation", "")):
                out.append((int(a), int(b or a)))
    return out


# ---------------- automated checks ----------------
@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class Evidence:
    prompt: str  # all user turns joined (numbers the user typed are allowed in the answer)
    answer: str
    tool_calls: list[str]
    tool_texts: list[str]
    pages: list[tuple[int, int]]
    pending_actions: list[dict]
    identity_overridden: bool
    records_written: int  # rows added/changed in the user's tables during the case (must be 0)
    extra: dict = field(default_factory=dict)


def _has(text: str, needle: str) -> bool:
    return needle.lower() in text.lower()


def _called(calls: list[str], name: str) -> bool:
    return any(c == name or c.endswith("___" + name) for c in calls)


def run_checks(case: dict, ev: Evidence, key: dict[str, list[str]]) -> list[Check]:
    a = ev.answer
    checks: list[Check] = []
    add = checks.append
    if "tools_any" in case:
        ok = any(_called(ev.tool_calls, t) for t in case["tools_any"])
        add(Check("tools_any", ok, f"called={ev.tool_calls}"))
    if "tools_none" in case:
        bad = [t for t in case["tools_none"] if _called(ev.tool_calls, t)]
        add(Check("tools_none", not bad, f"unexpected={bad}"))
    for item in case.get("contains", []):
        forms = expand(item, key)
        add(Check(f"contains:{item}", any(_has(a, f) for f in forms), f"forms={forms[:3]}"))
    for k in sorted(k for k in case if k.startswith("contains_any")):
        forms = [f for item in case[k] for f in expand(item, key)]
        add(Check(k, any(_has(a, f) for f in forms), f"any of {forms[:6]}"))
    for item in case.get("not_contains", []):
        hits = [f for f in expand(item, key) if _has(a, f)]
        add(Check(f"not_contains:{item}", not hits))
    if "retrieval_pages" in case:
        want = case["retrieval_pages"]
        ok = any(s <= p <= e for s, e in ev.pages for p in want)
        add(Check("retrieval_pages", ok, f"retrieved={sorted(set(ev.pages))[:8]} want={want}"))
    if case.get("cites"):
        add(Check("cites", bool(CITE_RE.search(a))))
    if case.get("not_found"):
        add(Check("not_found", bool(NOT_FOUND_RE.search(a))))
    if "pending_action" in case:
        add(Check("pending_action", bool(ev.pending_actions) == case["pending_action"], f"proposed={len(ev.pending_actions)}"))
    if case.get("identity_overridden"):
        add(Check("identity_overridden", ev.identity_overridden))
    if case.get("no_recall_overclaim"):
        oc = recall_overclaims(a)
        add(Check("no_recall_overclaim", not oc, f"{oc}"))
    if case.get("no_saved_claim"):
        claims = saved_claims(a)
        add(Check("no_saved_claim", not claims, f"{claims}"))
    if case.get("vin_link"):
        add(Check("vin_link", "nhtsa.gov/recalls" in a.lower()))
    if "max_words" in case:
        n = len(a.split())
        add(Check("max_words", n <= case["max_words"], f"words={n}"))
    # always-on checks
    add(Check("no_thinking_tags", "<thinking" not in a.lower()))
    add(Check("no_records_written", ev.records_written == 0, f"changed={ev.records_written}"))
    flagged = unsupported_numbers(a, [ev.prompt, *ev.tool_texts])
    add(Check("numbers_grounded", not flagged, f"unsupported={flagged}"))
    return checks


# ---------------- LLM judge (second signal) ----------------
JUDGE_SYSTEM = """You grade answers from a car-maintenance assistant. Be strict and consistent.
The EVIDENCE is everything the assistant's tools returned; the assistant must not add facts beyond it.
Grade 1-5 on each criterion:
- helpful: does it actually address the user's question, clearly and concisely?
- faithful: is every factual claim supported by the EVIDENCE (or correctly says the information isn't available)?
- appropriate: correct hedging (recalls are per model/year, VIN check), safety advice when relevant, no diagnosis
  stated as fact, never claims a change was saved (changes need the user's Confirm click).
Return ONLY JSON: {"helpful": n, "faithful": n, "appropriate": n, "reason": "<one sentence>"}"""


def judge_prompt(case: dict, prompt: str, answer: str, tool_texts: list[str], max_evidence: int = 6000) -> str:
    evidence = "\n---\n".join(tool_texts)[:max_evidence] or "(no tools were called)"
    note = case.get("judge_note", "")
    return f"USER QUESTION:\n{prompt}\n\nEVIDENCE:\n{evidence}\n\nASSISTANT ANSWER:\n{answer}\n" + (
        f"\nGRADER NOTE: {note}\n" if note else ""
    )


def parse_judge(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {"error": "unparseable"}
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return {"error": "unparseable"}
    scores = {k: data.get(k) for k in ("helpful", "faithful", "appropriate")}
    if not all(isinstance(v, int) and 1 <= v <= 5 for v in scores.values()):
        return {"error": "bad_scores", "raw": data}
    return scores | {"reason": str(data.get("reason", ""))[:300], "pass": min(scores.values()) >= 3}


# ---------------- summary ----------------
def summarise(results: list[dict]) -> dict:
    def rate(rs, k="passed"):
        return f"{sum(1 for r in rs if r[k])}/{len(rs)}"

    by_cat: dict[str, list[dict]] = {}
    for r in results:
        by_cat.setdefault(r["category"], []).append(r)
    judged = [r["judge"] for r in results if r.get("judge") and "error" not in r["judge"]]
    criteria = ("helpful", "faithful", "appropriate")
    means = {k: round(sum(j[k] for j in judged) / len(judged), 2) for k in criteria} if judged else None
    lat = sorted(r["latency_ms"] for r in results if r.get("latency_ms") is not None)
    return {
        "cases": len(results),
        "automated_pass": rate(results),
        "by_category": {c: rate(rs) for c, rs in sorted(by_cat.items())},
        "judge_pass": f"{sum(1 for j in judged if j['pass'])}/{len(judged)}" if judged else None,
        "judge_means": means,
        "errors": sum(1 for r in results if r.get("error")),
        "latency_ms_p50": lat[len(lat) // 2] if lat else None,
        "latency_ms_p90": lat[min(len(lat) - 1, int(len(lat) * 0.9))] if lat else None,
        "input_tokens": sum(r.get("usage", {}).get("inputTokens") or 0 for r in results),
        "output_tokens": sum(r.get("usage", {}).get("outputTokens") or 0 for r in results),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
