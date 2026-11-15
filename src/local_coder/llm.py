"""OpenAI-compatible client for the local llama-server."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx

from .config import Config
from .server_mgr import ensure_server
from .state import touch_last_used


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class ChatResult:
    content: str
    reasoning: str
    prompt_tokens: int
    gen_tokens: int
    seconds: float
    finish: str


def estimate_tokens(text: str) -> int:
    return len(text) // 3 + 1


SAMPLING = {
    True: {"temperature": 0.6, "top_p": 0.95, "top_k": 20},
    False: {"temperature": 0.7, "top_p": 0.8, "top_k": 20},
}


class LlamaClient:
    def __init__(self, cfg: Config, transport: httpx.BaseTransport | None = None, profile: str | None = None):
        self.cfg = cfg
        self.profile = profile
        self.last_profile: str | None = None
        self.last_note: str = ""
        self.totals = {"prompt": 0, "gen": 0, "calls": 0}
        self._http = httpx.Client(transport=transport, timeout=httpx.Timeout(1800.0, connect=10.0), trust_env=False)

    def chat(self, messages: list[dict], think: bool, max_tokens: int = 16000,
             response_format: dict | None = None) -> ChatResult:
        info = ensure_server(self.cfg, self.profile)
        self.last_profile, self.last_note = info.profile, info.note
        body = {"messages": messages, "max_tokens": max_tokens,
                "chat_template_kwargs": {"enable_thinking": think}, **SAMPLING[think]}
        if response_format:
            body["response_format"] = response_format
        t0 = time.time()
        try:
            r = self._http.post(f"{info.base_url}/v1/chat/completions", json=body)
            r.raise_for_status()
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise LLMError(f"llama-server request failed: {e}") from e
        finally:
            touch_last_used(self.cfg.state_dir)
        choice = data["choices"][0]
        msg = choice["message"]
        tm = data.get("timings", {})
        res = ChatResult(
            content=msg.get("content") or "",
            reasoning=msg.get("reasoning_content") or "",
            prompt_tokens=int(tm.get("prompt_n", 0)),
            gen_tokens=int(tm.get("predicted_n", 0)),
            seconds=round(time.time() - t0, 2),
            finish=choice.get("finish_reason") or "",
        )
        self.totals["prompt"] += res.prompt_tokens
        self.totals["gen"] += res.gen_tokens
        self.totals["calls"] += 1
        return res

    def chat_json(self, messages: list[dict], schema: dict, think: bool, max_tokens: int = 16000) -> tuple[dict, ChatResult]:
        fmt = {"type": "json_schema", "json_schema": {"name": "out", "schema": schema}}
        msgs = list(messages)
        last_err = ""
        for _ in range(self.cfg.json_retries):
            res = self.chat(msgs, think=think, max_tokens=max_tokens, response_format=fmt)
            try:
                data = json.loads(res.content)
                if isinstance(data, dict):
                    return data, res
                last_err = "top-level value must be a JSON object"
            except ValueError as e:
                last_err = str(e)
            msgs = msgs + [
                {"role": "assistant", "content": res.content[:2000]},
                {"role": "user", "content": f"Your previous reply was not valid JSON ({last_err}). Reply with JSON only."},
            ]
        raise LLMError(f"model did not return valid JSON after {self.cfg.json_retries} tries: {last_err}")
