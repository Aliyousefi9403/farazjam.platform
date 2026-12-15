"""Local LLM via Ollama (runs on your own GPU, e.g. the RTX 5090). No cloud.

Install Ollama, then e.g.:  ollama pull qwen2.5:14b   (good Persian; 32b fits a 5090 too)
If Ollama is not running, agents fall back to their rule-based output.
"""
from __future__ import annotations

import json
import re
import urllib.request


class LocalLLM:
    def __init__(self, url: str = "http://localhost:11434", model: str = "qwen2.5:14b", timeout: int = 300):
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def available(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/api/tags", timeout=3) as r:
                tags = json.loads(r.read().decode("utf-8"))
            return any(m.get("name", "").split(":")[0] == self.model.split(":")[0] for m in tags.get("models", []))
        except Exception:
            return False

    def chat(self, system: str, user: str, temperature: float = 0.3) -> str | None:
        body = {"model": self.model, "stream": False, "options": {"temperature": temperature},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        req = urllib.request.Request(self.url + "/api/chat", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))["message"]["content"]
        except Exception:
            return None

    def chat_json(self, system: str, user: str):
        """Ask for JSON; returns parsed JSON or None."""
        text = self.chat(system + "\nپاسخ را فقط به صورت JSON معتبر بده، بدون توضیح اضافه.", user)
        if not text:
            return None
        m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
        if not m:
            return None
        try:
            return json.loads(m.group(1))
        except ValueError:
            return None
