"""Decision outcomes shared below the provider client: the safe error and the admission heuristic."""

from __future__ import annotations

import re

from .routing_tables import (
    DECISION_ACT_NOW_CHOICES, DECISION_MIN_CHOICE_PROBABILITY, DECISION_SUMMARY_COMPONENTS,
    DECISION_THRESHOLD_MAX, DECISION_THRESHOLD_MIN, DECISION_MODEL_THRESHOLDS,
)


def bounded_threshold(value: object) -> float:
    """A stored decision bar as a float, or the default for anything unset, non-numeric or out of bounds."""
    if (isinstance(value, (int, float)) and not isinstance(value, bool)
            and DECISION_THRESHOLD_MIN <= value <= DECISION_THRESHOLD_MAX):
        return float(value)
    return DECISION_MIN_CHOICE_PROBABILITY


def model_threshold(model: object) -> float | None:
    """The measured default bar for a decision model on any provider, or None for an unmeasured one.

    The name is compared without its vendor path and tag: `google/gemini-decision-2`, `clef:latest`
    and `perplexity/pplx-decider-v1.3:free` name the measured models.
    """
    name = decision_model_name(model)
    return DECISION_MODEL_THRESHOLDS.get(name) if name else None


def decision_model_name(model: object) -> str | None:
    """A decision model's name on any provider: no vendor path, tag or OpenRouter date, lower case.

    `google/gemini-decision-2-20261215`, `perplexity-ai/pplx-decider-v1.3` and `clef:latest` name
    `gemini-decision-2`, `pplx-decider-v1.3` and `clef`.
    """
    if not isinstance(model, str) or not model:
        return None
    return re.sub(r"-\d{8}$", "", model.rsplit("/", 1)[-1].split(":", 1)[0].lower()) or None


def choice_threshold(answer: dict) -> float:
    """The bar an answer must reach: its account's, within bounds, else the default."""
    return bounded_threshold(answer.get("min_probability"))


class DecisionError(ValueError):
    """A safe classification, never a raw provider body or transport exception."""


def confident_choice(answer: dict) -> bool:
    """A conservative admission heuristic; provider probabilities are not accuracy."""
    if "_components" in answer:
        components = answer["_components"]
        return (isinstance(components, dict) and set(components) == set(DECISION_SUMMARY_COMPONENTS)
                and all("_components" not in component and component.get("model") == answer.get("model")
                        and confident_choice(component) for component in components.values()))
    selected = answer["probabilities"][answer["choice"]]
    return selected >= choice_threshold(answer) and sum(
        value == selected for value in answer["probabilities"].values()) == 1


def act_now_confirmed(answer: object) -> bool:
    """Whether the act-now answer says, at its own bar, that the sentence asks to act now.

    A missing or malformed answer never confirms, so a request that did not ask cannot act.
    """
    return (isinstance(answer, dict) and answer.get("choice") == "act_now"
            and isinstance(answer.get("probabilities"), dict) and set(answer["probabilities"]) == set(DECISION_ACT_NOW_CHOICES)
            and confident_choice(answer))
