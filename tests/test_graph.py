import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from itsm_agents.llm import LLM
from itsm_agents.graph import build_graph
from itsm_agents.data import SCENARIOS

def run(text):
    llm = LLM(demo=True)
    return build_graph(llm).invoke({"incident": text, "findings": [], "trace": []})

def test_all_scenarios():
    for text in SCENARIOS.values():
        r = run(text)
        assert len(r["findings"]) == 4
        assert r["review"]["approved"] and r["revisions"] == 2  # maker/checker loop fired once
        assert r["comms"]["ticket_title"]
        spec = [t for t in r["trace"] if t["pattern"] == "worker (parallel)"]
        assert max(t["start"] for t in spec) < min(t["end"] for t in spec)  # overlapped = parallel

def test_routing():
    assert run(list(SCENARIOS.values())[1])["triage"]["service"] == "vpn-gateway"
