import time
import pandas as pd
import streamlit as st
from itsm_agents.llm import LLM
from itsm_agents.graph import build_graph, SPECIALISTS
from itsm_agents import data

st.set_page_config(page_title="Incident War Room", page_icon="🚨", layout="wide")

def get_key():
    try:
        return st.secrets.get("GROQ_API_KEY", "") or ""
    except Exception:
        return ""

st.title("🚨 Incident War Room — Multi-Agent Major Incident Response")
st.caption("Router → parallel specialists → supervisor → maker/checker runbook → comms. Powered by Groq · openai/gpt-oss-120b")

with st.sidebar:
    st.header("Engine")
    key = get_key()
    live_ok = bool(key)
    mode = st.radio("Mode", ["Live (Groq gpt-oss-120b)", "Demo (offline, no key)"],
                    index=0 if live_ok else 1)
    if mode.startswith("Live") and not live_ok:
        st.warning("No GROQ_API_KEY in secrets. Add it, or use Demo mode.")
    st.divider()
    st.markdown("**Why multi-agent?**\n"
                "- ⚡ **Speed**: 4 specialists investigate in parallel\n"
                "- 🎯 **Specialisation**: each has its own prompt + tool\n"
                "- 🧠 **Quality**: supervisor reconciles conflicting evidence\n"
                "- 🛡️ **Safety**: checker rejects runbooks with no rollback\n"
                "- 🤖 **Automation**: triage, RCA, runbook, ticket, exec update")

scenario = st.selectbox("Sample incident", list(data.SCENARIOS) + ["Custom…"])
text = st.text_area("Incident report", value="" if scenario == "Custom…" else data.SCENARIOS[scenario],
                    height=100, placeholder="Describe the incident…")
go = st.button("🚀 Open war room", type="primary", disabled=not text.strip())

if go:
    demo = mode.startswith("Demo")
    if not demo and not live_ok:
        st.error("Live mode needs GROQ_API_KEY in Streamlit secrets."); st.stop()
    graph = build_graph(LLM(api_key=key, demo=demo))
    st.session_state.pop("result", None)
    state = {"incident": text, "findings": [], "trace": []}
    status = st.status("War room opened…", expanded=True)
    t0 = time.time()
    try:
        for upd in graph.stream(state, stream_mode="updates"):
            for node, out in upd.items():
                for k, v in out.items():
                    if k == "findings": state["findings"] += v
                    elif k == "trace": state["trace"] += v
                    else: state[k] = v
                if node == "triage":
                    t = out["triage"]; status.write(f"🧭 **Router**: {t['service']} · {t['severity']} · {t['category']} → waking {len(t['specialists'])} specialists in parallel")
                elif node == "specialist":
                    status.write(f"🔎 **{out['findings'][0]['agent']}** reported")
                elif node == "supervisor": status.write("🧠 **Supervisor** ranked root-cause hypotheses")
                elif node == "planner": status.write(f"🛠️ **Planner** drafted runbook (v{state.get('revisions', 0)+1})")
                elif node == "reviewer":
                    r = out["review"]; status.write("✅ **Reviewer** approved" if r["approved"] else f"❌ **Reviewer** rejected: {r['feedback']}")
                elif node == "comms": status.write("📣 **Comms** prepared ticket + updates")
        state["wall"] = time.time() - t0
        st.session_state["result"] = state
        status.update(label=f"Resolved plan ready in {state['wall']:.1f}s", state="complete", expanded=False)
    except Exception as e:
        status.update(label="Failed", state="error")
        st.error(f"Agent run failed: {e}")

res = st.session_state.get("result")
if res:
    tr, rca, cm = res["triage"], res["rca"], res["comms"]
    spec = [t for t in res["trace"] if t["pattern"] == "worker (parallel)"]
    seq = sum(t["end"] - t["start"] for t in spec)
    par = max(t["end"] for t in spec) - min(t["start"] for t in spec)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Severity", tr["severity"]); c2.metric("Service", tr["service"])
    c3.metric("Specialist time", f"{par:.1f}s", f"-{seq-par:.1f}s vs sequential", delta_color="inverse")
    c4.metric("Reviewer loops", res["revisions"])
    svc = data.get_service(tr["service"])
    st.info(f"💰 Exposure: ~{svc['users']:,} users · ~${svc['revenue_per_hour']:,}/hour · owner **{svc['owner']}**")

    t1, t2, t3, t4, t5 = st.tabs(["🔎 Specialist findings", "🧠 Root cause", "🛠️ Runbook (maker/checker)", "📣 Ticket & comms", "⏱️ Agent timeline"])
    with t1:
        cols = st.columns(2)
        for i, f in enumerate(res["findings"]):
            with cols[i % 2]:
                with st.container(border=True):
                    st.subheader(f["agent"]); st.write(f["text"])
                    with st.expander("Tool evidence"): st.code(f["evidence"])
    with t2:
        for h in rca["hypotheses"]:
            st.write(f"**{h['cause']}**"); st.progress(float(h["confidence"]), text=f"{float(h['confidence']):.0%} — {h['evidence']}")
        st.caption("Conflicts: " + str(rca.get("conflicts", "")))
    with t3:
        st.markdown(res["draft"]); rv = res["review"]
        st.success(f"Approved by Safety Reviewer · risk {rv.get('risk','?')} · after {res['revisions']} review round(s)")
        for t in [t for t in res["trace"] if t["pattern"] == "checker"]:
            st.caption(f"Reviewer: {t['note']}")
    with t4:
        st.text_input("Ticket title", cm["ticket_title"]); st.text_input("Assignment group", cm["assignment_group"])
        st.text_area("Executive update", cm["exec_update"], height=90); st.text_area("Technical handoff", cm["technical_handoff"], height=180)
    with t5:
        base = min(t["start"] for t in res["trace"])
        df = pd.DataFrame([{"Agent": t["agent"], "Pattern": t["pattern"], "Start (s)": round(t["start"]-base, 2),
                            "Duration (s)": round(t["end"]-t["start"], 2)} for t in res["trace"]])
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.bar_chart(df.set_index("Agent")[["Start (s)", "Duration (s)"]])
