import importlib.util
import json
import os
import subprocess
import sys

import pytest

from quotaweave.domain.evidence import AssessmentState
from quotaweave.integrations.litellm import LiteLLMQuotaWeavePlugin
from quotaweave.routing import RouteCandidate

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("litellm") is None,
    reason="install the optional litellm extra to run adapter integration tests",
)


def candidate(model_id, state, **kwargs):
    return RouteCandidate(model_id, "openai", model_id, state, **kwargs)


def make_context(candidate_models, monkeypatch):
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "true")
    from litellm.types.router import RoutingContext

    return RoutingContext(
        raw_messages=[],
        structured_messages=[],
        candidate_models=candidate_models,
        metadata={},
        signals={},
    )


@pytest.mark.asyncio
async def test_litellm_context_filters_exhausted_and_preserves_native_pool(monkeypatch):
    plugin = LiteLLMQuotaWeavePlugin(
        {
            "openai/a": candidate(
                "openai-a",
                AssessmentState.AVAILABLE,
                evidence_id="evidence-a",
                scope_id="project:alpha",
                freshness="fresh",
            ),
            "openai/b": candidate("openai-b", AssessmentState.EXHAUSTED),
        }
    )
    original = ["openai/a", "openai/b", "anthropic/c"]
    context = make_context(original, monkeypatch)
    result = await plugin.run(context)
    assert result is context
    assert context.candidate_models == ["openai/a", "anthropic/c"]
    signal = context.signals["quotaweave"]
    assert signal["status"] == "applied"
    assert signal["excluded_candidate_ids"] == ["openai/b"]
    assert signal["unmapped_candidate_ids"] == ["anthropic/c"]
    evaluated = signal["evaluations"][0]
    assert evaluated["evidence_id"] == "evidence-a"
    assert evaluated["scope_id"] == "project:alpha"
    assert evaluated["freshness"] == "fresh"
    assert "secret" not in repr(signal).casefold()


@pytest.mark.asyncio
async def test_native_cooldown_and_new_deployment_handling_are_preserved(monkeypatch):
    plugin = LiteLLMQuotaWeavePlugin({"openai/a": candidate("a", AssessmentState.AVAILABLE)})
    context = make_context(["openai/a", "openai/new-deployment"], monkeypatch)
    await plugin.run(context)
    assert context.candidate_models == ["openai/a", "openai/new-deployment"]
    assert context.signals["quotaweave"]["unmapped_candidate_ids"] == ["openai/new-deployment"]
    native_cooldown = {"openai/a"}
    native_healthy_pool = [
        item for item in context.candidate_models if item not in native_cooldown
    ]
    assert native_healthy_pool == ["openai/new-deployment"]


@pytest.mark.asyncio
async def test_invalid_platform_candidate_fails_open_without_echoing_input(monkeypatch):
    plugin = LiteLLMQuotaWeavePlugin({})
    context = make_context([""], monkeypatch)
    await plugin.run(context)
    assert context.candidate_models == [""]
    assert context.signals["quotaweave"] == {
        "version": 1,
        "status": "not_applied",
        "reason": "candidate data failed validation; native selection preserved",
    }


@pytest.mark.asyncio
async def test_empty_and_all_exhausted_pools_preserve_native_fallback(monkeypatch):
    plugin = LiteLLMQuotaWeavePlugin(
        {
            "openai/a": candidate("a", AssessmentState.EXHAUSTED),
            "openai/b": candidate("b", AssessmentState.EXHAUSTED),
        }
    )
    empty = make_context([], monkeypatch)
    await plugin.run(empty)
    assert empty.candidate_models == []
    assert empty.signals["quotaweave"]["status"] == "applied"

    all_exhausted = make_context(["openai/a", "openai/b"], monkeypatch)
    await plugin.run(all_exhausted)
    assert all_exhausted.candidate_models == ["openai/a", "openai/b"]
    assert all_exhausted.signals["quotaweave"]["status"] == "fail_open"


@pytest.mark.asyncio
async def test_unknown_stale_and_failed_checks_are_not_hard_filtered(monkeypatch):
    plugin = LiteLLMQuotaWeavePlugin(
        {
            "openai/unknown": candidate("unknown", AssessmentState.UNKNOWN),
            "openai/stale": candidate("stale", AssessmentState.STALE),
            "openai/auth": candidate("auth", AssessmentState.AUTH_FAILURE),
        }
    )
    context = make_context(["openai/unknown", "openai/stale", "openai/auth"], monkeypatch)
    await plugin.run(context)
    assert context.candidate_models == ["openai/unknown", "openai/stale", "openai/auth"]


def test_invalid_candidate_mapping_fails_during_plugin_construction():
    with pytest.raises(ValueError, match="cannot be empty"):
        LiteLLMQuotaWeavePlugin({" ": candidate("x", AssessmentState.AVAILABLE)})


def test_litellm_router_accepts_quotaweave_plugin_instance(monkeypatch):
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "true")
    program = (
        "import os; from litellm import Router; "
        "from quotaweave.integrations.litellm import LiteLLMQuotaWeavePlugin; "
        "Router(model_list=[], plugins=[LiteLLMQuotaWeavePlugin({})]); "
        "print('router-plugin-ok', flush=True); os._exit(0)"
    )
    result = subprocess.run(
        [sys.executable, "-c", program],
        check=False,
        capture_output=True,
        text=True,
        timeout=45,
        env=os.environ.copy(),
    )
    assert result.returncode == 0
    assert result.stdout.strip() == "router-plugin-ok"


@pytest.mark.asyncio
async def test_request_and_auth_data_are_not_copied_to_routing_signals(monkeypatch):
    plugin = LiteLLMQuotaWeavePlugin(
        {"openai/a": candidate("a", AssessmentState.AVAILABLE)}
    )
    context = make_context(["openai/a"], monkeypatch)
    context.raw_messages = [{"content": "dummy-prompt-marker"}]
    context.metadata = {"authorization": "dummy-auth-marker"}
    await plugin.run(context)
    encoded = json.dumps(context.signals["quotaweave"], sort_keys=True)
    assert "dummy-prompt-marker" not in encoded
    assert "dummy-auth-marker" not in encoded
