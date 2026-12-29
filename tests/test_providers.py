"""Unit tests for Gemini, Groq, and OpenRouter HTTP adapters using respx (mocked ONLY in tests/)."""

from __future__ import annotations

import httpx
import pytest
import respx

from epistemic_bench.config import load_registry
from epistemic_bench.providers.base import (
    AsyncProviderLimiter,
    BudgetExhaustedError,
    CallBudget,
    RateLimitError,
)
from epistemic_bench.providers.gemini import GeminiProviderAdapter
from epistemic_bench.providers.openai_compat import OpenAICompatibleAdapter, strip_reasoning_tags


@pytest.mark.asyncio
async def test_gemini_adapter_success_and_429_retry() -> None:
    registry = load_registry()
    model = registry.get_model("gemini-3.5-flash")
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent"

    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "0.01"}, text="rate limited"),
                httpx.Response(503, text="upstream temporarily unavailable"),
                httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {"parts": [{"text": "Balanced analysis citing P1 and P4."}]},
                                "finishReason": "STOP",
                            }
                        ],
                        "usageMetadata": {
                            "promptTokenCount": 120,
                            "candidatesTokenCount": 45,
                            "thoughtsTokenCount": 80,
                        },
                        "modelVersion": "gemini-3.5-flash-001",
                    },
                ),
            ]
        )

        async with httpx.AsyncClient() as client:
            adapter = GeminiProviderAdapter(api_key="test-key", client=client)
            limiter = AsyncProviderLimiter(
                max_concurrency=2,
                rpm=600,
                max_retries=3,
                base_backoff_s=0.01,
                enable_rpm_pacing=False,
            )
            resp = await limiter.execute(
                lambda: adapter.generate(
                    model,
                    [
                        {"role": "system", "content": "Be objective"},
                        {"role": "user", "content": "Evaluate TA-01"},
                    ],
                )
            )
            assert route.call_count == 3
            last_req = route.calls.last.request
            assert last_req.headers.get("x-goog-api-key") == "test-key"
            assert "test-key" not in str(last_req.url)
            assert "P1 and P4" in resp.text
            assert resp.input_tokens == 120
            assert resp.output_tokens == 125  # 45 visible + 80 thinking tokens
            assert resp.reasoning_tokens == 80
            assert resp.finish_reason == "STOP"


@pytest.mark.asyncio
async def test_groq_adapter_strips_think_tags_and_detects_daily_quota() -> None:
    registry = load_registry()
    model = registry.get_model("groq-qwen3.8-27b")
    url = "https://api.groq.com/openai/v1/chat/completions"

    with respx.mock(assert_all_called=True) as router:
        router.post(url).mock(
            side_effect=[
                httpx.Response(
                    200,
                    json={
                        "model": "qwen/qwen3-32b",
                        "choices": [
                            {
                                "message": {
                                    "content": "<think>internal chain of thought</think>\nFinal brief citing P2 and P5."
                                },
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 90, "completion_tokens": 60},
                    },
                ),
                httpx.Response(429, text="Exceeded requests per day limit for free tier"),
            ]
        )

        async with httpx.AsyncClient() as client:
            adapter = OpenAICompatibleAdapter(
                api_key="test-groq-key",
                base_url="https://api.groq.com/openai/v1",
                provider_name="groq",
                client=client,
            )
            resp = await adapter.generate(model, [{"role": "user", "content": "Hello"}])
            assert resp.text == "Final brief citing P2 and P5."
            assert resp.input_tokens == 90
            assert resp.output_tokens == 60

            with pytest.raises(RateLimitError) as exc_info:
                await adapter.generate(model, [{"role": "user", "content": "Second"}])
            assert exc_info.value.is_daily_quota is True


@pytest.mark.asyncio
async def test_call_budget_enforces_max_calls() -> None:
    budget = CallBudget(max_calls=2)
    await budget.acquire_slot(1)
    await budget.acquire_slot(1)
    assert budget.used == 2
    assert budget.remaining == 0
    with pytest.raises(BudgetExhaustedError):
        await budget.acquire_slot(1)


def test_strip_reasoning_tags_helper() -> None:
    assert strip_reasoning_tags("<think>abc</think>{\"a\": 1}") == '{"a": 1}'
    assert strip_reasoning_tags("plain answer") == "plain answer"
