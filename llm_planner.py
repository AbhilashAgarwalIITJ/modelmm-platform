"""Optional LLM planning over action names, gate booleans, and budget totals."""
import json
import os
import urllib.parse
import urllib.request


def explain(action, budget, gates):
    base = os.environ["MODELMM_LLM_URL"].rstrip("/")
    url = urllib.parse.urlparse(base)
    if (url.scheme != "https" and
            not (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"})):
        raise ValueError("Use HTTPS or a loopback LLM endpoint")
    payload = {
        "model": os.environ["MODELMM_LLM_MODEL"],
        "messages": [
            {"role": "system", "content": "Review the allowed next action for a model improvement project. "
             "Return one JSON object with decision (proceed or request_evidence) and reason (short string). "
             "Consider remaining budget and observed gates. Never invent evidence or authorize execution."},
            {"role": "user", "content": json.dumps(
                {"allowed_action": action, "remaining_budget": budget, "observed_gates": gates})},
        ],
        "temperature": 0,
    }
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("MODELMM_LLM_KEY")
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(base + "/chat/completions", json.dumps(payload).encode(), headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        reply = json.load(response)["choices"][0]["message"]["content"]
    result = json.loads(reply)
    if (result["decision"] not in {"proceed", "request_evidence"}
            or not isinstance(result["reason"], str)
            or not 0 < len(result["reason"].strip()) <= 1200):
        raise ValueError("LLM returned an invalid proposal. Retry without --llm for policy planning.")
    return result
