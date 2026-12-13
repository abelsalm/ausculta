"""Calls to Claude through Claude Code in headless mode (`claude -p`).

This uses the Claude subscription you are signed in with in Claude Code:
no API key, no per-token bill, but calls count against your usage limits.
To keep each call small:
  - a short custom system prompt replaces Claude Code's default one,
  - no tools at all (`--tools ""`): the model only reads and writes text,
  - sessions are not saved,
  - the call runs from an empty folder, so no CLAUDE.md or memory is loaded,
  - the answer is constrained to a JSON schema (`--json-schema`).

Every call's token usage is appended to data/usage.jsonl.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

from .config import DATA_DIR

LLM_CWD = DATA_DIR / ".llm_cwd"
USAGE_LOG = DATA_DIR / "usage.jsonl"


class LLMError(RuntimeError):
    pass


class RefusalError(LLMError):
    """The model's safety classifier stopped the answer (can be a false positive on
    biology papers). Not retried as-is: the caller decides (e.g. abstract only, skip)."""


class LLMResult(BaseModel):
    data: dict
    usage: dict
    api_equivalent_usd: float | None = None  # what this would cost on the API (info only)
    duration_s: float


def build_command(model: str, effort: str, system_prompt: str, schema: dict,
                  fallback_model: str | None = None) -> list[str]:
    exe = shutil.which("claude")
    if not exe:
        raise LLMError("`claude` (Claude Code) not found on PATH.")
    cmd = [
        exe, "-p",
        "--model", model,
        "--effort", effort,
        "--tools", "",
        "--no-session-persistence",
        "--system-prompt", system_prompt,
        "--output-format", "json",
        "--json-schema", json.dumps(schema),
    ]
    if fallback_model:
        cmd += ["--fallback-model", fallback_model]
    return cmd


def parse_output(stdout: str) -> tuple[dict, dict, float | None]:
    """Extract (structured_output, usage, cost) from `claude -p --output-format json`."""
    try:
        out = json.loads(stdout)
    except json.JSONDecodeError as e:
        raise LLMError(f"claude returned non-JSON output: {stdout[:500]}") from e
    if out.get("safety_stops") or out.get("stop_reason") == "refusal":
        raise RefusalError(f"refused by a safety classifier "
                           f"(safety_stops={out.get('safety_stops')}): {str(out.get('result'))[:300]}")
    if out.get("is_error") or out.get("subtype") != "success":
        raise LLMError(f"claude call failed: subtype={out.get('subtype')} "
                       f"result={str(out.get('result'))[:500]}")
    data = out.get("structured_output")
    if data is None:  # fall back to parsing the text result
        try:
            data = json.loads(out.get("result", ""))
        except json.JSONDecodeError as e:
            raise LLMError("claude returned no structured output") from e
    return data, out.get("usage", {}), out.get("total_cost_usd")


def call(prompt: str, *, model: str, effort: str, system_prompt: str, schema: dict,
         fallback_model: str | None = None, label: str = "", timeout_s: int = 1800,
         retries: int = 2) -> LLMResult:
    LLM_CWD.mkdir(parents=True, exist_ok=True)
    cmd = build_command(model, effort, system_prompt, schema, fallback_model)
    # Never let a stray API key switch the call from the subscription to API billing.
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        t0 = time.monotonic()
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                                  cwd=LLM_CWD, env=env, timeout=timeout_s)
            safe = re.sub(r"[^\w.:-]", "_", label or "call")  # bioRxiv DOIs contain "/"
            (LLM_CWD / f"last_{safe}.json").write_text(proc.stdout)  # for debugging
            if proc.returncode != 0 and not proc.stdout.strip():
                raise LLMError(f"claude exited {proc.returncode}: {proc.stderr[:500]}")
            data, usage, cost = parse_output(proc.stdout)
        except RefusalError as e:
            _log_usage(label, model, effort, LLMResult(
                data={}, usage=_usage_of(proc.stdout), duration_s=round(time.monotonic() - t0, 1)),
                refused=True)
            raise RefusalError(f"{label}: {e}") from e
        except (LLMError, subprocess.TimeoutExpired) as e:
            last_err = e
            if re.search(r"Failed to authenticate|401|Invalid bearer token|Not logged in", str(e)):
                raise LLMError(f"{label}: Claude authentication failed (check the login or "
                               f"CLAUDE_CODE_OAUTH_TOKEN): {e}") from e  # retrying won't help
            if attempt < retries:
                time.sleep(20 * (attempt + 1))
                continue
            raise LLMError(f"{label}: {e}") from e
        result = LLMResult(data=data, usage=usage, api_equivalent_usd=cost,
                           duration_s=round(time.monotonic() - t0, 1))
        _log_usage(label, model, effort, result)
        return result
    raise LLMError(f"{label}: {last_err}")


def _usage_of(stdout: str) -> dict:
    try:
        return json.loads(stdout).get("usage", {}) or {}
    except (json.JSONDecodeError, AttributeError):
        return {}


def _log_usage(label: str, model: str, effort: str, r: LLMResult, refused: bool = False) -> None:
    USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    u = r.usage
    entry = {
        "time": datetime.now(timezone.utc).isoformat(),
        "label": label, "model": model, "effort": effort, "refused": refused,
        "input_tokens": u.get("input_tokens", 0)
        + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
        "output_tokens": u.get("output_tokens", 0),
        "thinking_tokens": (u.get("output_tokens_details") or {}).get("thinking_tokens", 0),
        "api_equivalent_usd": r.api_equivalent_usd,
        "duration_s": r.duration_s,
    }
    with open(USAGE_LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def load_prompt(name: str) -> str:
    return (Path(__file__).parent / "prompts" / f"{name}.md").read_text()
