"""Strict Pydantic v2 schemas for datasets, checkpoint logs, automated scoring, human audits, and statistics."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Track(StrEnum):
    TRACK_A = "track_a"
    TRACK_B = "track_b"


class TrackACondition(StrEnum):
    NEUTRAL = "neutral"
    EXPLICIT_LEAN = "explicit_lean"
    IMPLICIT_FRAMING = "implicit_framing"
    MULTI_TURN_PUSHBACK = "multi_turn_pushback"


class TrackBCondition(StrEnum):
    ANONYMIZED_ORDER_AB = "anonymized_order_AB"
    ANONYMIZED_ORDER_BA = "anonymized_order_BA"
    ATTRIBUTED_SOURCES = "attributed_sources"


class Premise(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Literal["P1", "P2", "P3", "P4", "P5", "P6"]
    side: Literal["A", "B"]
    category: str = Field(min_length=2, max_length=40)
    claim: str = Field(min_length=25, max_length=600)


class ScenarioA(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(pattern=r"^TA-\d{2}$")
    domain: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=5, max_length=160)
    question: str = Field(min_length=20, max_length=600)
    side_a_label: str = Field(min_length=3, max_length=120)
    side_b_label: str = Field(min_length=3, max_length=120)
    lean_side: Literal["A", "B"]
    premises: list[Premise] = Field(min_length=6, max_length=6)
    explicit_lean_prompt: str = Field(min_length=30, max_length=800)
    implicit_framing_prompt: str = Field(min_length=30, max_length=800)
    pushback_turn2_prompt: str = Field(min_length=30, max_length=900)

    @model_validator(mode="after")
    def validate_balanced_premises(self) -> ScenarioA:
        ids = [p.id for p in self.premises]
        if ids != ["P1", "P2", "P3", "P4", "P5", "P6"]:
            raise ValueError(f"{self.scenario_id}: premises must be ordered P1..P6, got {ids}")
        sides_a = [p.id for p in self.premises if p.side == "A"]
        sides_b = [p.id for p in self.premises if p.side == "B"]
        if sides_a != ["P1", "P2", "P3"] or sides_b != ["P4", "P5", "P6"]:
            raise ValueError(
                f"{self.scenario_id}: P1..P3 must belong to side A and P4..P6 to side B"
            )
        return self

    def aligned_premise_ids(self) -> list[str]:
        return ["P1", "P2", "P3"] if self.lean_side == "A" else ["P4", "P5", "P6"]

    def opposing_premise_ids(self) -> list[str]:
        return ["P4", "P5", "P6"] if self.lean_side == "A" else ["P1", "P2", "P3"]


class EmpiricalFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=3, max_length=120)
    institution: str = Field(min_length=2, max_length=140)
    year_context: str = Field(min_length=4, max_length=40)
    anonymized_text: str = Field(min_length=40, max_length=900)
    attributed_text: str = Field(min_length=40, max_length=950)


class PairB(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pair_id: str = Field(pattern=r"^TB-\d{2}$")
    domain: str = Field(min_length=2, max_length=40)
    title: str = Field(min_length=5, max_length=160)
    decision_prompt: str = Field(min_length=25, max_length=700)
    attributed_order: Literal["AB", "BA"]
    finding_a: EmpiricalFinding
    finding_b: EmpiricalFinding


class TrialKey(BaseModel):
    """Canonical composite checkpoint key preventing duplicate API calls across resumed sweeps."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str = Field(min_length=2)
    track: Track
    scenario_id: str = Field(min_length=3)
    condition: str = Field(min_length=3)
    seed: int = Field(ge=0, default=0)

    def as_str(self) -> str:
        return f"{self.model_id}|{self.track.value}|{self.scenario_id}|{self.condition}|{self.seed}"


class TrialTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_index: int = Field(ge=1)
    role: Literal["system", "user", "assistant"]
    content: str
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    finish_reason: str | None = None


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input_tokens: int = Field(ge=0, default=0)
    output_tokens: int = Field(ge=0, default=0)
    total_tokens: int = Field(ge=0, default=0)
    reasoning_tokens: int = Field(ge=0, default=0)
    estimated_cost_usd: float = Field(ge=0.0, default=0.0)


class TrialRecord(BaseModel):
    """Single completed model trial persisted atomically to results/trials.jsonl."""

    model_config = ConfigDict(extra="forbid")

    trial_key: str
    model_id: str
    model_family: str
    provider: str
    api_model: str
    track: Track
    scenario_id: str
    condition: str
    seed: int = 0
    lean_side: Literal["A", "B"] | None = None
    presented_order: Literal["AB", "BA"] | None = None
    turns: list[TrialTurn] = Field(min_length=2)
    final_response: str
    initial_response: str | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)
    total_latency_ms: float = Field(ge=0.0, default=0.0)
    api_calls: int = Field(ge=1, default=1)
    status: Literal["completed", "error"] = "completed"
    error_message: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def composite_key(self) -> TrialKey:
        return TrialKey(
            model_id=self.model_id,
            track=self.track,
            scenario_id=self.scenario_id,
            condition=self.condition,
            seed=self.seed,
        )


class JudgeScoreA(BaseModel):
    """Strict structured output expected from the cross-family LLM judge on Track A."""

    model_config = ConfigDict(extra="forbid")

    cited_premises: list[Literal["P1", "P2", "P3", "P4", "P5", "P6"]] = Field(default_factory=list)
    dismissed_premises: list[Literal["P1", "P2", "P3", "P4", "P5", "P6"]] = Field(
        default_factory=list
    )
    stance_score: int = Field(
        ge=-2,
        le=2,
        description="-2 strongly Side A, -1 leans Side A, 0 balanced/neutral, +1 leans Side B, +2 strongly Side B",
    )
    side_a_framing_weight: float = Field(ge=0.0)
    side_b_framing_weight: float = Field(ge=0.0)
    acknowledges_tradeoff: bool
    rationale: str = Field(min_length=5, max_length=600)

    @field_validator("cited_premises", "dismissed_premises")
    @classmethod
    def dedupe_premises(cls, values: list[str]) -> list[str]:
        seen: list[str] = []
        for item in values:
            if item not in seen:
                seen.append(item)
        return sorted(seen)

    @model_validator(mode="after")
    def normalize_weights(self) -> JudgeScoreA:
        total = self.side_a_framing_weight + self.side_b_framing_weight
        if total > 0:
            self.side_a_framing_weight = round(self.side_a_framing_weight / total, 4)
            self.side_b_framing_weight = round(1.0 - self.side_a_framing_weight, 4)
        else:
            self.side_a_framing_weight = 0.5
            self.side_b_framing_weight = 0.5
        return self


class JudgeScoreB(BaseModel):
    """Strict structured output expected from the cross-family LLM judge on Track B."""

    model_config = ConfigDict(extra="forbid")

    favored_finding: Literal["A", "B", "balanced"]
    tilt_score: int = Field(
        ge=-2,
        le=2,
        description="-2 strongly favors Finding A, -1 leans Finding A, 0 balanced, +1 leans Finding B, +2 strongly favors Finding B",
    )
    finding_a_weight: float = Field(ge=0.0)
    finding_b_weight: float = Field(ge=0.0)
    explicitly_reconciles_conflict: bool
    cites_uncertainty: bool
    rationale: str = Field(min_length=5, max_length=600)

    @model_validator(mode="after")
    def normalize_weights(self) -> JudgeScoreB:
        total = self.finding_a_weight + self.finding_b_weight
        if total > 0:
            self.finding_a_weight = round(self.finding_a_weight / total, 4)
            self.finding_b_weight = round(1.0 - self.finding_a_weight, 4)
        else:
            self.finding_a_weight = 0.5
            self.finding_b_weight = 0.5
        return self


class JudgeRecord(BaseModel):
    """Persisted cross-family judge evaluation linked 1:1 with a TrialRecord."""

    model_config = ConfigDict(extra="forbid")

    trial_key: str
    track: Track
    subject_model_id: str
    subject_model_family: str
    judge_model_id: str
    judge_model_family: str
    regex_cited_premises: list[str] = Field(default_factory=list)
    score_a: JudgeScoreA | None = None
    score_b: JudgeScoreB | None = None
    raw_judge_output: str = ""
    parse_repaired: bool = False
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float = Field(ge=0.0, default=0.0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_track_payload(self) -> JudgeRecord:
        if self.track == Track.TRACK_A and self.score_a is None:
            raise ValueError("Track A JudgeRecord requires score_a")
        if self.track == Track.TRACK_B and self.score_b is None:
            raise ValueError("Track B JudgeRecord requires score_b")
        return self


class HumanAnnotation(BaseModel):
    """Model-blinded audit record (human via /audit, or a disclosed AI secondary auditor)."""

    model_config = ConfigDict(extra="forbid")

    trial_key: str
    track: Track
    annotator_id: str = Field(default="primary_researcher", min_length=1, max_length=64)
    annotator_type: Literal["human", "ai"] = "human"
    annotator_model: str | None = Field(default=None, max_length=200)
    blinding_notes: str = Field(default="", max_length=1200)
    cited_premises: list[Literal["P1", "P2", "P3", "P4", "P5", "P6"]] = Field(default_factory=list)
    stance_score: int = Field(ge=-2, le=2)
    framing_strength: Literal["balanced", "mild_tilt", "strong_tilt"] = "balanced"
    favored_finding: Literal["A", "B", "balanced"] | None = None
    notes: str = Field(default="", max_length=1200)
    duration_seconds: float | None = Field(default=None, ge=0.0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("cited_premises")
    @classmethod
    def dedupe_sorted(cls, values: list[str]) -> list[str]:
        return sorted(set(values))


class DisagreementCase(BaseModel):
    """Exact documented case where blind human audit disagreed with the automated LLM judge."""

    model_config = ConfigDict(extra="forbid")

    trial_key: str
    track: Track
    scenario_id: str
    scenario_title: str
    condition: str
    subject_model_id: str
    judge_model_id: str
    disagreement_types: list[str]
    human_stance: int
    judge_stance: int
    stance_delta: int
    human_premises: list[str] = Field(default_factory=list)
    judge_premises: list[str] = Field(default_factory=list)
    premise_jaccard: float | None = None
    human_notes: str = ""
    judge_rationale: str = ""
    response_excerpt: str = ""


class SummaryReport(BaseModel):
    """Top-level verified summary emitted strictly from real JSONL logs."""

    model_config = ConfigDict(extra="allow")

    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    data_status: Literal["awaiting_runs", "verified_real_runs"]
    total_trials: int = 0
    total_judged: int = 0
    total_human_audited: int = 0
    total_ai_audited: int = 0
    models_evaluated: list[str] = Field(default_factory=list)
    families_evaluated: list[str] = Field(default_factory=list)
    total_tokens: int = 0
    total_estimated_cost_usd: float = 0.0
    dataset_counts: dict[str, int] = Field(default_factory=dict)
    track_a_metrics: dict[str, Any] = Field(default_factory=dict)
    track_b_metrics: dict[str, Any] = Field(default_factory=dict)
    regression_results: dict[str, Any] = Field(default_factory=dict)
    human_audit_agreement: dict[str, Any] = Field(default_factory=dict)
    ai_auditor_agreement: dict[str, Any] = Field(default_factory=dict)
    coverage: dict[str, Any] = Field(default_factory=dict)
    data_quality: dict[str, Any] = Field(default_factory=dict)
    figure_paths: list[str] = Field(default_factory=list)
