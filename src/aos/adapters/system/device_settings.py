"""`[devices]`: one computer asking another for a quick command (docs/several-computers.md).

There is deliberately no address here: the listener is bound to this computer's Tailscale address,
which is read from the system, and nothing in the configuration can point it anywhere else.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class DevicesSettings(BaseModel):
    enabled: bool = False
    """Off: no key, no listener, no connection. Turn it on on every computer that takes part."""
    port: int = Field(default=8431, ge=1024, le=65535)
    """The main computer's own port for the others; the interface's port is never shared."""
