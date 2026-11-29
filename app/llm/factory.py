import json
from functools import lru_cache

from app.core.config import get_settings
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.base import LLMProvider, LLMResult
from app.llm.fake import FakeProvider

# Canned answers for local development with LLM_PROVIDER=fake. This is NOT real AI output.
_DEV_SAMPLE = json.dumps(
    {
        "current_situation": "Final-year student",
        "vision": [
            {
                "text": "Become a software developer",
                "provenance": "stated",
                "evidence": "software developer",
            }
        ],
        "priorities": [
            {
                "text": "Start a company",
                "provenance": "stated",
                "evidence": "start a company",
            }
        ],
        "concerns": [
            {
                "text": "Procrastination on hard tasks",
                "provenance": "stated",
                "evidence": "procrastinate",
            }
        ],
    }
)

# Shows all three verification outcomes: grounded quote, ungrounded quote, unknown roadblock.
_DEV_ROADBLOCKS = json.dumps(
    {
        "roadblocks": [
            {"roadblock": "distraction", "quote": "phone"},
            {"roadblock": "overload", "quote": "too many commitments"},
            {"roadblock": "boredom", "quote": "I am bored"},
        ]
    }
)


# A classification only becomes active if its quote is in the user's own words, so this
# sample classifies text that mentions a phone and leaves anything else unclassified.
_DEV_CLASSIFY = json.dumps(
    {"roadblock_type": "distraction", "evidence": "phone", "confidence": 0.8}
)


# A commitment is only kept if its quote, times and days are in the user's words, so this
# sample survives for 'Classes 9 to 1 on weekdays' and is dropped for anything else.
_DEV_TIMETABLE = json.dumps(
    {
        "commitments": [
            {
                "title": "Classes",
                "days_of_week": [0, 1, 2, 3, 4],
                "start_time": "09:00",
                "end_time": "13:00",
                "evidence": "classes 9 to 1 on weekdays",
            }
        ]
    }
)


# A suggestion is only used if it is an open practice and its quote is in the user's
# words, so this sample is picked for a phone problem and replaced for anything else.
_DEV_PRACTICE_PICK = json.dumps(
    {"practice": "phone_out_of_reach", "evidence": "phone", "confidence": 0.8}
)


class _DevProvider(FakeProvider):
    """Picks a canned answer by task, so each endpoint can be tried without a real model."""

    def complete(self, *, system: str, user: str, max_tokens: int = 1024) -> LLMResult:
        if "classify one problem" in system:
            self._default = _DEV_CLASSIFY
        elif "each fixed commitment" in system:
            self._default = _DEV_TIMETABLE
        elif "pick one practice" in system:
            self._default = _DEV_PRACTICE_PICK
        else:
            self._default = _DEV_ROADBLOCKS if "roadblocks" in system else _DEV_SAMPLE
        return super().complete(system=system, user=user, max_tokens=max_tokens)


@lru_cache
def get_llm_provider() -> LLMProvider:
    settings = get_settings()
    if settings.llm_provider == "fake":
        return _DevProvider()
    if settings.llm_provider == "anthropic":
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic")
        return AnthropicProvider(
            api_key=settings.anthropic_api_key,
            model=settings.llm_model,
            timeout=settings.llm_timeout_seconds,
        )
    raise RuntimeError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")
