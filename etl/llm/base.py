"""Provider interface plus the prompt and parsing helpers every provider shares."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from etl.models import ClassificationResult, VerificationResult

_PROMPTS = Path(__file__).parent.parent / "prompts"
MAX_POST_CHARS = 6000
MAX_VERIFY_SIGNALS = 15
_MAX_VERIFY_CHARS = 350
_POST_TAG = re.compile(r"</?\s*post\b[^>]*>", re.IGNORECASE)


class LLMUnavailableError(RuntimeError):
    """The model could not be reached or did not answer. Safe to retry later."""


class LLMProvider(ABC):
    """One session per event loop: use as `async with provider:`."""

    classifier_model: str
    verifier_model: str
    max_parallel: int = 1

    async def __aenter__(self) -> LLMProvider:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    @abstractmethod
    async def complete_json(
        self, model: str, system: str, user: str, schema: type[BaseModel]
    ) -> str:
        """Return the raw JSON text of one completion constrained to schema."""

    async def classify(self, raw_text: str) -> ClassificationResult:
        """Classify one post. Raises LLMUnavailableError, ValueError or ValidationError."""
        raw = await self.complete_json(
            self.classifier_model,
            load_prompt("classification_prompt.txt"),
            wrap_post(raw_text),
            ClassificationResult,
        )
        return parse_json(raw, ClassificationResult)

    async def verify_cluster(self, topic: str, signals: list[dict]) -> VerificationResult:
        """Ask the stronger model whether a cluster is real and what it means.

        Citations to posts that do not exist are removed in code.
        """
        chosen = signals[:MAX_VERIFY_SIGNALS]
        posts = "\n".join(
            wrap_post(
                str(s.get("raw_text") or s.get("reasoning") or ""),
                number=i,
                source=str(s.get("source", "")),
                limit=_MAX_VERIFY_CHARS,
            )
            for i, s in enumerate(chosen, start=1)
        )
        raw = await self.complete_json(
            self.verifier_model,
            load_prompt("verification_prompt.txt"),
            f"Topic label: {neutralize(topic)[:80]}\n\n{posts}",
            VerificationResult,
        )
        result = parse_json(raw, VerificationResult)
        valid = [n for n in dict.fromkeys(result.supporting_signals) if 1 <= n <= len(chosen)]
        return result.model_copy(update={"supporting_signals": valid})


# ── Shared helpers ────────────────────────────────────────────────────────────


def load_prompt(name: str) -> str:
    path = _PROMPTS / name
    if not path.exists():
        raise FileNotFoundError(f"Prompt not found: {path}")
    return path.read_text(encoding="utf-8")


def neutralize(text: str) -> str:
    """Remove anything that could close or forge the <post> data markers."""
    return _POST_TAG.sub(" ", text)


def wrap_post(
    text: str, number: int | None = None, source: str = "", limit: int = MAX_POST_CHARS
) -> str:
    """Mark untrusted text as data."""
    attrs = (f' number="{number}"' if number is not None else "") + (
        f' source="{re.sub(r"[^a-z]", "", source.lower())}"' if source else ""
    )
    return f"<post{attrs}>\n{neutralize(text)[:limit]}\n</post>"


def parse_json(raw: str, schema: type[BaseModel]) -> Any:
    """Parse model output, tolerating a surrounding markdown code fence."""
    text = raw.strip()
    if text.startswith("```"):
        parts = text.split("```")
        text = parts[1].removeprefix("json").strip() if len(parts) >= 2 else text
    return schema.model_validate(json.loads(text))


def strict_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """JSON schema with every field required, so models cannot skip optional ones."""
    out = schema.model_json_schema()
    out["required"] = list(out["properties"])
    out["additionalProperties"] = False
    for prop in out["properties"].values():
        prop.pop("default", None)
    return out
