from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.models import DecisionRow, ExperimentRow
from aos.domain.judgement.decision import Decision, ReviewTrigger, Status, TriggerKind
from aos.domain.judgement.experiment import Conclusion, Experiment

SEPARATOR = "\n"


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class SqliteDecisionRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def save(self, decision: Decision) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(DecisionRow, decision.id) or DecisionRow(id=decision.id)
            row.statement = decision.statement
            row.reasoning = decision.reasoning
            row.decided_on = decision.decided_on
            row.recorded_at = decision.recorded_at
            row.alternatives = SEPARATOR.join(decision.alternatives)
            row.expected = decision.expected
            row.status = decision.status.value
            row.project_key = decision.project_key
            row.goal_key = decision.goal_key
            row.superseded_by = decision.superseded_by
            row.revisit_note = decision.revisit_note
            row.trigger_kind = decision.review.kind.value
            row.trigger_on = decision.review.on
            row.trigger_metric = decision.review.metric
            row.trigger_crosses = decision.review.crosses
            row.trigger_event = decision.review.event
            session.merge(row)

    def get(self, decision_id: str) -> Decision | None:
        with self._sessions() as session:
            row = session.get(DecisionRow, decision_id)
            return _to_decision(row) if row else None

    def all(self) -> list[Decision]:
        with self._sessions() as session:
            rows = session.scalars(
                select(DecisionRow).order_by(DecisionRow.decided_on.desc())
            ).all()
            return [_to_decision(row) for row in rows]

    def matching(self, phrase: str) -> list[Decision]:
        """Crude, and deliberately so: he asks in his own words, not by id."""
        words = {w for w in phrase.lower().split() if len(w) > SHORT_WORD}
        if not words:
            return []
        return [
            decision
            for decision in self.all()
            if words & set(f"{decision.statement} {decision.reasoning}".lower().split())
        ]


SHORT_WORD = 3


class SqliteExperimentRepository:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def save(self, experiment: Experiment) -> None:
        with self._sessions() as session, session.begin():
            row = session.get(ExperimentRow, experiment.id) or ExperimentRow(id=experiment.id)
            row.hypothesis = experiment.hypothesis
            row.action = experiment.action
            row.metric = experiment.metric
            row.baseline = experiment.baseline
            row.target = experiment.target
            row.started_on = experiment.started_on
            row.ends_on = experiment.ends_on
            row.project_key = experiment.project_key
            row.result = experiment.result
            row.conclusion = experiment.conclusion.value if experiment.conclusion else None
            row.learned = experiment.learned
            row.decision_id = experiment.decision_id
            session.merge(row)

    def get(self, experiment_id: str) -> Experiment | None:
        with self._sessions() as session:
            row = session.get(ExperimentRow, experiment_id)
            return _to_experiment(row) if row else None

    def all(self) -> list[Experiment]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ExperimentRow).order_by(ExperimentRow.ends_on.desc())
            ).all()
            return [_to_experiment(row) for row in rows]

    def concluded(self) -> list[Experiment]:
        return [e for e in self.all() if e.conclusion is not None]


def _to_decision(row: DecisionRow) -> Decision:
    return Decision(
        id=row.id,
        statement=row.statement,
        reasoning=row.reasoning,
        decided_on=row.decided_on,
        recorded_at=_utc(row.recorded_at),
        review=ReviewTrigger(
            kind=TriggerKind(row.trigger_kind),
            on=row.trigger_on,
            metric=row.trigger_metric,
            crosses=row.trigger_crosses,
            event=row.trigger_event,
        ),
        alternatives=tuple(a for a in row.alternatives.split(SEPARATOR) if a),
        expected=row.expected,
        status=Status(row.status),
        project_key=row.project_key,
        goal_key=row.goal_key,
        superseded_by=row.superseded_by,
        revisit_note=row.revisit_note,
    )


def _to_experiment(row: ExperimentRow) -> Experiment:
    return Experiment(
        id=row.id,
        hypothesis=row.hypothesis,
        action=row.action,
        metric=row.metric,
        baseline=row.baseline,
        target=row.target,
        started_on=row.started_on,
        ends_on=row.ends_on,
        project_key=row.project_key,
        result=row.result,
        conclusion=Conclusion(row.conclusion) if row.conclusion else None,
        learned=row.learned,
        decision_id=row.decision_id,
    )
