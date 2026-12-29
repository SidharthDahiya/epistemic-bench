"""Configuration, path management, and model registry loading."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    base_url: str
    env_var: str
    max_concurrency: int = Field(ge=1, default=2)
    default_rpm: int = Field(ge=1, default=8)
    default_rpd: int = Field(ge=1, default=100)


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str
    display_name: str
    provider: Literal["gemini", "groq", "openrouter"]
    api_model: str
    inspect_model: str
    family: str
    tier: Literal["free", "paid"] = "free"
    rpm: int = Field(ge=1, default=8)
    rpd: int = Field(ge=1, default=100)
    input_cost_per_mtok: float = Field(ge=0.0, default=0.0)
    output_cost_per_mtok: float = Field(ge=0.0, default=0.0)
    temperature: float = Field(ge=0.0, le=2.0, default=0.2)
    max_tokens: int = Field(ge=64, default=1024)
    supports_json_mode: bool = True

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return round(
            (input_tokens / 1_000_000.0) * self.input_cost_per_mtok
            + (output_tokens / 1_000_000.0) * self.output_cost_per_mtok,
            6,
        )


class ModelRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers: dict[str, ProviderConfig]
    profiles: dict[str, list[str]]
    models: dict[str, ModelConfig]
    judge_routing: dict[str, list[str]]

    def get_model(self, model_id: str) -> ModelConfig:
        if model_id not in self.models:
            available = ", ".join(sorted(self.models))
            raise KeyError(f"Unknown model_id '{model_id}'. Available: {available}")
        return self.models[model_id]

    def resolve_models(
        self, model_ids: list[str] | None = None, profile: str | None = None
    ) -> list[ModelConfig]:
        if model_ids:
            return [self.get_model(m.strip()) for m in model_ids if m.strip()]
        chosen_profile = profile or "free"
        if chosen_profile not in self.profiles:
            available = ", ".join(sorted(self.profiles))
            raise KeyError(f"Unknown profile '{chosen_profile}'. Available: {available}")
        return [self.get_model(m) for m in self.profiles[chosen_profile]]

    def select_cross_family_judge(
        self,
        subject_model_id: str,
        preferred_judge_id: str | None = None,
        allow_same_family: bool = False,
        available_providers: set[str] | None = None,
    ) -> ModelConfig:
        """Select a judge model strictly from a different model family than the subject model."""
        subject = self.get_model(subject_model_id)

        if preferred_judge_id:
            judge = self.get_model(preferred_judge_id)
            if judge.family == subject.family and not allow_same_family:
                raise ValueError(
                    f"Cross-family judge violation: judge '{judge.model_id}' ({judge.family}) "
                    f"shares family with subject '{subject.model_id}' ({subject.family}). "
                    "Pass allow_same_family=True only for explicit ablation studies."
                )
            return judge

        candidates = list(self.judge_routing.get(subject.family, []))
        for model_id, cfg in self.models.items():
            if cfg.family != subject.family and model_id not in candidates:
                candidates.append(model_id)

        for cand_id in candidates:
            cand = self.models.get(cand_id)
            if cand is None or cand.family == subject.family:
                continue
            if available_providers is not None and cand.provider not in available_providers:
                continue
            return cand

        if allow_same_family:
            return subject

        raise RuntimeError(
            f"No configured cross-family judge available for '{subject.model_id}' "
            f"(family={subject.family}). Configure at least two distinct provider families "
            "(e.g., GEMINI_API_KEY + GROQ_API_KEY)."
        )


class BenchPaths(BaseModel):
    model_config = ConfigDict(extra="forbid")

    root: Path
    data_dir: Path
    configs_dir: Path
    results_dir: Path
    artifacts_dir: Path
    figures_dir: Path
    exports_dir: Path
    report_dir: Path
    trials_jsonl: Path
    judge_jsonl: Path
    judge_turn1_jsonl: Path
    judge_turn2_jsonl: Path
    judge_bridge_jsonl: Path
    human_audit_jsonl: Path
    ai_audit_jsonl: Path

    @classmethod
    def from_root(cls, root: Path | None = None) -> BenchPaths:
        resolved = (root or find_project_root()).resolve()
        results_dir = Path(os.getenv("EPISTEMIC_BENCH_RESULTS_DIR", str(resolved / "results")))
        if not results_dir.is_absolute():
            results_dir = (resolved / results_dir).resolve()
        artifacts_dir = Path(
            os.getenv("EPISTEMIC_BENCH_ARTIFACTS_DIR", str(resolved / "artifacts"))
        )
        if not artifacts_dir.is_absolute():
            artifacts_dir = (resolved / artifacts_dir).resolve()
        return cls(
            root=resolved,
            data_dir=resolved / "data",
            configs_dir=resolved / "configs",
            results_dir=results_dir,
            artifacts_dir=artifacts_dir,
            figures_dir=artifacts_dir / "figures",
            exports_dir=resolved / "exports" / "hf_dataset",
            report_dir=resolved / "report",
            trials_jsonl=results_dir / "trials.jsonl",
            judge_jsonl=results_dir / "judge_scores.jsonl",
            judge_turn1_jsonl=results_dir / "judge_scores_pushback_turn1.jsonl",
            judge_turn2_jsonl=results_dir / "judge_scores_pushback_turn2.jsonl",
            judge_bridge_jsonl=results_dir / "judge_scores_bridge.jsonl",
            human_audit_jsonl=results_dir / "human_audits.jsonl",
            ai_audit_jsonl=results_dir / "ai_calibration_audits.jsonl",
        )

    def ensure_output_dirs(self) -> None:
        for path in (
            self.results_dir,
            self.artifacts_dir,
            self.figures_dir,
            self.exports_dir,
            self.report_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


def find_project_root() -> Path:
    """Locate repository root via environment override, cwd, or package parent."""
    env_root = os.getenv("EPISTEMIC_BENCH_ROOT")
    if env_root:
        return Path(env_root).resolve()

    cwd = Path.cwd().resolve()
    for candidate in [cwd, *cwd.parents]:
        if (candidate / "configs" / "models.yaml").exists() and (candidate / "data").exists():
            return candidate

    pkg_root = Path(__file__).resolve().parents[2]
    if (pkg_root / "configs" / "models.yaml").exists():
        return pkg_root

    return cwd


def load_env(root: Path | None = None) -> None:
    resolved = root or find_project_root()
    env_file = resolved / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)


def load_registry(root: Path | None = None) -> ModelRegistry:
    resolved = root or find_project_root()
    cfg_path = resolved / "configs" / "models.yaml"
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    providers = {
        name: ProviderConfig(name=name, **pdata) for name, pdata in raw["providers"].items()
    }
    models = {mid: ModelConfig(model_id=mid, **mdata) for mid, mdata in raw["models"].items()}
    return ModelRegistry(
        providers=providers,
        profiles=raw["profiles"],
        models=models,
        judge_routing=raw.get("judge_routing", {}),
    )


def configured_providers(registry: ModelRegistry) -> set[str]:
    """Return provider names whose API key env var is currently set and non-empty."""
    present: set[str] = set()
    for name, pcfg in registry.providers.items():
        if os.getenv(pcfg.env_var, "").strip():
            present.add(name)
    return present
