from datetime import timedelta
from io import BytesIO
from civicfix.models import db, User, Citizen, Resource, Incident, Assignment, CredibilityEvent, utcnow
from civicfix.credibility import score_admin, score_team, score_citizen, record_incident_scores
from werkzeug.security import generate_password_hash


def _make_incident(app, **overrides):
    now = utcnow()
    defaults = dict(
        code="CIV-CR1",
        category="Roads",
        sub_issue="pothole (main road)",
        department="roads",
        description="Large dangerous pothole blocking the left lane near the bus stop.",
        tier="high",
        status="Completed",
        address="JM Road, Pune",
        latitude=18.53,
        longitude=73.84,
        photo_url="https://example.com/before.jpg",
        completion_photo_url="https://example.com/after.jpg",
        completion_note="Filled and compacted cleanly.",
        created_at=now - timedelta(hours=6),
        inspection_dispatched_at=now - timedelta(hours=5, minutes=30),
        verified_at=now - timedelta(hours=5),
        assigned_at=now - timedelta(hours=4, minutes=55),
        arrived_at=now - timedelta(hours=4),
        work_updates_count=2,
        original_estimated_completion=now + timedelta(hours=2),
        estimated_completion=now + timedelta(hours=2),
        completed_at=now - timedelta(hours=1),
    )
    defaults.update(overrides)
    inc = Incident(**defaults)
    db.session.add(inc)
    db.session.flush()
    return inc


def test_perfect_admin_and_citizen_scores(app):
    with app.app_context():
        inc = _make_incident(app)
        a_score, _, _ = score_admin(inc)
        c_score, _, _ = score_citizen(inc)
        t_score, _, _ = score_team(inc)
        assert a_score == 10.0
        assert c_score == 10.0
        assert t_score == 10.0


def test_admin_consequences_for_skipping_check_and_silent_late(app):
    with app.app_context():
        now = utcnow()
        inc = _make_incident(
            app,
            code="CIV-LATE",
            inspection_dispatched_at=None,  # skipped checking team
            assigned_at=now - timedelta(hours=1),  # delayed 4h after verified
            work_updates_count=0,
            original_estimated_completion=now - timedelta(hours=3),  # missed silently
            estimated_completion=now - timedelta(hours=3),
            completed_at=now,
            completion_photo_url=None,
            completion_note="",
        )
        a_score, breakdown, _ = score_admin(inc)
        assert a_score < 5.0  # Accountability Alert range
        assert len(breakdown) == 5


def test_proactive_extension_honesty_credit(app):
    with app.app_context():
        now = utcnow()
        inc = _make_incident(
            app,
            code="CIV-EXT",
            original_estimated_completion=now - timedelta(hours=2),
            estimated_completion=now + timedelta(hours=2),
            extension_count=1,
            extension_reason="Heavy monsoon rain delayed asphalt curing",
            completed_at=now,
        )
        a_score, breakdown, _ = score_admin(inc)
        honesty = next(b for b in breakdown if b["label"] == "Deadline honesty")
        assert honesty["points"] == 0.75
        assert a_score == 9.8 or a_score == 9.7


def test_false_citizen_report_penalized_and_duplicate_fair(app):
    with app.app_context():
        false_inc = _make_incident(
            app,
            code="CIV-FALSE",
            status="Rejected",
            rejection_type="false",
            rejected_reason="No issue found at pinned site",
        )
        dup_inc = _make_incident(
            app,
            code="CIV-DUP",
            status="Rejected",
            rejection_type="duplicate",
            rejected_reason="Already reported as CIV-0001",
        )
        f_score, _, _ = score_citizen(false_inc)
        d_score, _, _ = score_citizen(dup_inc)
        assert f_score <= 2.0
        assert d_score == 8.0


def test_record_scores_updates_all_rolling_averages(app):
    with app.app_context():
        admin = User(username="roads", password_hash=generate_password_hash("roads123"),
                     role="department", department="roads", display_name="Roads Dept")
        team = Resource(name="Crew 1", type="crew", department="roads", status="busy")
        cit = Citizen(phone="9876543210", name="Test Citizen", reports_count=1)
        db.session.add_all([admin, team, cit])
        db.session.flush()

        inc = _make_incident(app, citizen_id=cit.id, handled_by_id=admin.id)
        db.session.add(Assignment(incident_id=inc.id, resource_id=team.id,
                                  assigned_at=inc.assigned_at, arrived_at=inc.arrived_at))
        db.session.flush()
        record_incident_scores(inc, admin_user=admin)
        db.session.commit()

        assert admin.avg_rating == 10.0 and admin.rating_count == 1
        assert team.avg_rating == 10.0 and team.rating_count == 1
        assert cit.avg_rating == 10.0 and cit.rating_count == 1
        assert CredibilityEvent.query.filter_by(incident_id=inc.id).count() == 3


def test_otp_login_and_credibility_workflow_routes(app, client, seed_users):
    # /report redirects to OTP login when not logged in as citizen
    assert client.get("/report").status_code == 302
    assert "/login" in client.get("/report").headers["Location"]

    # Request OTP -> demo code stored in session
    resp = client.post("/login", data={"phone": "9876543210"}, follow_redirects=False)
    assert resp.status_code == 302
    with client.session_transaction() as sess:
        demo_code = sess["otp_demo_code"]
    assert len(demo_code) == 6

    # Verify OTP -> accesses /report and /account
    resp = client.post("/verify-otp", data={"otp": demo_code}, follow_redirects=False)
    assert resp.status_code == 302
    assert client.get("/report").status_code == 200
    assert client.get("/account").status_code == 200
    assert client.get("/credibility").status_code == 200

    # Super admin oversight accessible to admin, 403 to department user
    client.post("/staff/login", data={"username": "water", "password": "water123"})
    assert client.get("/staff/credibility").status_code == 403
    client.post("/staff/login", data={"username": "admin", "password": "admin123"})
    assert client.get("/staff/credibility").status_code == 200

    # Full inspection -> simultaneous assign -> start -> update -> extend -> complete
    with app.app_context():
        r = Resource(name="Road Crew A", type="crew", department="roads", status="available")
        db.session.add(r)
        db.session.commit()
        rid = r.id

    client.post("/report/submit", data={
        "_csrf_token": "unused",
        "category": "Roads",
        "sub_issue": "",
        "description": "Deep crater near Kothrud bus stand slowing traffic badly.",
        "address": "Kothrud, Pune",
        "latitude": "18.5074",
        "longitude": "73.8077",
    })
    with app.app_context():
        inc = Incident.query.filter_by(address="Kothrud, Pune").one()
        code = inc.code

    assert client.post(f"/staff/incidents/{code}", data={
        "action": "dispatch_inspection",
        "inspection_team_name": "Roads Checking Squad",
    }).status_code == 302
    assert client.post(f"/staff/incidents/{code}", data={
        "action": "confirm_and_assign",
        "verify_note": "Confirmed on site",
        "resource_ids": [str(rid)],
    }).status_code == 302
    assert client.post(f"/staff/incidents/{code}", data={"action": "start"}).status_code == 302
    assert client.post(f"/staff/incidents/{code}", data={
        "action": "update", "update_note": "Cold mix laying in progress",
    }).status_code == 302
    assert client.post(f"/staff/incidents/{code}", data={
        "action": "extend", "extension_hours": "2", "extension_reason": "Traffic clearance delay",
    }).status_code == 302
    assert client.post(
        f"/staff/incidents/{code}",
        data={
            "action": "complete",
            "completion_note": "Patch finished and rolled smooth",
            "completion_photo": (BytesIO(b"fake-jpg"), "done.jpg"),
        },
        content_type="multipart/form-data",
    ).status_code == 302

    with app.app_context():
        inc = Incident.query.filter_by(code=code).one()
        assert inc.status == "Completed"
        assert inc.extension_count == 1
        assert inc.work_updates_count == 1
        assert inc.citizen_score is not None
        assert inc.team_score is not None
