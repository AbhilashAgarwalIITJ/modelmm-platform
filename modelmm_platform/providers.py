"""Optional, bounded LLM advice for each agent."""
from http.client import HTTPException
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

    def post(self, payload, timeout):
        """Send one bounded chat request and return the decoded JSON object."""
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        request = urllib.request.Request(
            self.url, json.dumps({"model": self.model, **payload}).encode(), headers)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                body = response.read(65537)
            if len(body) > 65536:
                raise ValueError("Oversized response")
            result = json.loads(body)
            if not isinstance(result, dict):
                raise ValueError("Expected a JSON object")
            return result
        except (OSError, HTTPException, ValueError) as exc:
            raise ProviderError("The configured model did not return a usable response") from exc

    def advise(self, role, remit, facts):
        messages = [
            {"role": "system", "content":
             f"You are the {role} agent. {remit} Consider only the supplied facts. "
             "Return a JSON object with decision (support or hold) and note (one short sentence). "
             "Use hold if material evidence is missing. Never approve, execute or change the action."},
            {"role": "user", "content": json.dumps(facts, allow_nan=False)},
        ]
        body = self.post({"messages": messages, "max_tokens": 220}, 20)
        try:
            answer = json.loads(body["choices"][0]["message"]["content"])
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise ProviderError("The configured planner did not return usable advice") from exc
        return validate_advice(answer)


def validate_advice(answer):
    if (not isinstance(answer, dict) or set(answer) != {"decision", "note"}
            or answer["decision"] not in ("support", "hold")
            or not isinstance(answer["note"], str) or not answer["note"].strip()
            or len(answer["note"]) > 600):
        raise ProviderError("The planner returned invalid advice")
    return answer
