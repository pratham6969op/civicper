from datetime import timedelta
from civicfix.models import db, Citizen, Incident, StatusEvent, WorkRating, utcnow


def _otp_login(client, phone):
    client.post("/login", data={"phone": phone})
    with client.session_transaction() as sess:
        code = sess["otp_demo_code"]
    client.post("/verify-otp", data={"otp": code})
    with client.application.app_context():
        return Citizen.query.filter_by(phone=phone).one().id


def _create_completed_incident(app, citizen_id, code="CIV-R1", status="Completed", citizen_score=9.5):
    now = utcnow()
    with app.app_context():
        inc = Incident(
            code=code,
            category="Roads",
            sub_issue="pothole (main road)",
            department="roads",
            description="Big pothole right near the college gate.",
            tier="high",
            status=status,
            address="FC Road, Pune",
            latitude=18.52,
            longitude=73.84,
            citizen_id=citizen_id,
            citizen_score=citizen_score,
            created_at=now - timedelta(hours=5),
            estimated_completion=now + timedelta(hours=7),
            completed_at=now if status == "Completed" else None,
        )
        db.session.add(inc)
        db.session.commit()
        return inc.id


def test_only_owner_can_rate_completed_ticket(app, client):
    owner_id = _otp_login(client, "9000000001")
    _create_completed_incident(app, owner_id, code="CIV-OWN1")

    # Log in as a different citizen
    client.post("/logout")
    _otp_login(client, "9000000002")

    # Rating form should not be visible to non-owner
    page = client.get("/track/CIV-OWN1")
    assert page.status_code == 200
    assert b"Rate completed work" not in page.data

    # Server enforces ownership
    resp = client.post("/track/CIV-OWN1/rate", data={"was_fixed": "yes", "stars": "5"})
    assert resp.status_code == 403
    with app.app_context():
        assert WorkRating.query.count() == 0


def test_cannot_rate_incomplete_ticket(app, client):
    owner_id = _otp_login(client, "9000000010")
    _create_completed_incident(app, owner_id, code="CIV-OPEN", status="Reported")

    resp = client.post("/track/CIV-OPEN/rate", data={"was_fixed": "yes", "stars": "4"}, follow_redirects=True)
    assert resp.status_code == 200
    with app.app_context():
        assert WorkRating.query.count() == 0


def test_yes_rating_saved_once_and_preserves_citizen_score(app, client, seed_users):
    owner_id = _otp_login(client, "9000000020")
    _create_completed_incident(app, owner_id, code="CIV-YES", citizen_score=9.5)

    track_page = client.get("/track/CIV-YES")
    assert b"Rate completed work" in track_page.data

    resp = client.post(
        "/track/CIV-YES/rate",
        data={"was_fixed": "yes", "stars": "5", "comment": "Smooth patch, thank you!"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Issue confirmed fixed" in resp.data

    # Duplicate attempt blocked
    resp2 = client.post(
        "/track/CIV-YES/rate",
        data={"was_fixed": "no", "stars": "1"},
        follow_redirects=True,
    )
    assert resp2.status_code == 200

    with app.app_context():
        inc = Incident.query.filter_by(code="CIV-YES").one()
        assert inc.citizen_score == 9.5  # never overwritten
        assert inc.needs_super_admin_review is False
        wr = WorkRating.query.filter_by(incident_id=inc.id).all()
        assert len(wr) == 1
        assert wr[0].was_fixed is True
        assert wr[0].stars == 5
        assert wr[0].comment == "Smooth patch, thank you!"

    # Visible on staff incident page & public /credibility
    client.post("/staff/login", data={"username": "admin", "password": "admin123"})
    staff_inc = client.get("/staff/incidents/CIV-YES")
    assert staff_inc.status_code == 200
    assert b"Fixed: Yes" in staff_inc.data
    assert b"Smooth patch, thank you!" in staff_inc.data

    cred_page = client.get("/credibility")
    assert cred_page.status_code == 200
    assert b"5.0/5" in cred_page.data or b"5.0" in cred_page.data


def test_no_rating_flags_super_admin_without_reopening(app, client, seed_users):
    owner_id = _otp_login(client, "9000000030")
    _create_completed_incident(app, owner_id, code="CIV-NO", citizen_score=8.0)

    resp = client.post(
        "/track/CIV-NO/rate",
        data={"was_fixed": "no", "stars": "1", "comment": "Pothole is still there!"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Flagged for super admin review" in resp.data

    with app.app_context():
        inc = Incident.query.filter_by(code="CIV-NO").one()
        assert inc.status == "Completed"  # must NOT reopen automatically
        assert inc.needs_super_admin_review is True
        assert inc.citizen_score == 8.0
        ev = StatusEvent.query.filter_by(incident_id=inc.id, status="Not Fixed Flagged").first()
        assert ev is not None
        assert "Pothole is still there!" in ev.note

    # Flagged on super admin dashboard
    client.post("/staff/login", data={"username": "admin", "password": "admin123"})
    dash = client.get("/staff/dashboard")
    assert dash.status_code == 200
    assert b"Super admin review needed" in dash.data
    assert b"Review: Not fixed" in dash.data

    flagged = client.get("/staff/dashboard?review=1")
    assert flagged.status_code == 200
    assert b"CIV-NO" in flagged.data
