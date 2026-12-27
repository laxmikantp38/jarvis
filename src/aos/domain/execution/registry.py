"""The set of things that can be invoked at all.

Fails closed: asking for a tool that is not registered is an error, not a
fallback to something similar. An agent that improvises when it cannot find
the tool it wanted is an agent doing something nobody specified.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace

from aos.domain.execution.permission import DEFAULT_LEVEL, Level


class UnregisteredTool(LookupError):
    """Raised rather than returning None, so a caller cannot ignore it."""


class ToolDisabled(PermissionError):
    """Registered, but switched off. Different from never existing."""


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    capability: str
    """One line, in plain words, for the approval prompt."""

    side_effects: str
    """What changes in the world. "none" is a valid and important answer."""

    level: Level = DEFAULT_LEVEL
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    """Inputs the model may leave out."""
    guidance: str = ""
    """How to call it well - formats, valid values. Shown to the model only."""
    enabled: bool = True
    idempotent: bool = False
    """When false, the executor must duplicate-guard it instead (FR-45)."""

    reads_untrusted_content: bool = True
    """Whether its output came from somewhere the user does not control.

    Defaults to true for the same reason the permission level defaults to L2:
    a tool nobody thought about is assumed to be reading something hostile,
    not assumed to be safe. Only set this false where the output is generated
    by this system itself.
    """

    raises: Callable[[Mapping[str, str]], bool] | None = field(default=None, compare=False)
    """When given and true for a call's inputs, that call needs approval (at least L2).

    For a tool that is safe in general but not for some inputs, e.g. a click on "Send".
    """

    masks: Callable[[Mapping[str, str]], dict[str, str]] | None = field(default=None, compare=False)
    """What the action record and the logs may show of the inputs, when not all of them."""

    def __post_init__(self) -> None:
        if not self.name:
            msg = "a tool without a name cannot be looked up"
            raise ValueError(msg)
        if not self.capability.strip() or not self.side_effects.strip():
            msg = f"{self.name}: an approval prompt needs a capability and its side effects"
            raise ValueError(msg)

    def level_for(self, inputs: Mapping[str, str]) -> Level:
        """The level this exact call runs at: the tool's own, or raised by its inputs."""
        if self.raises is not None and self.raises(inputs):
            return max(self.level, Level.APPROVAL)
        return self.level

    def describe(self) -> str:
        state = "" if self.enabled else " (disabled)"
        return f"{self.name}  L{self.level.value}  {self.capability}{state}"


@dataclass
class Registry:
    _tools: dict[str, ToolSpec] = field(default_factory=dict)

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            msg = f"{spec.name} is already registered"
            raise ValueError(msg)
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        """The only way in. Unregistered is an error, never a near match."""
        try:
            return self._tools[name]
        except KeyError:
            msg = f"{name} is not a registered tool"
            raise UnregisteredTool(msg) from None

    def shown(self, name: str, inputs: Mapping[str, str]) -> dict[str, str]:
        """The inputs as they may be written down; `name` may carry a "refused:" prefix."""
        spec = self._tools.get(name.rsplit(":", 1)[-1])
        return spec.masks(inputs) if spec and spec.masks else dict(inputs)

    def usable(self, name: str) -> ToolSpec:
        spec = self.get(name)
        if not spec.enabled:
            msg = f"{name} is registered but disabled"
            raise ToolDisabled(msg)
        return spec

    def all(self) -> list[ToolSpec]:
        return sorted(self._tools.values(), key=lambda s: (-s.level.value, s.name))

    def set_level(self, name: str, level: Level) -> ToolSpec:
        """Caller records the change in the audit log; this does not (AD-22)."""
        spec = replace(self.get(name), level=level)
        self._tools[name] = spec
        return spec

    def set_enabled(self, name: str, *, enabled: bool) -> ToolSpec:
        spec = replace(self.get(name), enabled=enabled)
        self._tools[name] = spec
        return spec


def relaxation_warning(name: str, current: Level, proposed: Level) -> str | None:
    """What lowering a tool's level actually means, said out loud (FR-41).

    Returned rather than printed so the caller decides where it appears, but
    it is not optional: dropping a tool to L1 or L0 is the one change that can
    let the agent act unattended, and it should never happen quietly.
    """
    if proposed >= current or proposed.needs_approval:
        return None
    return (
        f"{name} would drop from L{current.value} to L{proposed.value}. "
        f"It could then run unattended, and it {_effect(current)}."
    )


def _effect(level: Level) -> str:
    return level.describe()
