"""The AI registry in SQLite: providers, models and ordered model lists."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import (
    AiAssignmentHistoryRow,
    AiAssignmentRow,
    AiModelRow,
    AiProviderRow,
    ModelOverrideRow,
)
from aos.domain.ai.registry import (
    Capability,
    HistoryEntry,
    Kind,
    ModelEntry,
    Override,
    Provider,
)

KINDS = {k.value for k in Kind}


def _provider(row: AiProviderRow) -> Provider:
    return Provider(
        id=row.id,
        name=row.name,
        kind=Kind(row.kind),
        secret_name=row.secret_name,
        base_url=row.base_url,
        enabled=row.enabled,
    )


def _model(row: AiModelRow) -> ModelEntry:
    return ModelEntry(
        provider_id=row.provider_id,
        model_id=row.model_id,
        label=row.label,
        capabilities=tuple(Capability(c) for c in row.capabilities.split(",") if c),
        price_in=row.price_in,
        price_out=row.price_out,
        enabled=row.enabled,
        timeout_s=row.timeout_s,
        context_tokens=row.context_tokens,
        no_thinking=bool(row.no_thinking),
        verified=_verified(row.verified),
    )


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _history(row: AiAssignmentHistoryRow) -> HistoryEntry:
    try:
        found = json.loads(row.refs)
    except json.JSONDecodeError:
        found = []
    refs = tuple(str(r) for r in found) if isinstance(found, list) else ()
    return HistoryEntry(row.id, row.member, refs, _aware(row.changed_at), row.source)


def _verified(raw: str | None) -> dict[str, object] | None:
    if not raw:
        return None
    try:
        found = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return found if isinstance(found, dict) else None


class SqliteAiRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def providers(self) -> list[Provider]:
        with self._sessions() as session:
            rows = session.scalars(select(AiProviderRow).order_by(AiProviderRow.name)).all()
            # A kind this version no longer knows (the removed fal provider) is skipped.
            return [_provider(r) for r in rows if r.kind in KINDS]

    def save_provider(self, provider: Provider) -> None:
        with self._sessions() as session, session.begin():
            session.merge(
                AiProviderRow(
                    id=provider.id,
                    name=provider.name,
                    kind=provider.kind.value,
                    base_url=provider.base_url,
                    secret_name=provider.secret_name,
                    enabled=provider.enabled,
                )
            )

    def delete_provider(self, provider_id: str) -> None:
        with self._sessions() as session, session.begin():
            refs = session.scalars(
                select(AiModelRow.ref).where(AiModelRow.provider_id == provider_id)
            ).all()
            session.execute(delete(AiAssignmentRow).where(AiAssignmentRow.model_ref.in_(refs)))
            session.execute(delete(AiModelRow).where(AiModelRow.provider_id == provider_id))
            session.execute(delete(AiProviderRow).where(AiProviderRow.id == provider_id))

    def models(self) -> list[ModelEntry]:
        with self._sessions() as session:
            rows = session.scalars(
                select(AiModelRow).order_by(AiModelRow.provider_id, AiModelRow.model_id)
            ).all()
            return [_model(r) for r in rows]

    def save_model(self, model: ModelEntry) -> None:
        with self._sessions() as session, session.begin():
            session.merge(
                AiModelRow(
                    ref=model.ref,
                    provider_id=model.provider_id,
                    model_id=model.model_id,
                    label=model.label,
                    capabilities=",".join(c.value for c in model.capabilities),
                    price_in=model.price_in,
                    price_out=model.price_out,
                    enabled=model.enabled,
                    timeout_s=model.timeout_s,
                    context_tokens=model.context_tokens,
                    no_thinking=model.no_thinking,
                    verified=json.dumps(model.verified) if model.verified else None,
                )
            )

    def delete_model(self, ref: str) -> None:
        with self._sessions() as session, session.begin():
            session.execute(delete(AiAssignmentRow).where(AiAssignmentRow.model_ref == ref))
            session.execute(delete(AiModelRow).where(AiModelRow.ref == ref))

    def assignments(self) -> dict[str, list[str]]:
        with self._sessions() as session:
            rows = session.scalars(
                select(AiAssignmentRow).order_by(AiAssignmentRow.member, AiAssignmentRow.position)
            ).all()
            found: dict[str, list[str]] = {}
            for row in rows:
                found.setdefault(row.member, []).append(row.model_ref)
            return found

    def set_assignments(self, member: str, refs: list[str]) -> None:
        with self._sessions() as session, session.begin():
            session.execute(delete(AiAssignmentRow).where(AiAssignmentRow.member == member))
            for position, ref in enumerate(refs):
                session.add(AiAssignmentRow(member=member, position=position, model_ref=ref))

    def overrides(self) -> list[Override]:
        with self._sessions() as session:
            rows = session.scalars(select(ModelOverrideRow).order_by(ModelOverrideRow.member)).all()
            return [
                Override(r.member, r.model_ref, _aware(r.expires_at), _aware(r.set_at))
                for r in rows
            ]

    def set_override(self, override: Override) -> None:
        with self._sessions() as session, session.begin():
            session.merge(
                ModelOverrideRow(
                    member=override.member,
                    model_ref=override.model_ref,
                    expires_at=_naive(override.expires_at),
                    set_at=_naive(override.set_at),
                )
            )

    def delete_override(self, member: str) -> None:
        with self._sessions() as session, session.begin():
            session.execute(delete(ModelOverrideRow).where(ModelOverrideRow.member == member))

    def add_history(self, member: str, refs: list[str], changed_at: datetime, source: str) -> None:
        with self._sessions() as session, session.begin():
            session.add(
                AiAssignmentHistoryRow(
                    member=member,
                    refs=json.dumps(refs),
                    changed_at=_naive(changed_at),
                    source=source,
                )
            )

    def history(self, member: str) -> list[HistoryEntry]:
        with self._sessions() as session:
            rows = session.scalars(
                select(AiAssignmentHistoryRow)
                .where(AiAssignmentHistoryRow.member == member)
                .order_by(AiAssignmentHistoryRow.id.desc())
            ).all()
            return [_history(r) for r in rows]

    def history_entry(self, entry_id: int) -> HistoryEntry | None:
        with self._sessions() as session:
            row = session.get(AiAssignmentHistoryRow, entry_id)
            return _history(row) if row else None

    def prune_history(self, member: str, keep: int) -> None:
        with self._sessions() as session, session.begin():
            ids = session.scalars(
                select(AiAssignmentHistoryRow.id)
                .where(AiAssignmentHistoryRow.member == member)
                .order_by(AiAssignmentHistoryRow.id.desc())
                .offset(keep)
            ).all()
            if ids:
                session.execute(
                    delete(AiAssignmentHistoryRow).where(AiAssignmentHistoryRow.id.in_(ids))
                )
