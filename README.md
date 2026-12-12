# 🚨 Incident War Room — Multi-Agent ITSM Incident Management

Multi-agent system (LangGraph + Streamlit + Groq `openai/gpt-oss-120b`) that handles a **major incident** end to end.

| Pattern | Agent(s) | Benefit |
|---|---|---|
| Router / specialist | Triage Router picks service, severity, which specialists to wake | Routing cost & accuracy |
| Orchestrator / worker (parallel) | Log Analyst, Change Correlator, Knowledge Matcher, Impact Assessor | ~4x faster investigation, specialised prompt + tool each |
| Supervisor | Reconciles findings into ranked root-cause hypotheses | Quality on conflicting evidence |
| Maker / checker | Resolution Planner drafts, Safety Reviewer rejects until rollback/verify/comms exist | Safer runbooks |
| Worker | Comms Writer: ticket, exec update, technical handoff | Automates manual toil |

## Run locally
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# put your key in .streamlit/secrets.toml  ->  GROQ_API_KEY = "gsk_..."
streamlit run app.py
```
No key? Pick **Demo mode** in the sidebar (offline, deterministic).

## Test
`pip install pytest && pytest -q tests`

## Deploy to Streamlit Community Cloud
1. Go to https://share.streamlit.io and sign in with GitHub.
2. **Create app** -> pick this repo, branch `main`, main file `app.py`.
3. **Advanced settings -> Secrets**, paste: `GROQ_API_KEY = "gsk_..."`
4. Deploy. `.streamlit/secrets.toml` is git-ignored, never commit keys.
