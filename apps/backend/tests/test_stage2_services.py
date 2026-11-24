"""Stage 2 coverage: service-level branches in goals, opportunities, research."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.errors import ConflictError, NotFoundError
from app.database.models import Base
from app.schemas.goal import (
    GoalMetricUpdateCreate,
    StrategyGoalCreate,
    StrategyGoalUpdate,
)
from app.schemas.association import AssociationItem
from app.schemas.opportunity import (
    OpportunityCreate,
    OpportunityTransition,
    OpportunityUpdate,
)
from app.schemas.project import ProjectCreate
from app.schemas.research import ResearchRecordCreate, ResearchRecordUpdate
from app.schemas.strategy import GrowthStrategyCreate
from app.services.goal import GoalService
from app.services.opportunity import OpportunityService
from app.services.project import ProjectService
from app.services.research import ResearchService
from app.services.strategy import StrategyService


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = ON;")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def project(db_session):
    return ProjectService(db_session).create_project(ProjectCreate(name="S2 Project"))


@pytest.fixture
def strategy(db_session, project):
    return StrategyService(db_session).create_strategy(
        GrowthStrategyCreate(
            name="S2 Strategy",
            strategic_vision="Vision",
            target_audience="Users",
            time_horizon="Q1_2027",
        ),
        project_id=project.id,
        actor="admin",
    )


def _goal(svc, strategy, project, **kw):
    base = dict(name="G", metric_name="m", metric_unit="count",
                baseline_value=0, target_value=100)
    base.update(kw)
    return svc.create_goal(
        strategy.id,
        StrategyGoalCreate(**base),
        project_id=project.id,
        actor="admin",
    )


def _opp(svc, project, **kw):
    base = dict(title="O", problem_statement="p", hypothesis="h",
                proposed_mechanism="m", target_audience="a",
                category="activation")
    base.update(kw)
    return svc.create_opportunity(
        OpportunityCreate(**base),
        project_id=project.id,
        actor="admin",
    )


class TestGoalServiceGaps:
    def test_list_goals_status_filter(self, db_session, project, strategy):
        svc = GoalService(db_session)
        g1 = _goal(svc, strategy, project)
        _goal(svc, strategy, project, name="G2")
        svc.update_goal(
            g1.id, strategy.id,
            StrategyGoalUpdate(status="on_track"), project.id, "admin",
        )
        all_goals = svc.list_goals(strategy.id, project.id)
        assert len(all_goals) == 2
        filtered = svc.list_goals(strategy.id, project.id, status="on_track")
        assert [g.id for g in filtered] == [g1.id]

    def test_update_goal_status_records_history_and_blocks_delete(
        self, db_session, project, strategy
    ):
        svc = GoalService(db_session)
        g = _goal(svc, strategy, project)
        svc.update_goal(
            g.id, strategy.id,
            StrategyGoalUpdate(status="on_track", reason="manual review"),
            project.id, "admin",
        )
        # status history now exists → delete must be refused (audit guard)
        with pytest.raises(ConflictError, match="audit trail"):
            svc.delete_goal(g.id, strategy.id, project.id)

    def test_progress_achieved_and_on_track_branches(self, db_session, project, strategy):
        svc = GoalService(db_session)
        g = _goal(svc, strategy, project)
        svc.record_progress(
            g.id, strategy.id,
            GoalMetricUpdateCreate(new_value=150), project.id, "admin",
        )
        assert svc.get_goal(g.id, strategy.id, project.id).status == "achieved"

        g2 = _goal(svc, strategy, project, name="G2")
        svc.record_progress(
            g2.id, strategy.id,
            GoalMetricUpdateCreate(new_value=50), project.id, "admin",
        )
        assert svc.get_goal(g2.id, strategy.id, project.id).status == "on_track"

    def test_progress_behind_on_deadline(self, db_session, project, strategy):
        svc = GoalService(db_session)
        g = _goal(
            svc, strategy, project,
            deadline=datetime.now(timezone.utc) - timedelta(days=1),
        )
        svc.record_progress(
            g.id, strategy.id,
            GoalMetricUpdateCreate(new_value=10), project.id, "admin",
        )
        assert svc.get_goal(g.id, strategy.id, project.id).status == "behind"

    def test_progress_at_risk_when_regressing(self, db_session, project, strategy):
        svc = GoalService(db_session)
        g = _goal(svc, strategy, project)
        svc.record_progress(
            g.id, strategy.id,
            GoalMetricUpdateCreate(new_value=50), project.id, "admin",
        )
        # move backwards → progress_pct < 0 relative to current? use negative baseline
        g2 = _goal(svc, strategy, project, name="G2", baseline_value=100, target_value=0)
        svc.record_progress(
            g2.id, strategy.id,
            GoalMetricUpdateCreate(new_value=150), project.id, "admin",
        )
        # decreasing metric: 150 > baseline → progress negative → at_risk
        assert svc.get_goal(g2.id, strategy.id, project.id).status == "at_risk"


class TestOpportunityServiceGaps:
    def test_list_filters_and_pagination(self, db_session, project):
        svc = OpportunityService(db_session)
        _opp(svc, project, title="A")
        _opp(svc, project, title="B", estimated_impact="low", estimated_effort="high")
        items, total = svc.list_opportunities(project.id)
        assert total == 2
        _, t_status = svc.list_opportunities(project.id, status="draft")
        assert t_status == 2
        _, t_cat = svc.list_opportunities(project.id, category="activation")
        assert t_cat == 2
        items_p, _ = svc.list_opportunities(project.id, priority="p3_low")
        assert len(items_p) == 1  # low impact + high effort → p3_low
        page, _ = svc.list_opportunities(project.id, limit=1, offset=1)
        assert len(page) == 1

    def test_explicit_slug_conflict(self, db_session, project):
        svc = OpportunityService(db_session)
        _opp(svc, project, title="A", slug="fixed-slug")
        # auto-generated slugs dedupe with a suffix; explicit slugs conflict
        opp2 = _opp(svc, project, title="Same Title")
        assert opp2.slug != "fixed-slug"
        with pytest.raises(ConflictError, match="slug"):
            _opp(svc, project, title="B", slug="fixed-slug")

    def test_update_with_transition_recalculates_priority(
        self, db_session, project
    ):
        svc = OpportunityService(db_session)
        opp = _opp(svc, project, estimated_impact="low", estimated_effort="high")
        assert opp.priority == "p3_low"
        updated = svc.update_opportunity(
            opp.id,
            OpportunityUpdate(
                status="in_review",
                estimated_impact="critical",
                reason="promote",
            ),
            project_id=project.id,
            actor="admin",
        )
        assert updated.status == "in_review"
        assert updated.priority != "p3_low"  # recalculated from new impact

    def test_unlink_missing_association_404(self, db_session, project):
        svc = OpportunityService(db_session)
        opp = _opp(svc, project)
        rs = ResearchService(db_session)
        rec = rs.create_record(
            ResearchRecordCreate(
                title="R", source_type="manual_observation",
                observation_summary="obs",
            ),
            project_id=project.id,
        )
        with pytest.raises(NotFoundError):
            svc.unlink_research(opp.id, rec.id, project.id)


class TestResearchServiceGaps:
    def test_list_source_type_filter_and_update(self, db_session, project):
        svc = ResearchService(db_session)
        svc.create_record(
            ResearchRecordCreate(
                title="A", source_type="analytics",
                observation_summary="obs", evidence_data={"k": 1},
            ),
            project_id=project.id,
        )
        svc.create_record(
            ResearchRecordCreate(
                title="B", source_type="app_review", source_name="Store",
                source_quote="q", observation_summary="obs2",
            ),
            project_id=project.id,
        )
        items, total = svc.list_records(project.id, source_type="analytics")
        assert total == 1 and items[0].title == "A"

        rec = items[0]
        upd = svc.update_record(
            rec.id,
            ResearchRecordUpdate(title="A2", interpretation_notes="note"),
            project_id=project.id,
        )
        assert upd.title == "A2"
        assert upd.interpretation_notes == "note"

    def test_delete_linked_research_blocked(self, db_session, project):
        rs = ResearchService(db_session)
        os_ = OpportunityService(db_session)
        rec = rs.create_record(
            ResearchRecordCreate(
                title="Linked", source_type="manual_observation",
                observation_summary="obs",
            ),
            project_id=project.id,
        )
        opp = _opp(os_, project)
        os_.associate_research(
            opp.id,
            [AssociationItem(research_id=rec.id)],
            project_id=project.id,
        )
        with pytest.raises(ConflictError, match="linked"):
            rs.delete_record(rec.id, project_id=project.id)


class TestStrategyServiceGaps:
    def test_auto_slug_dedup_and_explicit_conflict(self, db_session, project):
        svc = StrategyService(db_session)
        s1 = svc.create_strategy(
            GrowthStrategyCreate(
                name="Dup Name", strategic_vision="v",
                target_audience="a", time_horizon="Q1",
            ),
            project_id=project.id, actor="admin",
        )
        s2 = svc.create_strategy(
            GrowthStrategyCreate(
                name="Dup Name", strategic_vision="v",
                target_audience="a", time_horizon="Q1",
            ),
            project_id=project.id, actor="admin",
        )
        assert s1.slug != s2.slug  # auto-dedup suffix
        with pytest.raises(ConflictError, match="slug"):
            svc.create_strategy(
                GrowthStrategyCreate(
                    name="Other", slug=s1.slug, strategic_vision="v",
                    target_audience="a", time_horizon="Q1",
                ),
                project_id=project.id, actor="admin",
            )
