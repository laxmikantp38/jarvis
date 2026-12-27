"""Team jobs, marketing assets and plans, stored as documents.

Each record is a frozen dataclass in the domain; here it becomes a JSON body
with a few indexed columns beside it. Decoding is explicit per type rather
than reflective, so a renamed field fails loudly at the boundary instead of
quietly loading as a default.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, date, datetime
from enum import Enum
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import (
    MarketingAssetRow,
    MarketingPlanRow,
    TeamJobRow,
)
from aos.adapters.persistence.sqlite.publication_repository import PublicationRow
from aos.adapters.persistence.sqlite.qa_repository import SocialQaRow
from aos.adapters.persistence.sqlite.social_insight_repository import SocialInsightRow
from aos.domain.marketing.asset import Asset, AssetKind, AssetStatus, Plan, PlanItem
from aos.domain.team.job import Job, JobStatus, Priority, Step, Verification
from aos.domain.work.project import keys_of


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple | list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if hasattr(value, "__dataclass_fields__"):
        return {name: _plain(getattr(value, name)) for name in value.__dataclass_fields__}
    return value


def _when(text: object) -> datetime | None:
    if not text:
        return None
    moment = datetime.fromisoformat(str(text))
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _at(text: object) -> datetime:
    moment = _when(text)
    if moment is None:
        msg = "a stored record is missing its timestamp"
        raise ValueError(msg)
    return moment


def _strings(value: object) -> tuple[str, ...]:
    return tuple(str(v) for v in value) if isinstance(value, list) else ()


def _mapping(value: object) -> dict[str, str]:
    return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}


def _job(doc: dict[str, Any]) -> Job:
    return Job(
        id=doc["id"],
        member=doc["member"],
        title=doc["title"],
        brief=doc["brief"],
        created_at=_at(doc["created_at"]),
        status=JobStatus(doc["status"]),
        parent=doc.get("parent", ""),
        origin=doc.get("origin", ""),
        started_at=_when(doc.get("started_at")),
        finished_at=_when(doc.get("finished_at")),
        result=doc.get("result", ""),
        approvals=_strings(doc.get("approvals")),
        files=_strings(doc.get("files")),
        steps=tuple(
            Step(at=_at(s["at"]), kind=s["kind"], detail=s["detail"]) for s in doc.get("steps", [])
        ),
        tokens=int(doc.get("tokens", 0)),
        project=doc.get("project", ""),
        priority=Priority(doc.get("priority", "normal")),
        deadline=_when(doc.get("deadline")),
        depends_on=_strings(doc.get("depends_on")),
        expected_output=doc.get("expected_output", ""),
        attempt=int(doc.get("attempt", 1)),
        retry_of=doc.get("retry_of", ""),
        read_only=bool(doc.get("read_only", False)),
        overdue_noted_at=_when(doc.get("overdue_noted_at")),
        qa_for=doc.get("qa_for", ""),
        verification=Verification(doc.get("verification", "")),
        verification_note=doc.get("verification_note", ""),
    )


def _asset(doc: dict[str, Any]) -> Asset:
    return Asset(
        id=doc["id"],
        brand=doc["brand"],
        kind=AssetKind(doc["kind"]),
        path=doc["path"],
        created_at=_at(doc["created_at"]),
        product_url=doc.get("product_url", ""),
        product_title=doc.get("product_title", ""),
        caption=doc.get("caption", ""),
        title=doc.get("title", ""),
        made_by=doc.get("made_by", ""),
        provider=doc.get("provider", ""),
        generator=doc.get("generator", ""),
        status=AssetStatus(doc.get("status", "draft")),
        published=_mapping(doc.get("published")),
        errors=_mapping(doc.get("errors")),
        plan_id=doc.get("plan_id", ""),
        notes=_strings(doc.get("notes")),
        campaign=doc.get("campaign", ""),
        ig_caption=doc.get("ig_caption", ""),
        fb_caption=doc.get("fb_caption", ""),
        hashtags=_strings(doc.get("hashtags")),
        cta=doc.get("cta", ""),
        link=doc.get("link", ""),
        platforms=_strings(doc.get("platforms")),
        proposed_time=doc.get("proposed_time", ""),
        format=doc.get("format", ""),
        slides=_strings(doc.get("slides")),
        youtube=_mapping(doc.get("youtube")),
        followups=_mapping(doc.get("followups")),
    )


def _plan(doc: dict[str, Any]) -> Plan:
    return Plan(
        id=doc["id"],
        brand=doc["brand"],
        title=doc["title"],
        created_at=_at(doc["created_at"]),
        strategy=doc.get("strategy", ""),
        items=tuple(
            PlanItem(
                day=date.fromisoformat(i["day"]),
                format=i.get("format", "image"),
                platforms=_strings(i.get("platforms")),
                product_url=i.get("product_url", ""),
                angle=i.get("angle", ""),
                owner=i.get("owner", ""),
                asset_id=i.get("asset_id", ""),
                status=i.get("status", "planned"),
            )
            for i in doc.get("items", [])
        ),
    )


class SqliteJobRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def save(self, job: Job) -> None:
        with self._sessions() as session, session.begin():
            session.merge(
                TeamJobRow(
                    id=job.id,
                    member=job.member,
                    status=job.status.value,
                    priority=job.priority.value,
                    project=job.project,
                    created_at=job.created_at,
                    doc=_plain(job),
                )
            )

    def get(self, job_id: str) -> Job | None:
        with self._sessions() as session:
            row = session.get(TeamJobRow, job_id)
            return _job(row.doc) if row else None

    def recent(self, limit: int = 60) -> list[Job]:
        with self._sessions() as session:
            rows = session.scalars(
                select(TeamJobRow).order_by(TeamJobRow.created_at.desc()).limit(limit)
            ).all()
            return [_job(row.doc) for row in rows]

    def open(self) -> list[Job]:
        return self.by_status([s for s in JobStatus if s.is_open])

    def finished_since(self, start: datetime, limit: int = 20_000) -> list[Job]:
        """Finished jobs by when they finished, which the job document records as ISO text."""
        aware = start if start.tzinfo else start.replace(tzinfo=UTC)
        ended = (JobStatus.COMPLETED, JobStatus.VERIFIED, JobStatus.FAILED)
        names = [n for s in ended for n in s.stored_names]
        with self._sessions() as session:
            rows = session.scalars(
                select(TeamJobRow)
                .where(TeamJobRow.status.in_(names))
                .order_by(TeamJobRow.created_at.desc())
                .limit(limit)
            ).all()
            jobs = [_job(row.doc) for row in rows]
        return [j for j in jobs if j.finished_at is not None and j.finished_at >= aware]

    def retries_of(self, job_id: str) -> list[Job]:
        """Every attempt that was started as a retry of this job."""
        with self._sessions() as session:
            rows = session.scalars(
                select(TeamJobRow).where(TeamJobRow.doc["retry_of"].as_string() == job_id)
            ).all()
            return [_job(row.doc) for row in rows]

    def for_project(self, project: str, limit: int = 20) -> list[Job]:
        with self._sessions() as session:
            rows = session.scalars(
                select(TeamJobRow)
                .where(TeamJobRow.project.in_(keys_of(project)))
                .order_by(TeamJobRow.created_at.desc())
                .limit(limit)
            ).all()
            return [_job(row.doc) for row in rows]

    def by_status(self, statuses: Iterable[JobStatus]) -> list[Job]:
        """Oldest first, including rows still stored under an old status name."""
        names = [name for status in statuses for name in status.stored_names]
        with self._sessions() as session:
            rows = session.scalars(
                select(TeamJobRow)
                .where(TeamJobRow.status.in_(names))
                .order_by(TeamJobRow.created_at)
            ).all()
            return [_job(row.doc) for row in rows]


class SqliteAssetRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def save(self, asset: Asset) -> None:
        with self._sessions() as session, session.begin():
            session.merge(
                MarketingAssetRow(
                    id=asset.id,
                    brand=asset.brand,
                    status=asset.status.value,
                    created_at=asset.created_at,
                    doc=_plain(asset),
                )
            )

    def get(self, asset_id: str) -> Asset | None:
        with self._sessions() as session:
            row = session.get(MarketingAssetRow, asset_id)
            return _asset(row.doc) if row else None

    def delete(self, asset_id: str) -> None:
        """One transaction: the asset, its publications, their numbers and its QA checks."""
        posts = select(PublicationRow.id).where(PublicationRow.asset_id == asset_id)
        with self._sessions() as session, session.begin():
            session.execute(
                delete(SocialInsightRow).where(SocialInsightRow.publication_id.in_(posts))
            )
            session.execute(delete(PublicationRow).where(PublicationRow.asset_id == asset_id))
            session.execute(delete(SocialQaRow).where(SocialQaRow.asset_id == asset_id))
            session.execute(delete(MarketingAssetRow).where(MarketingAssetRow.id == asset_id))

    def recent(self, limit: int = 60, brand: str = "") -> list[Asset]:
        query = select(MarketingAssetRow).order_by(MarketingAssetRow.created_at.desc())
        if brand:
            query = query.where(MarketingAssetRow.brand == brand)
        with self._sessions() as session:
            rows = session.scalars(query.limit(limit)).all()
            return [_asset(row.doc) for row in rows]


class SqlitePlanRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def save(self, plan: Plan) -> None:
        with self._sessions() as session, session.begin():
            session.merge(
                MarketingPlanRow(
                    id=plan.id, brand=plan.brand, created_at=plan.created_at, doc=_plain(plan)
                )
            )

    def get(self, plan_id: str) -> Plan | None:
        with self._sessions() as session:
            row = session.get(MarketingPlanRow, plan_id)
            return _plan(row.doc) if row else None

    def recent(self, limit: int = 20, brand: str = "") -> list[Plan]:
        query = select(MarketingPlanRow).order_by(MarketingPlanRow.created_at.desc())
        if brand:
            query = query.where(MarketingPlanRow.brand == brand)
        with self._sessions() as session:
            rows = session.scalars(query.limit(limit)).all()
            return [_plan(row.doc) for row in rows]
