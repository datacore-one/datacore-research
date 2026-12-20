"""OpenRouter routing, fallback, and fail-closed tests for research_orchestrator."""
from __future__ import annotations

import json
import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _research_harness as H  # noqa: E402


class _FakeResp:
    def __init__(self, body: bytes):
        self._body = body

    def read(self, limit: int = -1) -> bytes:
        return self._body[:limit] if limit >= 0 else self._body


def test_openrouter_routing_runs_first_with_realistic_timeout(tmp_path, monkeypatch):
    R = H.load()
    routing = tmp_path / "model_routing.yaml"
    routing.write_text(
        "version: 1\ndefault:\n  provider: anthropic\n"
        "tasks:\n  research:\n    provider: openrouter\n    model: qwen/qwen3.8-27b\n"
    )
    monkeypatch.setenv("DATACORED_MODEL_ROUTING", str(routing))
    monkeypatch.setattr(R, "_openrouter_key", lambda: "test-key")

    seen = []

    @contextmanager
    def fake_urlopen(req, *, timeout=30):
        seen.append((req.full_url, json.loads(req.data.decode("utf-8")), dict(req.header_items()), timeout))
        yield _FakeResp(json.dumps({
            "choices": [{"message": {"content": r'{"title": "Ben\'s Bites: Unauthorized Access", "ok": true}'}}]
        }).encode("utf-8"))

    import secret_http
    monkeypatch.setattr(secret_http, "urlopen", fake_urlopen)
    monkeypatch.setattr(R, "_sdk_call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("SDK should not run")))

    got = R._claude_json("return json", 180, "test")
    assert got == {"title": "Ben's Bites: Unauthorized Access", "ok": True}
    assert seen and seen[0][0] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen[0][1]["model"] == "qwen/qwen3.8-27b"
    assert seen[0][2]["Authorization"] == "Bearer test-key"
    assert seen[0][3] == 180


def test_openrouter_failure_falls_back_to_sdk(tmp_path, monkeypatch):
    R = H.load()
    routing = tmp_path / "model_routing.yaml"
    routing.write_text("version: 1\ndefault:\n  provider: openrouter\n")
    monkeypatch.setenv("DATACORED_MODEL_ROUTING", str(routing))
    monkeypatch.setattr(R, "_openrouter_key", lambda: None)
    monkeypatch.setattr(R, "_sdk_call", lambda *a, **k: '{"from_sdk": true}')
    assert R._claude_json("return json", 90, "test") == {"from_sdk": True}


def test_sdk_silent_auth_failure_triggers_openrouter_fallback(tmp_path, monkeypatch):
    from dataclasses import dataclass

    @dataclass
    class FakeResult:
        is_error: bool
        result: str
        errors: list | None = None
        subtype: str = "success"
        total_cost_usd: float = 0.0

    R = H.load()
    routing = tmp_path / "model_routing.yaml"
    routing.write_text("version: 1\ndefault:\n  provider: anthropic\n")
    monkeypatch.setenv("DATACORED_MODEL_ROUTING", str(routing))
    monkeypatch.setattr(R, "_SdkResultMessage", FakeResult)

    async def fake_query(prompt, options):
        yield FakeResult(is_error=False, result="Please run /login to continue")

    monkeypatch.setattr(R, "_sdk_query", fake_query)
    monkeypatch.setattr(R, "_openrouter_call", lambda *a, **k: '```json\n{"fallback": 1}\n```')
    assert R._claude_json("return json", 90, "test") == {"fallback": 1}


def test_local_ollama_provider_never_falls_back_to_cloud(tmp_path, monkeypatch):
    R = H.load()
    routing = tmp_path / "model_routing.yaml"
    routing.write_text("version: 1\ndefault:\n  provider: ollama\n")
    monkeypatch.setenv("DATACORED_MODEL_ROUTING", str(routing))
    monkeypatch.setattr(R, "_openrouter_call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("cloud called")))
    monkeypatch.setattr(R, "_sdk_call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("cloud called")))
    assert R._claude_json("return json", 90, "test") is None


def test_malformed_routing_yaml_defaults_to_anthropic(tmp_path, monkeypatch):
    R = H.load()
    routing = tmp_path / "model_routing.yaml"
    routing.write_text(":::bad yaml\n")
    monkeypatch.setenv("DATACORED_MODEL_ROUTING", str(routing))
    assert R._routing_choice() == ("anthropic", None)
