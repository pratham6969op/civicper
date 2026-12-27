from datetime import timedelta
from civicfix.duplicates import haversine_meters
from civicfix.models import db, Citizen, Incident, StatusEvent, TicketSupport, utcnow


def _otp_login(client, phone):
    client.post("/login", data={"phone": phone})
    with client.session_transaction() as sess:
        code = sess["otp_demo_code"]
    client.post("/verify-otp", data={"otp": code})
    with client.application.app_context():
        return Citizen.query.filter_by(phone=phone).one().id


def _make_open(app, code, category="Roads", sub_issue="pothole (minor)",
               status="Reported", tier="medium", lat=18.5314, lon=73.8446,
               citizen_id=None, eta_hours=36):
    now = utcnow()
    with app.app_context():
        inc = Incident(
            code=code,
            category=category,
            sub_issue=sub_issue,
            department="roads" if category == "Roads" else "water",
            description="Private citizen description that must not leak.",
            tier=tier,
            status=status,
            address="JM Road, Pune",
            latitude=lat,
            longitude=lon,
            photo_url="https://example.com/private.jpg",
            reporter_name="Secret Name",
            reporter_phone="9999988888",
            citizen_id=citizen_id,
            created_at=now,
            original_estimated_completion=now + timedelta(hours=eta_hours),
            estimated_completion=now + timedelta(hours=eta_hours),
        )
        db.session.add(inc)
        db.session.commit()
        return inc.id


def test_haversine_distance():
    assert haversine_meters(18.5314, 73.8446, 18.5314, 73.8446) == 0.0
    # ~0.00027 deg latitude is ~30m
    d30 = haversine_meters(18.5314, 73.8446, 18.53167, 73.8446)
    assert 25 <= d30 <= 35
    # ~0.001 deg latitude is ~111m (> 50m)
    d111 = haversine_meters(18.5314, 73.8446, 18.5324, 73.8446)
    assert d111 > 100


def test_duplicate_api_filters_limits_and_hides_pii(app, client):
    # 4 open Roads tickets within 50m (should return closest 3 only)
    _make_open(app, "CIV-D1", lat=18.53140, lon=73.84460)
    _make_open(app, "CIV-D2", lat=18.53150, lon=73.84460)
    _make_open(app, "CIV-D3", lat=18.53160, lon=73.84460)
    _make_open(app, "CIV-D4", lat=18.53170, lon=73.84460)
    # Excluded: Completed, Rejected, wrong category, too far (>50m)
    _make_open(app, "CIV-DONE", status="Completed", lat=18.53141, lon=73.84460)
    _make_open(app, "CIV-REJ", status="Rejected", lat=18.53141, lon=73.84460)
    _make_open(app, "CIV-WAT", category="Water", lat=18.53141, lon=73.84460)
    _make_open(app, "CIV-FAR", lat=18.53250, lon=73.84460)

    res = client.get("/api/duplicates?category=Roads&lat=18.53140&lon=73.84460")
    assert res.status_code == 200
    matches = res.get_json()["matches"]
    assert len(matches) == 3
    codes = [m["code"] for m in matches]
    assert codes == ["CIV-D1", "CIV-D2", "CIV-D3"]

    # Ensure zero PII, descriptions, or photos leak
    forbidden = {"reporter_name", "reporter_phone", "description", "photo_url"}
    for m in matches:
        assert forbidden.isdisjoint(m.keys())
        assert {"code", "sub_issue", "status", "distance_m", "reported_date"}.issubset(m.keys())

    # Missing or bad location fails open cleanly
    assert client.get("/api/duplicates?category=Roads").get_json() == {"matches": []}
    assert client.get("/api/duplicates?category=Roads&lat=abc&lon=73.8").get_json() == {"matches": []}


def test_support_requires_otp_blocks_owner_and_escalates_once_at_three(app, client, seed_users):
    # Create owner + ticket (medium, 36h ETA)
    owner_id = _otp_login(client, "9100000001")
    _make_open(app, "CIV-SUP", tier="medium", citizen_id=owner_id, eta_hours=36)
    client.post("/logout")

    # Unauthenticated support redirects to OTP login
    unauth = client.post("/incidents/CIV-SUP/support")
    assert unauth.status_code == 302
    assert "/login" in unauth.headers["Location"]

    # Original reporter cannot support own ticket
    _otp_login(client, "9100000001")
    own_resp = client.post("/incidents/CIV-SUP/support")
    assert own_resp.status_code == 403
    client.post("/logout")

    # Supporter 1 (and duplicate attempt)
    _otp_login(client, "9100000002")
    assert client.post("/incidents/CIV-SUP/support").status_code == 302
    client.post("/incidents/CIV-SUP/support")  # duplicate blocked
    with app.app_context():
        assert TicketSupport.query.count() == 1
        assert Incident.query.filter_by(code="CIV-SUP").one().tier == "medium"

    # Supporter 1 sees ticket on /account
    acct = client.get("/account")
    assert acct.status_code == 200
    assert b"CIV-SUP" in acct.data
    client.post("/logout")

    # Supporter 2 -> still medium
    _otp_login(client, "9100000003")
    client.post("/incidents/CIV-SUP/support")
    with app.app_context():
        inc = Incident.query.filter_by(code="CIV-SUP").one()
        assert inc.tier == "medium"
        eta_before = inc.estimated_completion
    client.post("/logout")

    # Supporter 3 -> escalates medium -> high ONCE and never pushes ETA later
    _otp_login(client, "9100000004")
    client.post("/incidents/CIV-SUP/support")
    with app.app_context():
        inc = Incident.query.filter_by(code="CIV-SUP").one()
        assert inc.tier == "high"
        assert inc.priority_escalated_by_support is True
        assert inc.estimated_completion <= eta_before
        ev = StatusEvent.query.filter_by(incident_id=inc.id, status="Priority Escalated").first()
        assert ev is not None
    client.post("/logout")

    # Supporter 4 -> does NOT escalate a second time (stays high, not critical)
    _otp_login(client, "9100000005")
    client.post("/incidents/CIV-SUP/support")
    with app.app_context():
        inc = Incident.query.filter_by(code="CIV-SUP").one()
        assert inc.tier == "high"
        assert TicketSupport.query.filter_by(incident_id=inc.id).count() == 4
        assert StatusEvent.query.filter_by(incident_id=inc.id, status="Priority Escalated").count() == 1

    # Supporter count visible on ticket & staff dashboard
    track = client.get("/track/CIV-SUP")
    assert track.status_code == 200
    assert b"4 supporters" in track.data

    client.post("/staff/login", data={"username": "admin", "password": "admin123"})
    dash = client.get("/staff/dashboard")
    assert dash.status_code == 200
    assert b"CIV-SUP" in dash.data
    assert b"4" in dash.data
    assert b"Supporters" in dash.data


def test_escalation_never_pushes_eta_later(app, client):
    now = utcnow()
    with app.app_context():
        # Ticket already has a very tight 2-hour ETA despite being "medium"
        inc = Incident(
            code="CIV-TIGHT",
            category="Roads",
            sub_issue="pothole (minor)",
            department="roads",
            description="Already expedited pothole case with tight deadline.",
            tier="medium",
            status="Reported",
            address="FC Road, Pune",
            latitude=18.52,
            longitude=73.84,
            created_at=now,
            original_estimated_completion=now + timedelta(hours=2),
            estimated_completion=now + timedelta(hours=2),
        )
        db.session.add(inc)
        db.session.commit()
        tight_eta = inc.estimated_completion

    for phone in ("9200000001", "9200000002", "9200000003"):
        _otp_login(client, phone)
        client.post("/incidents/CIV-TIGHT/support")
        client.post("/logout")

    with app.app_context():
        inc = Incident.query.filter_by(code="CIV-TIGHT").one()
        assert inc.tier == "high"
        assert inc.estimated_completion == tight_eta  # must NOT push later to +12h
