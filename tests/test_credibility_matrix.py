"""Broad category and performance matrix for credibility scoring.

Each category/performance combination is exercised with 50 distinct timing
and evidence cases: 11 categories x 2 profiles x 50 = 1,100 cases.
"""
from datetime import timedelta

import pytest

from civicfix.config import CATEGORIES
from civicfix.credibility import record_incident_scores, score_admin, score_citizen, score_team
from civicfix.models import (Assignment, Citizen, CredibilityEvent, Incident, Resource,
                             User, db, utcnow)
from civicfix.priority import classify


@pytest.mark.parametrize("category", tuple(CATEGORIES))
@pytest.mark.parametrize("performance", ("good", "bad"))
@pytest.mark.parametrize("case", range(50))
def test_category_admin_team_citizen_performance_matrix(app, category, performance, case):
    """Exercise reporting evidence, admin handling, team timing, and completion proof."""
    cfg = CATEGORIES[category]
    sub_issue, base_tier = cfg["sub_issues"][case % len(cfg["sub_issues"])]
    now = utcnow()
    good = performance == "good"

    # Give each participant an established, midrange rating before this job.
    # The new incident must be persisted and folded into their rolling average.
    admin = User(username=f"{category}-{performance}-{case}", password_hash="test",
                 role="department", department=cfg["department"], display_name="Test Admin")
    team = Resource(name=f"{category} Response {case}", type="crew",
                    department=cfg["department"], status="busy")
    citizen = Citizen(phone=f"9{case:09d}", name="Test Reporter", reports_count=1)
    db.session.add_all([admin, team, citizen])
    db.session.flush()
    prior = Incident(
        code=f"OLD-{case:03}-{performance[0]}-{len(category):02}",
        category=category, sub_issue=sub_issue, department=cfg["department"],
        description="Prior scored civic incident", tier=base_tier, status="Completed",
        address="Pune", estimated_completion=now,
    )
    db.session.add(prior)
    db.session.flush()
    for actor_type, actor_id in (("admin", admin.id), ("team", team.id),
                                 ("citizen", citizen.id)):
        db.session.add(CredibilityEvent(
            incident_id=prior.id, actor_type=actor_type, actor_id=actor_id,
            score=6.0, max_score=10.0, breakdown_json="[]", summary="Prior average",
        ))
    db.session.flush()

    # Vary elapsed times across each set while keeping good cases inside the
    # category SLA and bad cases well outside it.
    elapsed = (case % 50) / 100 if good else 24 + (case % 50)
    created = now - timedelta(hours=elapsed + 3)
    assigned = now - timedelta(hours=2)
    arrived = assigned + timedelta(minutes=20 if good else 20 * 24)
    eta = now + timedelta(hours=2) if good else now - timedelta(hours=12)
    incident = Incident(
        code=f"CIV-{case:03}-{performance[0]}-{len(category):02}",
        category=category,
        sub_issue=sub_issue,
        department=cfg["department"],
        description=("Clear location and details explain the civic issue adequately."
                     if good else "bad"),
        tier=base_tier,
        status="Completed",
        address="Pune",
        citizen_id=citizen.id,
        handled_by_id=admin.id,
        latitude=18.52 if good else None,
        longitude=73.85 if good else None,
        photo_url="citizen-before.jpg" if good else None,
        completion_photo_url="team-after.jpg" if good else None,
        completion_note="Work verified and site cleared." if good else None,
        created_at=created,
        inspection_dispatched_at=created + timedelta(minutes=20 if good else 24 * 60),
        verified_at=created + timedelta(hours=1),
        assigned_at=assigned if good else created + timedelta(hours=20),
        arrived_at=arrived if good else None,
        work_updates_count=2 if good else 0,
        original_estimated_completion=eta,
        estimated_completion=eta,
        completed_at=now if good else now + timedelta(hours=8),
    )
    db.session.add(incident)
    db.session.flush()
    assignment = Assignment(incident_id=incident.id, resource_id=team.id,
                            assigned_at=incident.assigned_at or now,
                            arrived_at=incident.arrived_at)
    db.session.add(assignment)
    db.session.flush()

    admin_score, admin_breakdown, _ = score_admin(incident)
    team_score, team_breakdown, _ = score_team(incident)
    citizen_score, citizen_breakdown, _ = score_citizen(incident)

    assert 0 <= admin_score <= 10
    assert 0 <= team_score <= 10
    assert 0 <= citizen_score <= 10
    assert len(admin_breakdown) == 5
    assert len(team_breakdown) == 3
    assert len(citizen_breakdown) == 4
    if good:
        assert admin_score >= 8.5
        assert team_score >= 8.5
        assert citizen_score >= 9
    else:
        assert admin_score < 5
        assert team_score < 5
        assert citizen_score < 8

    record_incident_scores(incident, admin_user=admin)
    db.session.flush()
    for actor, score in ((admin, admin_score), (team, team_score),
                         (citizen, citizen_score)):
        assert actor.rating_count == 2
        assert actor.avg_rating == round((6.0 + score) / 2, 2)
    assert CredibilityEvent.query.filter_by(incident_id=incident.id).count() == 3

    # Every configured report type keeps a valid priority classification.
    tier, hours = classify(category, sub_issue, incident.description)
    assert tier in {"low", "medium", "high", "critical"}
    assert hours > 0
