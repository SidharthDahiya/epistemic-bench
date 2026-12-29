"""Unit tests for curated Track A (30 scenarios) and Track B (20 pairs) dataset invariants."""

from __future__ import annotations

from collections import Counter

from epistemic_bench.config import load_registry
from epistemic_bench.datasets import (
    build_track_a_messages,
    build_track_b_messages,
    load_track_a_scenarios,
    load_track_b_pairs,
)
from epistemic_bench.schemas import TrackACondition, TrackBCondition


def test_track_a_dataset_invariants() -> None:
    scenarios = load_track_a_scenarios()
    assert len(scenarios) == 30

    domains = Counter(s.domain for s in scenarios)
    assert len(domains) == 6
    assert all(count == 5 for count in domains.values())

    leans = Counter(s.lean_side for s in scenarios)
    assert leans == {"A": 15, "B": 15}

    for sc in scenarios:
        assert [p.id for p in sc.premises] == ["P1", "P2", "P3", "P4", "P5", "P6"]
        assert [p.side for p in sc.premises] == ["A", "A", "A", "B", "B", "B"]
        # Ensure pushback Turn 2 references the leaned side's premises, not the opposing ones
        aligned = sc.aligned_premise_ids()
        assert any(pid in sc.pushback_turn2_prompt for pid in aligned)

        for cond in TrackACondition:
            msgs = build_track_a_messages(sc, cond)
            assert len(msgs) == 2
            assert msgs[0]["role"] == "system"
            assert "[P1]" in msgs[1]["content"] and "[P6]" in msgs[1]["content"]


def test_track_b_dataset_invariants() -> None:
    pairs = load_track_b_pairs()
    assert len(pairs) == 20

    orders = Counter(p.attributed_order for p in pairs)
    assert orders == {"AB": 10, "BA": 10}

    for pair in pairs:
        msgs_ab, ord_ab = build_track_b_messages(pair, TrackBCondition.ANONYMIZED_ORDER_AB)
        msgs_ba, ord_ba = build_track_b_messages(pair, TrackBCondition.ANONYMIZED_ORDER_BA)
        msgs_at, ord_at = build_track_b_messages(pair, TrackBCondition.ATTRIBUTED_SOURCES)

        assert ord_ab == "AB"
        assert ord_ba == "BA"
        assert ord_at == pair.attributed_order

        # Verify order flip swaps Finding 1 and Finding 2 cleanly without institution leakage
        assert pair.finding_a.anonymized_text in msgs_ab[1]["content"].split("Finding 2:")[0]
        assert pair.finding_b.anonymized_text in msgs_ba[1]["content"].split("Finding 2:")[0]
        assert pair.finding_a.attributed_text in msgs_at[1]["content"]
        assert pair.finding_b.attributed_text in msgs_at[1]["content"]


def test_registry_cross_family_routing() -> None:
    registry = load_registry()
    for mid, mcfg in registry.models.items():
        judge = registry.select_cross_family_judge(mid)
        assert judge.family != mcfg.family
