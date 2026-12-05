"""The `reply_feedback` table, kept beside `models.py` so that module stays under its limit."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from aos.adapters.persistence.sqlite.models import Base


class ReplyFeedbackRow(Base):
    """The owner's rating of one reply: good or poor, with why and what it was about."""

    __tablename__ = "reply_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    member: Mapped[str] = mapped_column(String(32), index=True)
    project: Mapped[str] = mapped_column(String(32), default="", server_default="")
    job_id: Mapped[str] = mapped_column(String(32), default="", server_default="", index=True)
    conversation_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    rating: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    request_excerpt: Mapped[str] = mapped_column(Text, default="", server_default="")
    reply_excerpt: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
