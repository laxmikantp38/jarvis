"""Finding a model from the words someone typed, and the wording of a choice list."""

from __future__ import annotations

from aos.domain.ai.registry import AiError, ModelEntry, Provider


def pick_model(query: str, models: list[ModelEntry]) -> ModelEntry:
    """The one model whose label or model id contains `query`, ignoring case.

    An exact label or id wins over a longer one it is part of. Several matches, or none,
    raise with the choices listed, so nothing is set by guesswork.
    """
    wanted = query.strip().lower()
    if not wanted:
        raise AiError("say which model: " + _choices(models))
    found = [
        m
        for m in models
        if wanted in m.label.lower() or wanted in m.model_id.lower() or wanted == m.ref.lower()
    ]
    exact = [m for m in found if wanted in {m.label.lower(), m.model_id.lower(), m.ref.lower()}]
    if len(exact) == 1:
        return exact[0]
    if len(found) == 1:
        return found[0]
    if not found:
        raise AiError(f"no model matches {query.strip()!r}. Choices: {_choices(models)}")
    raise AiError(f"{query.strip()!r} matches more than one model: {_choices(found)}")


def refuse_unusable(model: ModelEntry, providers: dict[str, Provider]) -> None:
    """Raise with the reason when this model cannot answer chat now."""
    name = model.label or model.model_id
    provider = providers.get(model.provider_id)
    if not model.chats or (provider is not None and not provider.kind.talks):
        raise AiError(f"{name} is not a chat model")
    if not model.enabled:
        raise AiError(f"{name} is disabled")
    if provider is None or not provider.enabled:
        raise AiError(f"the provider of {name} is disabled")


def _choices(models: list[ModelEntry]) -> str:
    return ", ".join(m.label or m.model_id for m in models)
