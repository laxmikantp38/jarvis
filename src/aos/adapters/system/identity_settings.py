"""`[identity]`: recognising people who enrolled themselves. It never approves anything."""

from __future__ import annotations

from pydantic import BaseModel, Field


class IdentitySettings(BaseModel):
    guard_private: bool = False
    """True: by voice, private memory, business data, approvals and computer actions wait until
    the owner's voice is recognised. It only takes access away. Enrol and test the owner first."""
    face: bool = False
    """Face recognition, where there is a camera. A photo could fool it."""
    camera: int = Field(default=0, ge=0, le=16)
    voice_threshold: float = Field(default=0.60, ge=0.50, le=0.95)
    """How alike a voice must be before a name is given."""
    voice_margin: float = Field(default=0.10, ge=0.05, le=0.50)
    """How far behind the next profile must be."""
