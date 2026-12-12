"""One gateway for all model calls. Live = Groq gpt-oss-120b. Demo = deterministic offline engine."""
import json, re, time

GROQ_MODEL = "openai/gpt-oss-120b"

def extract_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in: " + text[:200])
    return json.loads(m.group(0))

class LLM:
    def __init__(self, api_key=None, demo=False, model=GROQ_MODEL):
        self.demo, self.api_key, self.model = demo, api_key, model
        self._client = None
        self.calls = 0

    def _groq(self, max_tokens):
        from langchain_groq import ChatGroq
        return ChatGroq(model=self.model, api_key=self.api_key, temperature=0.2,
                        max_tokens=max_tokens + 700, reasoning_effort="low", max_retries=6)

    def ask(self, role, system, user, demo_answer, max_tokens=700, as_json=False):
        """demo_answer is a zero-arg callable producing the offline answer for this role."""
        self.calls += 1
        if self.demo:
            time.sleep(0.6)  # simulate latency so the parallel speed-up is visible
            out = demo_answer()
            return out
        msgs = [("system", system), ("user", user)]
        for attempt in range(2):
            reply = self._groq(max_tokens).invoke(msgs)
            text = (reply.content or "").strip()
            if not as_json:
                if text: return text
                continue
            try:
                return extract_json(text)
            except Exception:
                msgs.append(("user", "Return ONLY valid JSON, no prose."))
        raise RuntimeError(f"{role}: model returned nothing usable")
