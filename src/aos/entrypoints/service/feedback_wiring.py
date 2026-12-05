"""The owner's ratings of replies: the store, the service, and its chat commands."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.conversation_repository import SqliteConversationRepository
from aos.adapters.persistence.sqlite.feedback_repository import SqliteFeedbackRepository
from aos.adapters.persistence.sqlite.studio_repository import SqliteJobRepository
from aos.app.feedback.service import FeedbackService
from aos.app.intake.feedback_commands import FeedbackCommands
from aos.app.work.project_memory import ProjectMemory


def build_feedback(
    sessions: sessionmaker[Session], memory: ProjectMemory, now: Callable[[], datetime]
) -> FeedbackService:
    return FeedbackService(
        SqliteFeedbackRepository(sessions),
        memory,
        SqliteConversationRepository(sessions),
        SqliteJobRepository(sessions),
        now,
    )


def feedback_commands(service: FeedbackService, now: Callable[[], datetime]) -> FeedbackCommands:
    return FeedbackCommands(service, now)
