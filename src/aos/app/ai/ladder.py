"""One employee's model list, walked on every call.

The list is read fresh each time, so an edit on the AI Control Center applies
to the next turn with no restart. The first rung that answers wins; a rung
whose provider has no key is skipped as unavailable, and so is a model the
provider has retired (see `retired.py`). Every attempt, including
a skipped or failed one, is written to the usage ledger.

When a shared health tracker is given, a model that keeps failing cools down
and is skipped while a healthier rung exists. An employee is never left with
nothing: if every rung is cooling, the least recently failed one is tried.

The recorder's budget gate is asked before each paid rung: in free-only mode, or
with a budget covering the call at its limit, that rung is skipped with the reason,
so a free rung further down answers. Free models are never stopped.

A simple request (one that asks for the quick list) waits only `SHORT_TIMEOUT_S`
on a model while another is left to try; the last one gets its full time.
"""

from __future__ import annotations

import contextvars
import dataclasses
import logging
import threading
from collections.abc import Callable
from functools import partial
from typing import Protocol

from aos.app.ai.health import ModelHealthTracker
from aos.app.ai.images import has_image, without_images
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder
from aos.common import service_wait
from aos.domain.ai.registry import (
    DEFAULT_TIMEOUT_S,
    QUICK_LIST,
    SHORT_TIMEOUT_S,
    VISION_LIST,
    Kind,
    ModelEntry,
    Provider,
    Rung,
)
from aos.domain.ai.usage import Outcome
from aos.ports.model import Completion, ModelRetired, ModelTimeout, ModelUnavailable

log = logging.getLogger(__name__)

Talk = Callable[[list[dict[str, object]], str, list[dict[str, object]]], Completion]
NO_VERIFIERS = "no verify models are set up"
NO_INDEPENDENT = "no independent model"
NO_KEY = "no model key is stored yet - add one on the AI Control Center (/ai)"
RETIRED = "retired by the provider"


class Converser(Protocol):
    def converse(
        self,
        messages: list[dict[str, object]],
        system: str = "",
        tools: list[dict[str, object]] | None = None,
        timeout_s: float | None = None,
    ) -> Completion: ...


Build = Callable[[Provider, ModelEntry, str], Converser]


def run_within[T](call: Callable[[], T], limit: float) -> T:
    """Run `call` on a worker thread and give up waiting after `limit` seconds.

    Socket timeouts apply per read, so a trickling answer could run on for
    ever; this is the real cap. An abandoned call finishes on its own.
    """
    box: list[T] = []
    errors: list[BaseException] = []
    done = threading.Event()
    context = contextvars.copy_context()

    def work() -> None:
        try:
            box.append(context.run(call))
        except BaseException as failure:  # handed back to the waiting thread
            errors.append(failure)
        finally:
            done.set()

    threading.Thread(target=work, daemon=True).start()
    if not done.wait(limit):
        raise ModelTimeout(f"the model did not answer within {limit:g} seconds")
    if errors:
        raise errors[0]
    return box[0]


def _exhausted(tried: list[str], stopped: list[str]) -> ModelUnavailable:
    """Why no rung answered: the failures, and any budget or free-only stops."""
    if not tried:
        return ModelUnavailable("; ".join(stopped) if stopped else NO_KEY)
    also = f"; skipped: {'; '.join(stopped)}" if stopped else ""
    return ModelUnavailable("every model failed: " + "; ".join(tried) + also)


def _price_in(rung: Rung) -> float:
    price = rung.model.price_in
    return float("inf") if price is None else price


class ModelLadder:
    def __init__(  # noqa: PLR0913 - the collaborators, plus two keyword-only options
        self,
        member: str,
        registry: AiRegistry,
        build: Build,
        fallback: Talk,
        recorder: UsageRecorder | None = None,
        *,
        borrows: str = "",
        cheapest_first: bool = False,
        health: ModelHealthTracker | None = None,
    ) -> None:
        self._health = health
        self._borrows = borrows or member
        self._cheapest = cheapest_first
        self._member = member
        self._registry = registry
        self._build = build
        self._fallback = fallback
        self._recorder = recorder
        self._adapters: dict[tuple[str, ...], Converser] = {}

    def __call__(
        self,
        messages: list[dict[str, object]],
        system: str = "",
        tools: list[dict[str, object]] | None = None,
        *,
        prefer: str = "",
    ) -> Completion:
        """One call down the list.

        `prefer` puts a shared list first, except on a turn with images: that goes to the
        models that can see, as always.
        """
        rungs = self._registry.ladder(self._borrows, "" if has_image(messages) else prefer)
        if self._cheapest:  # unpriced models last: no price never means cheap
            rungs = sorted(rungs, key=_price_in)
        if has_image(messages):
            return self._with_images(rungs, messages, system, tools)
        if not rungs:
            return self._global(messages, system, tools)
        return self._walk(rungs, messages, system, tools, short=prefer == QUICK_LIST)

    def preferring(self, list_key: str) -> Talk:
        """This list with the shared `list_key` tried first (after any override)."""
        return partial(self.__call__, prefer=list_key)

    def ask(
        self,
        messages: list[dict[str, object]],
        system: str = "",
        avoid: str = "",
    ) -> Completion:
        """One call on this list alone, never on the model labelled `avoid`; no global fallback.

        For an independent second opinion: with nothing else to ask it raises, so the caller
        can skip the opinion rather than take it from the model that wrote the answer.
        """
        rungs = self._registry.ladder(self._borrows)
        if not rungs:
            raise ModelUnavailable(NO_VERIFIERS)
        others = [r for r in rungs if not avoid or (r.model.label or r.model.model_id) != avoid]
        if not others:
            raise ModelUnavailable(NO_INDEPENDENT)
        return self._walk(others, messages, system, None)

    def _with_images(
        self,
        rungs: list[Rung],
        messages: list[dict[str, object]],
        system: str,
        tools: list[dict[str, object]] | None,
    ) -> Completion:
        """Only models that can see get the images: the member's own, then `task:vision`."""
        own = [r for r in rungs if r.model.sees]
        blind = [r for r in rungs if not r.model.sees]
        taken = {r.model.ref for r in own}
        shared = [r for r in self._registry.ladder(VISION_LIST) if r.model.ref not in taken]
        seeing = own + [r for r in shared if r.model.sees]
        failure = "no model that can see images is set up"
        if seeing:
            try:
                return self._walk(seeing, messages, system, tools, blind)
            except ModelUnavailable as unavailable:
                failure = str(unavailable)
        started = self._started()
        self._record(
            "global", "global", Outcome.SKIPPED, started, error=f"images removed: {failure}"
        )
        text_only = without_images(messages)
        if not rungs:
            return self._global(text_only, system, tools)
        return self._walk(rungs, text_only, system, tools)

    def _walk(  # noqa: PLR0912, PLR0913 - one branch per way a rung ends
        self,
        rungs: list[Rung],
        messages: list[dict[str, object]],
        system: str,
        tools: list[dict[str, object]] | None,
        blind: list[Rung] | None = None,
        *,
        short: bool = False,
    ) -> Completion:
        tried: list[str] = []
        said: list[str] = []
        previous = ""
        for rung in blind or []:
            self._note(rung, Outcome.SKIPPED, self._started(), previous, "cannot see images")
            said.append(
                f"{rung.model.label or rung.model.model_id} was skipped (cannot see images)"
            )
            previous = rung.model.ref
        keys = {rung.model.ref: self._registry.key_of(rung.provider) for rung in rungs}
        blocked = self._blocked(rungs, keys)
        passed, left = self._passed_over(rungs, keys, blocked)
        for rung in rungs:
            model = rung.model
            label = model.label or model.model_id
            started = self._started()
            key = keys[model.ref]
            if not key:
                self._note(rung, Outcome.NO_KEY, started, previous, "no key stored")
            elif model.ref in passed:
                noted, told = passed[model.ref]
                self._note(rung, Outcome.SKIPPED, started, previous, noted)
                said.append(f"{label} was skipped ({told})")
            else:
                if model.ref in left:
                    left.remove(model.ref)
                limit = min(model.timeout, SHORT_TIMEOUT_S) if short and left else model.timeout
                try:
                    done = self._call(rung, key, messages, system, tools, limit)
                except ModelRetired as failure:
                    if self._retire(rung, failure, started, previous, key):
                        passed[model.ref] = (RETIRED, RETIRED)
                        said.append(f"{label} was skipped ({RETIRED})")
                    else:  # nothing shows the provider works: an ordinary failure
                        said.append(
                            f"{label} {self._failed(rung, failure, started, previous, key)}"
                        )
                        tried.append(f"{model.model_id} ({failure})")
                except ModelUnavailable as failure:
                    said.append(f"{label} {self._failed(rung, failure, started, previous, key)}")
                    tried.append(f"{model.model_id} ({failure})")
                except Exception as failure:
                    self._note(rung, Outcome.FAILED, started, previous, str(failure), key)
                    raise
                else:
                    self._note(rung, Outcome.OK, started, previous, done=done)
                    if self._health:
                        self._health.answered(model.ref)
                    self._registry.retired.answered(rung.provider, model.ref)
                    fell = "; ".join(said)
                    return dataclasses.replace(done, answered_by=label, fell_back_from=fell)
            previous = model.ref
        stopped = list(dict.fromkeys(blocked.values()))
        stopped += [
            f"{ref.split(':', 1)[1]} was {RETIRED}"
            for ref, (noted, _) in passed.items()
            if noted == RETIRED
        ]
        raise _exhausted(tried, stopped)

    def _passed_over(
        self, rungs: list[Rung], keys: dict[str, str], blocked: dict[str, str]
    ) -> tuple[dict[str, tuple[str, str]], list[str]]:
        """The rungs not to call (ref -> ledger note, what the owner is told) and those left."""
        gone = self._registry.retired
        dead = {r.model.ref for r in rungs if gone.skipping(r.provider, r.model.ref)}
        open_keys = {r: "" if r in blocked or r in dead else k for r, k in keys.items()}
        skip = self._cooling(rungs, open_keys)
        passed = dict.fromkeys(skip, ("cooling down", "cooling down after repeated failures"))
        passed.update(dict.fromkeys(dead, (RETIRED, RETIRED)))
        passed.update({ref: (why, why) for ref, why in blocked.items()})
        return passed, [r for r, k in open_keys.items() if k and r not in skip]

    def _retire(
        self, rung: Rung, failure: ModelRetired, started: float, previous: str, key: str
    ) -> bool:
        """A 404 or 410: mark the model if the provider evidently works. Not a failure then."""
        listing = partial(self._registry.listing, rung.provider)
        if not self._registry.retired.report(rung.provider, rung.model, listing):
            return False
        self._note(rung, Outcome.SKIPPED, started, previous, f"{RETIRED}: {failure}", key)
        return True

    def _failed(
        self, rung: Rung, failure: ModelUnavailable, started: float, previous: str, key: str
    ) -> str:
        """Record a failure or timeout; the word for it."""
        log.warning("%s failed on %s: %s", self._member, rung.model.model_id, failure)
        late = isinstance(failure, ModelTimeout)
        outcome = Outcome.TIMEOUT if late else Outcome.FAILED
        self._note(rung, outcome, started, previous, str(failure), key)
        if self._health:
            self._health.failed(rung.model.ref)
        return "timed out" if late else "failed"

    def _call(  # noqa: PLR0913, PLR0917 - one call's facts
        self,
        rung: Rung,
        key: str,
        messages: list[dict[str, object]],
        system: str,
        tools: list[dict[str, object]] | None,
        limit: float,
    ) -> Completion:
        """One rung's answer. A cooling rung tried because every rung cools is a service wait."""
        model = rung.model
        call = partial(
            self._adapter(rung.provider, model, key).converse,
            messages,
            system,
            tools,
            timeout_s=limit,
        )
        if self._health is None or not self._health.cooling(model.ref):
            return run_within(call, limit)
        label = model.label or model.model_id
        with service_wait.waits_on(f"{label} is cooling down; trying it again"):
            return run_within(call, limit)

    def _blocked(self, rungs: list[Rung], keys: dict[str, str]) -> dict[str, str]:
        """Ref -> why the budget gate stops it, for each rung that has a key."""
        gate = self._recorder.budget if self._recorder else None
        if gate is None:
            return {}
        found: dict[str, str] = {}
        for rung in rungs:
            if keys[rung.model.ref]:
                reason = gate.refusal(self._member, rung.model, rung.provider.id)
                if reason:
                    found[rung.model.ref] = reason
        return found

    def _cooling(self, rungs: list[Rung], keys: dict[str, str]) -> set[str]:
        """Refs to skip on this call. Never every usable rung: one is always left to try."""
        health = self._health
        if health is None:
            return set()
        cooling = [r.model.ref for r in rungs if keys[r.model.ref] and health.cooling(r.model.ref)]
        if not cooling:
            return set()
        usable = [r for r in rungs if keys[r.model.ref]]
        if len(cooling) < len(usable):
            return set(cooling)
        return set(cooling) - {min(cooling, key=health.last_failure)}

    def _global(
        self,
        messages: list[dict[str, object]],
        system: str,
        tools: list[dict[str, object]] | None,
    ) -> Completion:
        started = self._started()
        gate = self._recorder.budget if self._recorder else None
        if gate is not None:
            known = self._registered(str(getattr(self._fallback, "ref", "")))
            if reason := gate.refusal(self._member, known):
                self._record("global", "global", Outcome.SKIPPED, started, error=reason)
                raise ModelUnavailable(reason)
        try:
            done = run_within(
                lambda: self._fallback(messages, system, tools or []), DEFAULT_TIMEOUT_S
            )
        except Exception as failure:
            outcome = Outcome.TIMEOUT if isinstance(failure, ModelTimeout) else Outcome.FAILED
            self._record("global", "global", outcome, started, error=str(failure))
            raise
        self._record(
            "global",
            done.provider or "global",
            Outcome.OK,
            started,
            done=done,
            model=self._registered(done.provider),
        )
        return done

    def _registered(self, name: str) -> ModelEntry | None:
        """The registry model behind the global provider's name, so it can be priced."""
        label, _, model_id = name.partition(":")
        kinds = {p.id: p.kind for p in self._registry.providers()}
        for model in self._registry.models():
            kind = kinds.get(model.provider_id)
            same = model.provider_id == label or (kind is Kind.ANTHROPIC and label == "claude")
            if same and model.model_id == model_id:
                return model
        return None

    def _started(self) -> float:
        return self._recorder.clock() if self._recorder else 0.0

    def _note(  # noqa: PLR0913, PLR0917 - one attempt's facts
        self,
        rung: Rung,
        outcome: Outcome,
        started: float,
        previous: str,
        error: str = "",
        secret: str = "",
        done: Completion | None = None,
    ) -> None:
        self._record(
            rung.provider.id,
            rung.model.model_id,
            outcome,
            started,
            error=error,
            secret=secret,
            done=done,
            model=rung.model,
            fallback_from=previous,
        )

    def _record(  # noqa: PLR0913 - passes one attempt's facts straight on
        self,
        provider_id: str,
        model_id: str,
        outcome: Outcome,
        started: float,
        *,
        error: str = "",
        secret: str = "",
        done: Completion | None = None,
        model: ModelEntry | None = None,
        fallback_from: str = "",
    ) -> None:
        if self._recorder is None:
            return
        self._recorder.note(
            member=self._member,
            provider_id=provider_id,
            model_id=model_id,
            outcome=outcome,
            started=started,
            error=error,
            secret=secret,
            done=done,
            model=model,
            fallback_from=fallback_from,
        )

    def _adapter(self, provider: Provider, model: ModelEntry, key: str) -> Converser:
        cache_key = (provider.id, provider.kind.value, provider.base_url, model.model_id, key)
        if cache_key not in self._adapters:
            self._adapters[cache_key] = self._build(provider, model, key)
        return self._adapters[cache_key]
