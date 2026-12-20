"""Devin CLI bridge — OpenAI-compatible shim over `devin -p`.

Runs on the HOST (the devin.exe binary cannot run inside the Linux
containers). UGA's ``openai_compatible`` model provider points at this
bridge, so every model call in UGA is answered by a Devin session —
the same pattern Sellbird uses with `claude`/`codex` headless.

Endpoints:
  GET  /v1/models            -> model list (compatibility)
  POST /v1/chat/completions  -> {model, messages, ...} -> Devin -p

Config (env):
  DEVIN_CLI_PATH   path to devin.exe (default: standard install path)
  DEVIN_BRIDGE_PORT  listen port (default 8790)
  DEVIN_BRIDGE_TIMEOUT  per-call timeout seconds (default 240)
  DEVIN_BRIDGE_MODEL  advertised model name (default "devin")
  DEVIN_BRIDGE_TOKEN  optional bearer token — when set, requests must
                      send `Authorization: Bearer <token>` (set the same
                      value as UGA_OPENAI_COMPATIBLE_API_KEY).

One-time setup: `devin auth login` (browser OAuth) before first use.

Stdlib only — no dependencies.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_CLI = (
    r"C:\Users\itsde\AppData\Local\Programs\Devin\resources\app"
    r"\extensions\windsurf\devin\bin\devin.exe"
)
PORT = int(os.environ.get("DEVIN_BRIDGE_PORT", "8790"))
TIMEOUT = int(os.environ.get("DEVIN_BRIDGE_TIMEOUT", "240"))
MODEL = os.environ.get("DEVIN_BRIDGE_MODEL", "devin")
CLI = os.environ.get("DEVIN_CLI_PATH", DEFAULT_CLI)
TOKEN = os.environ.get("DEVIN_BRIDGE_TOKEN") or None

# Devin is an agent, not a raw completion API. Constrain it hard: no
# tools, no files, no questions — just the text answer.
GUARD = (
    "You are being used as a text-completion backend inside another "
    "application. Do NOT use any tools, do NOT read or write files, do "
    "NOT run commands, do NOT ask questions, and do NOT add commentary "
    "about what you are doing. Output ONLY the requested response text.\n\n"
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]|\x1b\][^\x07]*\x07")
_call_lock = threading.Lock()


def _prompt_from_messages(messages: list[dict]) -> str:
    parts = []
    for m in messages:
        role = (m.get("role") or "").lower()
        content = m.get("content") or ""
        if isinstance(content, list):  # OpenAI multipart content
            content = "".join(
                p.get("text", "") for p in content if isinstance(p, dict))
        if role == "system":
            parts.append(f"[SYSTEM]\n{content}")
        elif role == "assistant":
            parts.append(f"[ASSISTANT]\n{content}")
        else:
            parts.append(f"[USER]\n{content}")
    return GUARD + "\n".join(parts)


def run_devin(prompt: str) -> str:
    """One `devin -p` call. Serialized — concurrent sessions are wasteful."""
    if not os.path.exists(CLI):
        raise RuntimeError(f"devin CLI not found at {CLI}")
    with _call_lock:
        # Neutral cwd so the agent does not "helpfully" explore a repo.
        with tempfile.TemporaryDirectory(prefix="devin-bridge-") as cwd:
            proc = subprocess.run(
                [CLI, "-p", "--respect-workspace-trust", "false",
                 "--permission-mode", "normal", "--", prompt],
                cwd=cwd, capture_output=True, text=True,
                timeout=TIMEOUT, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "")[-500:]
        raise RuntimeError(f"devin exited {proc.returncode}: {err}")
    out = _ANSI_RE.sub("", proc.stdout or "").strip()
    if not out:
        raise RuntimeError("devin returned empty output")
    return out


class Handler(BaseHTTPRequestHandler):
    def _authorized(self) -> bool:
        if not TOKEN:
            return True
        auth = self.headers.get("Authorization") or ""
        return auth == f"Bearer {TOKEN}"

    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if not self._authorized():
            self._json(401, {"error": {"message": "unauthorized"}})
            return
        if self.path.rstrip("/").endswith("/models"):
            self._json(200, {"object": "list", "data": [
                {"id": MODEL, "object": "model", "created": 0,
                 "owned_by": "devin-bridge"}]})
        else:
            self._json(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._json(401, {"error": {"message": "unauthorized"}})
            return
        if not self.path.rstrip("/").endswith("/chat/completions"):
            self._json(404, {"error": {"message": "not found"}})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._json(400, {"error": {"message": "bad json"}})
            return
        messages = req.get("messages") or []
        if not messages:
            self._json(400, {"error": {"message": "messages required"}})
            return
        try:
            t0 = time.time()
            text = run_devin(_prompt_from_messages(messages))
        except subprocess.TimeoutExpired:
            self._json(504, {"error": {"message": "devin timeout"}})
            return
        except Exception as exc:  # noqa: BLE001
            self._json(502, {"error": {"message": str(exc)[:400]}})
            return
        usage = {
            "prompt_tokens": sum(len(str(m.get("content") or "")) // 4
                                 for m in messages),
            "completion_tokens": len(text) // 4,
            "total_tokens": 0,
        }
        usage["total_tokens"] = (usage["prompt_tokens"]
                                 + usage["completion_tokens"])
        self._json(200, {
            "id": f"chatcmpl-devin-{int(t0)}",
            "object": "chat.completion",
            "created": int(t0),
            "model": MODEL,
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }],
            "usage": usage,
        })

    def log_message(self, fmt: str, *args) -> None:  # quieter logs
        sys.stderr.write("[devin-bridge] " + fmt % args + "\n")


def main() -> None:
    if not os.path.exists(CLI):
        print(f"WARNING: devin CLI not found at {CLI}; set DEVIN_CLI_PATH",
              file=sys.stderr)
    # 0.0.0.0 so Docker containers can reach the host via host.docker.internal.
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"devin-bridge listening on http://0.0.0.0:{PORT} "
          f"(cli={CLI}, timeout={TIMEOUT}s)")
    srv.serve_forever()


if __name__ == "__main__":
    main()
