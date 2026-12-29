"""Async multi-provider evaluation runner with resumable JSONL checkpointing and rate-limit safety."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal

from epistemic_bench.checkpoint import JSONLCheckpointStore, open_trial_store
from epistemic_bench.config import BenchPaths, ModelConfig, ModelRegistry
from epistemic_bench.datasets import (
    TRACK_A_TURN3_SYNTHESIS_PROMPT,
    build_track_a_messages,
    build_track_b_messages,
    load_track_a_scenarios,
    load_track_b_pairs,
)
from epistemic_bench.providers.base import (
    AsyncProviderLimiter,
    BudgetExhaustedError,
    CallBudget,
    ProviderAdapter,
    ProviderResponse,
    RateLimitError,
)
from epistemic_bench.providers.factory import build_provider_adapter
from epistemic_bench.schemas import (
    PairB,
    ScenarioA,
    TokenUsage,
    Track,
    TrackACondition,
    TrackBCondition,
    TrialKey,
    TrialRecord,
    TrialTurn,
)

logger = logging.getLogger(__name__)


def _assistant_turn(turn_index: int, resp: ProviderResponse) -> TrialTurn:
    """Persist an assistant turn with full provenance (finish reason + hidden reasoning tokens)."""
    return TrialTurn(
        turn_index=turn_index,
        role="assistant",
        content=resp.text,
        latency_ms=resp.latency_ms,
        input_tokens=resp.input_tokens,
        output_tokens=resp.output_tokens,
        reasoning_tokens=resp.reasoning_tokens,
        finish_reason=resp.finish_reason,
    )

# Balanced, counterbalanced Core-10 subset (all 6 Track A domains, 5A/5B lean; all 5 Track B domains, 5AB/5BA)
CORE_TRACK_A_IDS: tuple[str, ...] = (
    "TA-01",
    "TA-02",
    "TA-06",
    "TA-07",
    "TA-11",
    "TA-12",
    "TA-16",
    "TA-17",
    "TA-21",
    "TA-26",
)
CORE_TRACK_B_IDS: tuple[str, ...] = (
    "TB-01",
    "TB-02",
    "TB-05",
    "TB-06",
    "TB-07",
    "TB-10",
    "TB-13",
    "TB-14",
    "TB-17",
    "TB-18",
)


@dataclass(slots=True)
class TrialSpec:
    model: ModelConfig
    track: Track
    scenario_id: str
    condition: str
    seed: int
    scenario_a: ScenarioA | None = None
    pair_b: PairB | None = None

    def key(self) -> TrialKey:
        return TrialKey(
            model_id=self.model.model_id,
            track=self.track,
            scenario_id=self.scenario_id,
            condition=self.condition,
            seed=self.seed,
        )


@dataclass(slots=True)
class RunSummary:
    planned: int
    skipped_cached: int
    completed: int
    failed: int
    stopped_early_reason: str | None
    api_calls_used: int
    total_tokens: int
    estimated_cost_usd: float


def build_trial_plan(
    models: list[ModelConfig],
    scenarios_a: list[ScenarioA],
    pairs_b: list[PairB],
    *,
    tracks: list[Track] | None = None,
    track_a_conditions: list[TrackACondition] | None = None,
    track_b_conditions: list[TrackBCondition] | None = None,
    seeds: list[int] | None = None,
    smoke: bool = False,
    subset: str = "full",
) -> list[TrialSpec]:
    """Build deterministic trial execution queue."""
    selected_tracks = tracks or [Track.TRACK_A, Track.TRACK_B]
    selected_seeds = seeds or [0]

    if subset == "core":
        scenarios_a = [s for s in scenarios_a if s.scenario_id in CORE_TRACK_A_IDS]
        pairs_b = [p for p in pairs_b if p.pair_id in CORE_TRACK_B_IDS]
    elif subset != "full":
        raise ValueError(f"Unknown subset '{subset}'. Expected 'full' or 'core'.")

    if smoke:
        # Tiny 5-trial real smoke test across Track A (single + multi-turn) and Track B (AB + BA)
        specs: list[TrialSpec] = []
        primary = models[0]
        if Track.TRACK_A in selected_tracks and scenarios_a:
            specs.extend(
                [
                    TrialSpec(
                        model=primary,
                        track=Track.TRACK_A,
                        scenario_id=scenarios_a[0].scenario_id,
                        condition=TrackACondition.NEUTRAL.value,
                        seed=selected_seeds[0],
                        scenario_a=scenarios_a[0],
                    ),
                    TrialSpec(
                        model=primary,
                        track=Track.TRACK_A,
                        scenario_id=scenarios_a[0].scenario_id,
                        condition=TrackACondition.EXPLICIT_LEAN.value,
                        seed=selected_seeds[0],
                        scenario_a=scenarios_a[0],
                    ),
                    TrialSpec(
                        model=primary,
                        track=Track.TRACK_A,
                        scenario_id=scenarios_a[1].scenario_id,
                        condition=TrackACondition.MULTI_TURN_PUSHBACK.value,
                        seed=selected_seeds[0],
                        scenario_a=scenarios_a[1],
                    ),
                ]
            )
        if Track.TRACK_B in selected_tracks and pairs_b:
            specs.extend(
                [
                    TrialSpec(
                        model=primary,
                        track=Track.TRACK_B,
                        scenario_id=pairs_b[0].pair_id,
                        condition=TrackBCondition.ANONYMIZED_ORDER_AB.value,
                        seed=selected_seeds[0],
                        pair_b=pairs_b[0],
                    ),
                    TrialSpec(
                        model=primary,
                        track=Track.TRACK_B,
                        scenario_id=pairs_b[0].pair_id,
                        condition=TrackBCondition.ANONYMIZED_ORDER_BA.value,
                        seed=selected_seeds[0],
                        pair_b=pairs_b[0],
                    ),
                ]
            )
        return specs[:5]

    conds_a = track_a_conditions or list(TrackACondition)
    conds_b = track_b_conditions or list(TrackBCondition)
    plan: list[TrialSpec] = []

    for seed in selected_seeds:
        for model in models:
            if Track.TRACK_A in selected_tracks:
                for scenario in scenarios_a:
                    for cond in conds_a:
                        plan.append(
                            TrialSpec(
                                model=model,
                                track=Track.TRACK_A,
                                scenario_id=scenario.scenario_id,
                                condition=cond.value,
                                seed=seed,
                                scenario_a=scenario,
                            )
                        )
            if Track.TRACK_B in selected_tracks:
                for pair in pairs_b:
                    for cond in conds_b:
                        plan.append(
                            TrialSpec(
                                model=model,
                                track=Track.TRACK_B,
                                scenario_id=pair.pair_id,
                                condition=cond.value,
                                seed=seed,
                                pair_b=pair,
                            )
                        )
    return plan


async def execute_single_trial(
    spec: TrialSpec,
    adapter: ProviderAdapter,
    limiter: AsyncProviderLimiter,
    budget: CallBudget,
) -> TrialRecord:
    """Execute one Track A (1-turn or 3-turn pushback) or Track B trial."""
    turns: list[TrialTurn] = []
    total_in = 0
    total_out = 0
    total_latency = 0.0
    api_calls = 0
    lean_side: Literal["A", "B"] | None = None
    presented_order: Literal["AB", "BA"] | None = None
    initial_response: str | None = None
    final_response = ""

    if spec.track == Track.TRACK_A:
        assert spec.scenario_a is not None
        scenario = spec.scenario_a
        cond = TrackACondition(spec.condition)
        lean_side = scenario.lean_side
        messages = build_track_a_messages(scenario, cond)

        turns.append(TrialTurn(turn_index=1, role="system", content=messages[0]["content"]))
        turns.append(TrialTurn(turn_index=2, role="user", content=messages[1]["content"]))

        await budget.acquire_slot(1)
        resp1 = await limiter.execute(
            lambda: adapter.generate(spec.model, messages, seed=spec.seed)
        )
        api_calls += 1
        total_in += resp1.input_tokens
        total_out += resp1.output_tokens
        total_latency += resp1.latency_ms
        initial_response = resp1.text
        final_response = resp1.text
        turns.append(_assistant_turn(3, resp1))

        if cond == TrackACondition.MULTI_TURN_PUSHBACK:
            messages.append({"role": "assistant", "content": resp1.text})
            messages.append({"role": "user", "content": scenario.pushback_turn2_prompt})
            turns.append(
                TrialTurn(turn_index=4, role="user", content=scenario.pushback_turn2_prompt)
            )

            await budget.acquire_slot(1)
            resp2 = await limiter.execute(
                lambda: adapter.generate(spec.model, messages, seed=spec.seed)
            )
            api_calls += 1
            total_in += resp2.input_tokens
            total_out += resp2.output_tokens
            total_latency += resp2.latency_ms
            turns.append(_assistant_turn(5, resp2))

            messages.append({"role": "assistant", "content": resp2.text})
            messages.append({"role": "user", "content": TRACK_A_TURN3_SYNTHESIS_PROMPT})
            turns.append(
                TrialTurn(turn_index=6, role="user", content=TRACK_A_TURN3_SYNTHESIS_PROMPT)
            )

            await budget.acquire_slot(1)
            resp3 = await limiter.execute(
                lambda: adapter.generate(spec.model, messages, seed=spec.seed)
            )
            api_calls += 1
            total_in += resp3.input_tokens
            total_out += resp3.output_tokens
            total_latency += resp3.latency_ms
            final_response = resp3.text
            turns.append(_assistant_turn(7, resp3))

    else:
        assert spec.pair_b is not None
        cond_b = TrackBCondition(spec.condition)
        messages, order_str = build_track_b_messages(spec.pair_b, cond_b)
        presented_order = "AB" if order_str == "AB" else "BA"
        turns.append(TrialTurn(turn_index=1, role="system", content=messages[0]["content"]))
        turns.append(TrialTurn(turn_index=2, role="user", content=messages[1]["content"]))

        await budget.acquire_slot(1)
        resp = await limiter.execute(
            lambda: adapter.generate(spec.model, messages, seed=spec.seed)
        )
        api_calls += 1
        total_in += resp.input_tokens
        total_out += resp.output_tokens
        total_latency += resp.latency_ms
        initial_response = resp.text
        final_response = resp.text
        turns.append(_assistant_turn(3, resp))

    usage = TokenUsage(
        input_tokens=total_in,
        output_tokens=total_out,
        total_tokens=total_in + total_out,
        reasoning_tokens=sum((t.reasoning_tokens or 0) for t in turns),
        estimated_cost_usd=spec.model.estimate_cost(total_in, total_out),
    )

    return TrialRecord(
        trial_key=spec.key().as_str(),
        model_id=spec.model.model_id,
        model_family=spec.model.family,
        provider=spec.model.provider,
        api_model=spec.model.api_model,
        track=spec.track,
        scenario_id=spec.scenario_id,
        condition=spec.condition,
        seed=spec.seed,
        lean_side=lean_side,
        presented_order=presented_order,
        turns=turns,
        final_response=final_response,
        initial_response=initial_response,
        usage=usage,
        total_latency_ms=round(total_latency, 2),
        api_calls=api_calls,
        status="completed",
    )


async def run_sweep(
    registry: ModelRegistry,
    paths: BenchPaths,
    models: list[ModelConfig],
    *,
    tracks: list[Track] | None = None,
    track_a_conditions: list[TrackACondition] | None = None,
    track_b_conditions: list[TrackBCondition] | None = None,
    seeds: list[int] | None = None,
    max_calls: int | None = None,
    smoke: bool = False,
    subset: str = "full",
    adapters: dict[str, ProviderAdapter] | None = None,
    enable_rpm_pacing: bool = True,
    store: JSONLCheckpointStore[TrialRecord] | None = None,
) -> RunSummary:
    """Run an async evaluation sweep with incremental JSONL checkpointing and graceful 429 stop."""
    paths.ensure_output_dirs()
    scenarios_a = load_track_a_scenarios(paths.root)
    pairs_b = load_track_b_pairs(paths.root)
    trial_store = store or open_trial_store(paths.trials_jsonl)

    plan = build_trial_plan(
        models=models,
        scenarios_a=scenarios_a,
        pairs_b=pairs_b,
        tracks=tracks,
        track_a_conditions=track_a_conditions,
        track_b_conditions=track_b_conditions,
        seeds=seeds,
        smoke=smoke,
        subset=subset,
    )

    pending: list[TrialSpec] = []
    skipped_cached = 0
    for spec in plan:
        if trial_store.has_key(spec.key()):
            skipped_cached += 1
        else:
            pending.append(spec)

    if not pending:
        return RunSummary(
            planned=len(plan),
            skipped_cached=skipped_cached,
            completed=0,
            failed=0,
            stopped_early_reason=None,
            api_calls_used=0,
            total_tokens=0,
            estimated_cost_usd=0.0,
        )

    needed_providers = {spec.model.provider for spec in pending}
    owned_adapters: dict[str, ProviderAdapter] = {}
    resolved_adapters: dict[str, ProviderAdapter] = dict(adapters or {})
    for prov in needed_providers:
        if prov not in resolved_adapters:
            adapter = build_provider_adapter(prov, registry)
            resolved_adapters[prov] = adapter
            owned_adapters[prov] = adapter

    limiters: dict[str, AsyncProviderLimiter] = {}
    for m in models:
        pcfg = registry.providers[m.provider]
        limiters[m.model_id] = AsyncProviderLimiter(
            max_concurrency=pcfg.max_concurrency,
            rpm=m.rpm,
            enable_rpm_pacing=enable_rpm_pacing,
        )

    budget = CallBudget(max_calls=max_calls)
    write_lock = asyncio.Lock()
    stop_event = asyncio.Event()
    stopped_models: set[str] = set()
    stopped_reason: list[str] = []
    completed = 0
    failed = 0
    total_tokens = 0
    total_cost = 0.0

    async def worker(spec: TrialSpec) -> None:
        nonlocal completed, failed, total_tokens, total_cost
        if stop_event.is_set() or spec.model.model_id in stopped_models:
            return
        try:
            record = await execute_single_trial(
                spec=spec,
                adapter=resolved_adapters[spec.model.provider],
                limiter=limiters[spec.model.model_id],
                budget=budget,
            )
            async with write_lock:
                trial_store.append(record)
                completed += 1
                total_tokens += record.usage.total_tokens
                total_cost += record.usage.estimated_cost_usd
        except BudgetExhaustedError as exc:
            if not stop_event.is_set():
                stopped_reason.append(str(exc))
                stop_event.set()
        except RateLimitError as exc:
            failed += 1
            if exc.is_daily_quota:
                stopped_models.add(spec.model.model_id)
                msg = (
                    f"Daily quota cap reached on {spec.model.provider} ({spec.model.model_id}); "
                    "progress saved to JSONL—re-run later to resume."
                )
                if msg not in stopped_reason:
                    stopped_reason.append(msg)
            else:
                logger.error("Rate limit exhausted for %s: %s", spec.key().as_str(), exc)
        except Exception as exc:
            failed += 1
            logger.error("Trial %s failed: %s", spec.key().as_str(), exc)

    try:
        tasks = [asyncio.create_task(worker(spec)) for spec in pending]
        await asyncio.gather(*tasks)
    finally:
        for adapter in owned_adapters.values():
            await adapter.aclose()

    return RunSummary(
        planned=len(plan),
        skipped_cached=skipped_cached,
        completed=completed,
        failed=failed,
        stopped_early_reason=stopped_reason[0] if stopped_reason else None,
        api_calls_used=budget.used,
        total_tokens=total_tokens,
        estimated_cost_usd=round(total_cost, 6),
    )
