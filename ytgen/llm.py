"""Talking to the model. Uses the Anthropic Messages API over plain HTTPS (no SDK needed).

Every call asks for JSON and gets it back as a dict, so the pipeline never parses free text.
Tests swap in FakeLLM (tests/fakes.py) through the same .json() method.
"""
import json
import re
import urllib.error
import urllib.request

API_URL = "https://api.anthropic.com/v1/messages"


class LLMError(RuntimeError):
    pass


def extract_json(text: str):
    """Return the first JSON object in text (models sometimes wrap it in prose or a code fence)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start = text.find("{")
    if start < 0:
        raise LLMError("model reply contained no JSON object")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise LLMError("model reply had an unterminated JSON object")


class AnthropicLLM:
    def __init__(self, api_key: str, model: str, max_tokens: int = 8000, timeout: int = 180):
        if not api_key:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        self.api_key, self.model, self.max_tokens, self.timeout = api_key, model, max_tokens, timeout

    def complete(self, system: str, user: str) -> str:
        body = json.dumps({
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }).encode("utf-8")
        req = urllib.request.Request(API_URL, data=body, method="POST", headers={
            "content-type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise LLMError(f"Anthropic API {e.code}: {e.read().decode('utf-8', 'replace')[:500]}") from e
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")

    def json(self, system: str, user: str, step: str = "") -> dict:
        reply = self.complete(system + "\n\nReply with one JSON object only, no prose.", user)
        try:
            return extract_json(reply)
        except (LLMError, json.JSONDecodeError):
            # one retry, telling the model what went wrong
            reply = self.complete(system + "\n\nReply with one valid JSON object only. Your last reply was not valid JSON.", user)
            return extract_json(reply)
