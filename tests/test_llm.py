import json

import pytest

from ausculta.llm import LLMError, RefusalError, build_command, parse_output


def test_parse_output_structured():
    out = json.dumps({"type": "result", "subtype": "success", "is_error": False,
                      "result": "ignored", "structured_output": {"a": 1},
                      "usage": {"input_tokens": 5}, "total_cost_usd": 0.01})
    data, usage, cost = parse_output(out)
    assert data == {"a": 1}
    assert usage == {"input_tokens": 5}
    assert cost == 0.01


def test_parse_output_falls_back_to_result_text():
    out = json.dumps({"subtype": "success", "is_error": False, "result": '{"b": 2}'})
    assert parse_output(out)[0] == {"b": 2}


def test_parse_output_error():
    out = json.dumps({"subtype": "error_max_turns", "is_error": True, "result": "nope"})
    with pytest.raises(LLMError):
        parse_output(out)


def test_parse_output_refusal_detected():
    out = json.dumps({"subtype": "success", "is_error": False, "safety_stops": 1,
                      "structured_output": {"title": "Notice", "turns": []}})
    with pytest.raises(RefusalError):
        parse_output(out)


def test_parse_output_not_json():
    with pytest.raises(LLMError):
        parse_output("Error: not logged in")


def test_build_command_has_no_tools_and_schema():
    cmd = build_command("claude-haiku-5-5", "low", "sys", {"type": "object"}, "fallback-m")
    assert cmd[1] == "-p"
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--model") + 1] == "claude-haiku-5-5"
    assert json.loads(cmd[cmd.index("--json-schema") + 1]) == {"type": "object"}
    assert cmd[cmd.index("--fallback-model") + 1] == "fallback-m"
    assert "--bare" not in cmd  # --bare would require an API key


def test_auth_error_is_not_retried(monkeypatch):
    import subprocess

    from ausculta import llm

    calls = []

    def fake_run(*a, **k):
        calls.append(1)
        return subprocess.CompletedProcess(a, 1, stdout="", stderr="Failed to authenticate. API Error: 401")

    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    try:
        llm.call("x", model="m", effort="low", schema={"type": "object"}, system_prompt="s", label="t")
    except llm.LLMError as e:
        assert "authentication failed" in str(e)
    assert len(calls) == 1
