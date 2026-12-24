"""Broad category and performance matrix for credibility scoring.

Each category/performance combination is exercised with 50 distinct timing
and evidence cases: 11 categories x 2 profiles x 50 = 1,100 cases.
"""
from datetime import timedelta

import pytest

from civicfix.config import CATEGORIES
from civicfix.credibility import score_admin, score_citizen, score_team
from civicfix.models import Incident, utcnow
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

    # Every configured report type keeps a valid priority classification.
    tier, hours = classify(category, sub_issue, incident.description)
    assert tier in {"low", "medium", "high", "critical"}
    assert hours > 0
