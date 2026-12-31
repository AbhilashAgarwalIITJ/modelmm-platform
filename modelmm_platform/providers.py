"""Optional, bounded LLM advice for each agent."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request


class ProviderError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class ChatProvider:
    def __init__(self, url, model, key=None):
        parsed = urllib.parse.urlparse(url)
        loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (parsed.scheme != "https" and not (parsed.scheme == "http" and loopback)
                or not parsed.hostname or parsed.username or parsed.query or parsed.fragment):
            raise ValueError("Use an HTTPS or loopback base URL without credentials in the URL")
        self.url = url.rstrip("/") + "/chat/completions"
        self.model = model
        self.key = key
        self.opener = urllib.request.build_opener(NoRedirect())

    @classmethod
    def from_env(cls):
        return cls(os.environ["MODELMM_LLM_URL"], os.environ["MODELMM_LLM_MODEL"],
                   os.environ.get("MODELMM_LLM_KEY"))

    def advise(self, role, remit, facts):
        messages = [
            {"role": "system", "content":
             f"You are the {role} agent. {remit} Consider only the supplied facts. "
             "Return a JSON object with decision (support or hold) and note (one short sentence). "
             "Use hold if material evidence is missing. Never approve, execute or change the action."},
            {"role": "user", "content": json.dumps(facts, allow_nan=False)},
        ]
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        request = urllib.request.Request(self.url, json.dumps({
            "model": self.model, "messages": messages, "max_tokens": 220
        }).encode(), headers)
        try:
            with self.opener.open(request, timeout=20) as response:
                body = response.read(65537)
            if len(body) > 65536:
                raise ValueError("Oversized response")
            reply = json.loads(body)["choices"][0]["message"]["content"]
            answer = json.loads(reply)
        except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError) as exc:
            raise ProviderError("The configured planner did not return usable advice") from exc
        return validate_advice(answer)


def validate_advice(answer):
    if (not isinstance(answer, dict) or set(answer) != {"decision", "note"}
            or answer["decision"] not in ("support", "hold")
            or not isinstance(answer["note"], str) or not answer["note"].strip()
            or len(answer["note"]) > 600):
        raise ProviderError("The planner returned invalid advice")
    return answer
