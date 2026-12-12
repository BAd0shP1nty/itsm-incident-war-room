"""Incident War Room: router -> parallel specialists -> supervisor -> maker/checker loop -> comms.

Patterns used
  1. Router/specialist   : Triage agent classifies and picks which specialists to wake.
  2. Orchestrator/worker : Specialists run IN PARALLEL (LangGraph Send fan-out).
  3. Supervisor          : Synthesizer weighs conflicting evidence into ranked root causes.
  4. Maker/checker       : Planner drafts a fix, Safety Reviewer rejects/approves (max 2 revisions).
"""
import operator, time
from typing import Annotated
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.types import Send
from . import data

SPECIALISTS = {
    "log_analyst":        ("Log Analyst",        data.tool_logs,      "Find the earliest anomaly, error pattern and likely failing component in these logs."),
    "change_correlator":  ("Change Correlator",  data.tool_changes,   "Identify which recent change most plausibly caused this incident and give its rollback."),
    "knowledge_matcher":  ("Knowledge Matcher",  data.tool_knowledge, "Match to known KB fixes and similar past incidents; say which is the best precedent."),
    "impact_assessor":    ("Impact Assessor",    data.tool_impact,    "Quantify business impact (users, revenue/hour, dependents) and recommend severity P1-P4."),
}

class State(TypedDict, total=False):
    incident: str
    triage: dict
    findings: Annotated[list, operator.add]
    trace: Annotated[list, operator.add]
    rca: dict
    draft: str
    review: dict
    revisions: int
    comms: dict
    spec: str  # per-worker payload

def build_graph(llm):
    def log(agent, pattern, t0, note=""):
        return {"agent": agent, "pattern": pattern, "start": t0, "end": time.time(), "note": note}

    # ---- 1. ROUTER ----
    def triage(state):
        t0 = time.time()
        inc = state["incident"]
        low = inc.lower()
        def demo():
            svc = ("vpn-gateway" if "vpn" in low else "mail-relay" if ("email" in low or "mail" in low)
                   else "payments-api")
            sev = {"payments-api": "P1", "vpn-gateway": "P1", "mail-relay": "P2"}[svc]
            cat = {"payments-api": "Application / Database", "vpn-gateway": "Network / Security", "mail-relay": "Messaging"}[svc]
            return {"service": svc, "category": cat, "severity": sev, "major": sev == "P1",
                    "specialists": list(SPECIALISTS), "reason": f"Keywords in report map to {svc}; wake all specialists."}
        res = llm.ask("triage",
            "You are an ITSM triage router. Output ONLY JSON: {\"service\": one of [" + data.catalog() + "], \"category\": str, "
            "\"severity\": \"P1|P2|P3|P4\", \"major\": bool, \"specialists\": subset of "
            + str(list(SPECIALISTS)) + ", \"reason\": short str}. P1/P2 => include all specialists.",
            inc, demo, as_json=True)
        res["specialists"] = [s for s in res.get("specialists", []) if s in SPECIALISTS] or list(SPECIALISTS)
        if res.get("service") not in data.SERVICES: res["service"] = "payments-api"
        return {"triage": res, "trace": [log("Triage Router", "router", t0, res["reason"] if "reason" in res else "")]}

    def fan_out(state):
        return [Send("specialist", {"incident": state["incident"], "triage": state["triage"], "spec": s})
                for s in state["triage"]["specialists"]]

    # ---- 2. PARALLEL WORKERS (specialised prompt + specialised tool each) ----
    def specialist(state):
        t0 = time.time()
        key = state["spec"]; name, tool, task = SPECIALISTS[key]
        svc = state["triage"]["service"]
        evidence = tool(svc)
        def demo():
            first = evidence.splitlines()
            return f"[{name}] Key evidence for {svc}: " + " | ".join(first[:3])
        out = llm.ask(key,
            f"You are the {name} in an ITSM incident war room. {task} Be concrete, cite IDs/timestamps, max 90 words.",
            f"Incident: {state['incident']}\nService: {svc}\nEvidence:\n{evidence}", demo, max_tokens=300)
        return {"findings": [{"agent": name, "key": key, "text": out, "evidence": evidence}],
                "trace": [log(name, "worker (parallel)", t0)]}

    # ---- 3. SUPERVISOR ----
    def supervisor(state):
        t0 = time.time()
        joined = "\n\n".join(f'## {f["agent"]}\n{f["text"]}' for f in state["findings"])
        svc = state["triage"]["service"]
        def demo():
            chg = data.get_service(svc)["changes"][0]
            return {"hypotheses": [
                {"cause": chg["desc"], "confidence": 0.86, "evidence": f'Change {chg["id"]} at {chg["when"]} precedes first errors'},
                {"cause": "Capacity / load spike unrelated to change", "confidence": 0.09, "evidence": "No traffic anomaly in logs"},
                {"cause": "Downstream dependency outage", "confidence": 0.05, "evidence": "Dependencies report healthy"}],
                "conflicts": "None material; specialists agree.", "recommended_severity": state["triage"]["severity"]}
        rca = llm.ask("supervisor",
            "You are the Incident Supervisor. Reconcile the specialists' findings, resolve conflicts, and output ONLY JSON: "
            "{\"hypotheses\":[{\"cause\":str,\"confidence\":0-1,\"evidence\":str}] (3 max, sorted), \"conflicts\":str, \"recommended_severity\":str}",
            f"Incident: {state['incident']}\n{joined}", demo, max_tokens=500, as_json=True)
        return {"rca": rca, "revisions": 0, "trace": [log("Supervisor", "supervisor", t0)]}

    # ---- 4. MAKER ----
    def planner(state):
        t0 = time.time()
        svc = state["triage"]["service"]; fb = (state.get("review") or {}).get("feedback", "")
        top = state["rca"]["hypotheses"][0]
        rev = state.get("revisions", 0)
        def demo():
            chg = data.get_service(svc)["changes"][0]
            base = (f"1. Confirm: {top['evidence']}.\n2. Mitigate: {chg['rollback']} ({chg['id']}).\n3. Verify: error rate and latency back to baseline for 10 min.")
            if rev == 0:
                return base  # first draft intentionally thin so the checker shows value
            return base + ("\n4. Rollback of the mitigation: re-apply the change after fix-forward is tested in staging."
                           "\n5. Comms: update status page, notify owner team, schedule PIR within 48h.")
        txt = llm.ask("planner",
            "You are the Resolution Planner (maker). Write a numbered, executable remediation runbook: confirm, mitigate, verify, rollback-of-the-mitigation, comms. "
            "Reference change/KB IDs. Max 150 words. If reviewer feedback is given, fix every point.",
            f"Top hypothesis: {top}\nAll hypotheses: {state['rca']['hypotheses']}\nKB/changes:\n{data.tool_knowledge(svc)}\n{data.tool_changes(svc)}\nReviewer feedback: {fb or 'none'}",
            demo, max_tokens=450)
        return {"draft": txt, "trace": [log("Resolution Planner", "maker", t0, f"draft v{rev+1}")]}

    # ---- 4b. CHECKER ----
    def reviewer(state):
        t0 = time.time()
        rev = state.get("revisions", 0)
        def demo():
            ok = "rollback of the mitigation" in state["draft"].lower()
            return {"approved": ok, "feedback": "" if ok else "Missing rollback plan for the mitigation and stakeholder comms step.", "risk": "Medium" if ok else "High"}
        r = llm.ask("reviewer",
            "You are the Change Safety Reviewer (checker). Reject runbooks that lack: a rollback for the mitigation, a verification step, blast-radius awareness, or comms. "
            "Output ONLY JSON: {\"approved\":bool,\"feedback\":str,\"risk\":\"Low|Medium|High\"}.",
            f"Runbook:\n{state['draft']}", demo, max_tokens=250, as_json=True)
        r["approved"] = bool(r.get("approved")) or rev >= 2
        return {"review": r, "revisions": rev + 1,
                "trace": [log("Safety Reviewer", "checker", t0, "approved" if r["approved"] else "rejected: " + r.get("feedback", ""))]}

    def after_review(state):
        return "comms" if state["review"]["approved"] else "planner"

    # ---- 5. COMMS ----
    def comms(state):
        t0 = time.time()
        svc = state["triage"]["service"]; s = data.get_service(svc); tr = state["triage"]
        def demo():
            return {"ticket_title": f"[{tr['severity']}] {svc}: {state['rca']['hypotheses'][0]['cause'][:80]}",
                    "exec_update": f"We are aware of an issue affecting {svc} (~{s['users']:,} users). Cause identified; mitigation is underway. Next update in 30 minutes.",
                    "technical_handoff": state["draft"],
                    "assignment_group": s["owner"]}
        out = llm.ask("comms",
            "You are the Communications agent. Output ONLY JSON: {\"ticket_title\":str,\"exec_update\":str (non-technical, 2 sentences, ETA),\"technical_handoff\":str,\"assignment_group\":str}.",
            f"Triage: {tr}\nRCA: {state['rca']}\nRunbook:\n{state['draft']}\nOwner group: {s['owner']}", demo, max_tokens=500, as_json=True)
        return {"comms": out, "trace": [log("Comms Writer", "worker", t0)]}

    g = StateGraph(State)
    g.add_node("triage", triage); g.add_node("specialist", specialist); g.add_node("supervisor", supervisor)
    g.add_node("planner", planner); g.add_node("reviewer", reviewer); g.add_node("comms", comms)
    g.add_edge(START, "triage")
    g.add_conditional_edges("triage", fan_out, ["specialist"])
    g.add_edge("specialist", "supervisor")
    g.add_edge("supervisor", "planner"); g.add_edge("planner", "reviewer")
    g.add_conditional_edges("reviewer", after_review, ["planner", "comms"])
    g.add_edge("comms", END)
    return g.compile()
