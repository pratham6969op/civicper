from datetime import datetime, timedelta
from flask import session
from civicfix.models import db, User, Incident, StatusEvent
from civicfix.priority import estimated_completion
from werkzeug.security import generate_password_hash


def create_incident(app, department="electricity", status="Reported"):
    with app.app_context():
        i = Incident(code="CIV-TEST", category="Electricity", sub_issue="streetlight not working",
                     department=department, description="Streetlight not working at night",
                     tier="medium", status=status, address="Pune",
                     latitude=18.52, longitude=73.85, created_at=datetime.utcnow(),
                     estimated_completion=datetime.utcnow() + timedelta(hours=36))
        db.session.add(i)
        db.session.commit()
        return i.id


def login(client, username):
    passwords = {"admin": "admin123", "water": "water123"}
    password = passwords[username]
    return client.post("/staff/login", data={"username": username, "password": password})


def citizen_otp_login(client, phone="9876500001"):
    client.post("/login", data={"phone": phone})
    with client.session_transaction() as sess:
        code = sess["otp_demo_code"]
    client.post("/verify-otp", data={"otp": code})


def test_department_scoping(app, client, seed_users):
    incident_id = create_incident(app)
    with client.application.app_context():
        pass
    login(client, "water")
    response = client.get("/staff/incidents/CIV-TEST")
    assert response.status_code == 403


def test_super_admin_scope(app, client, seed_users):
    create_incident(app)
    login(client, "admin")
    response = client.get("/staff/incidents/CIV-TEST")
    assert response.status_code == 200


def test_cannot_assign_before_verify(app, client, seed_users):
    incident_id = create_incident(app, department="water")
    login(client, "water")
    response = client.post("/staff/incidents/CIV-TEST",
                           data={"_csrf_token": "unused", "action": "assign", "resource_ids": ["1"]})
    assert response.status_code == 400


def test_cannot_complete_without_photo(app, client, seed_users):
    incident_id = create_incident(app, department="water", status="Work In Progress")
    login(client, "water")
    response = client.post("/staff/incidents/CIV-TEST",
                           data={"_csrf_token": "unused", "action": "complete"},
                           content_type="multipart/form-data")
    assert response.status_code == 400


def test_citizen_submission_reaches_confirmation(app, client):
    citizen_otp_login(client)
    response = client.post("/report/submit", data={
        "_csrf_token": "unused",
        "category": "Traffic",
        "sub_issue": "traffic signal not working",
        "description": "Traffic signal has not worked since yesterday.",
        "address": "JM Road, Pune",
        "latitude": "18.5314",
        "longitude": "73.8446",
    })
    assert response.status_code == 200
    assert b"Report submitted" in response.data
    with app.app_context():
        incident = Incident.query.filter_by(address="JM Road, Pune").one()
        assert incident.code.startswith("CIV-")
        assert len(incident.code) <= 20


def test_citizen_submission_without_sub_issue_allowed(app, client):
    citizen_otp_login(client)
    response = client.post("/report/submit", data={
        "_csrf_token": "unused",
        "category": "Roads",
        "sub_issue": "",
        "description": "Road surface has several cracks near the crossing.",
        "address": "Baner, Pune",
        "latitude": "bad-lat",
        "longitude": "",
    })
    assert response.status_code == 200
    with app.app_context():
        incident = Incident.query.filter_by(address="Baner, Pune").one()
        assert incident.sub_issue == "General Roads issue"
        assert incident.department == "roads"
        assert incident.tier == "medium"
        assert incident.latitude is None


def test_citizen_submission_invalid_sub_issue_rejected(app, client):
    citizen_otp_login(client)
    response = client.post("/report/submit", data={
        "_csrf_token": "unused",
        "category": "Roads",
        "sub_issue": "not-a-real-sub-issue",
        "description": "Road surface has several cracks near the crossing.",
        "address": "Baner, Pune",
    })
    assert response.status_code == 400


def test_public_and_staff_pages_render(app, client, seed_users):
    assert client.get("/").status_code == 200
    assert client.get("/credibility").status_code == 200
    assert client.get("/login").status_code == 200
    assert client.get("/report").status_code == 302  # requires citizen OTP login
    citizen_otp_login(client)
    assert client.get("/report").status_code == 200
    assert client.get("/report?category=Roads").status_code == 200
    assert client.get("/account").status_code == 200
    assert client.get("/track").status_code == 200
    assert client.get("/staff/login").status_code == 200
    create_incident(app, department="water")
    login(client, "admin")
    assert client.get("/staff/dashboard").status_code == 200
    assert client.get("/staff/credibility").status_code == 200
    assert client.get("/staff/resources").status_code == 200
    assert client.get("/staff/incidents/CIV-TEST").status_code == 200
