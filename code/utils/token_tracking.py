"""Token and cost tracking for the run that generates ``output.csv``."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .. import config

# Published list-price estimates (USD per 1M tokens) used only when a provider
# does not return pricing with the response; figures are labelled as estimates.
_ESTIMATED_PRICE_PER_MTOK = {"gemini-2.5-flash": {"input": 0.30, "output": 2.50}}


@dataclass
class CallUsage:
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None


@dataclass
class UsageReport:
    provider_counts: dict[str, int] = field(default_factory=dict)
    model_call_counts: dict[str, int] = field(default_factory=dict)
    input_tokens_by_model: dict[str, int] = field(default_factory=dict)
    output_tokens_by_model: dict[str, int] = field(default_factory=dict)
    calls: list[CallUsage] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    retries: int = 0
    cache_hits: int = 0
    scored_requests: int = 0
    deterministic_requests: int = 0

    def record_call(self, provider: str, model: str, input_tokens: int | None,
                    output_tokens: int | None) -> None:
        self.calls.append(CallUsage(provider, model, input_tokens, output_tokens))
        self.provider_counts[provider] = self.provider_counts.get(provider, 0) + 1
        self.model_call_counts[model] = self.model_call_counts.get(model, 0) + 1
        if input_tokens is not None:
            self.input_tokens_by_model[model] = self.input_tokens_by_model.get(model, 0) + int(input_tokens)
        if output_tokens is not None:
            self.output_tokens_by_model[model] = self.output_tokens_by_model.get(model, 0) + int(output_tokens)

    def record_failure(self, error: str) -> None:
        self.failures.append(error)

    def record_retry(self) -> None:
        self.retries += 1

    def record_deterministic_case(self) -> None:
        self.deterministic_requests += 1

    def summary(self) -> dict:
        total_input = sum(self.input_tokens_by_model.values())
        total_output = sum(self.output_tokens_by_model.values())
        estimated_cost = 0.0
        for model, tokens in self.input_tokens_by_model.items():
            price = _ESTIMATED_PRICE_PER_MTOK.get(model, {}).get("input", 0.0)
            estimated_cost += tokens / 1_000_000 * price
        for model, tokens in self.output_tokens_by_model.items():
            price = _ESTIMATED_PRICE_PER_MTOK.get(model, {}).get("output", 0.0)
            estimated_cost += tokens / 1_000_000 * price
        requests = max(self.scored_requests, 1)
        return {
            "providers": dict(self.provider_counts),
            "model_call_counts": dict(self.model_call_counts),
            "input_tokens_by_model": dict(self.input_tokens_by_model),
            "output_tokens_by_model": dict(self.output_tokens_by_model),
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "total_tokens": total_input + total_output,
            "average_tokens_per_request": round((total_input + total_output) / requests, 2),
            "estimated_total_cost_usd": round(estimated_cost, 4),
            "estimated_cost_per_request_usd": round(estimated_cost / requests, 4),
            "model_failures": len(self.failures),
            "model_retries": self.retries,
            "cache_hits": self.cache_hits,
            "scored_requests": self.scored_requests,
            "deterministic_requests": self.deterministic_requests,
        }

    def save(self, path: Path | None = None) -> None:
        path = path or config.USAGE_JSON
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: Path | None = None) -> "UsageReport":
        path = path or config.USAGE_JSON
        if not path.exists():
            return cls()
        payload = json.loads(path.read_text(encoding="utf-8"))
        report = cls()
        for key, value in payload.items():
            if key == "calls":
                report.calls = [CallUsage(**c) for c in value]
            else:
                setattr(report, key, value)
        return report
