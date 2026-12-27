from datetime import timedelta
from civicfix.config import CATEGORIES
from civicfix.models import db, Citizen, Incident, utcnow
from civicfix.translations import TRANSLATIONS, t, t_category, t_sub_issue, t_status


def test_all_languages_cover_english_keys_and_categories():
    en_keys = set(TRANSLATIONS["en"].keys())
    assert set(TRANSLATIONS["mr"].keys()) == en_keys
    assert set(TRANSLATIONS["hi"].keys()) == en_keys

    for cat, meta in CATEGORIES.items():
        assert f"cat_{cat}" in en_keys
        for sub_name, _ in meta["sub_issues"]:
            assert f"sub_{sub_name.lower()}" in en_keys

    # Missing key falls back to English
    assert t("nav_home", lang="zz") == "Home"
    assert t("nonexistent_key_xyz", lang="mr") == "nonexistent_key_xyz"
    assert t_category("Roads", lang="mr") == "रस्ते"
    assert t_category("Roads", lang="hi") == "सड़कें"
    assert t_sub_issue("General Roads issue", lang="mr") == "सामान्य रस्ते समस्या"
    assert t_status("Completed", lang="hi") == "पूर्ण"


def test_language_switcher_session_and_staff_stays_english(app, client, seed_users):
    # Default English
    home_en = client.get("/")
    assert home_en.status_code == 200
    assert b'lang="en"' in home_en.data
    assert b"Fix your city" in home_en.data

    # Switch to Marathi
    resp = client.post("/set-lang", data={"lang": "mr", "next": "/"}, follow_redirects=False)
    assert resp.status_code == 302
    home_mr = client.get("/")
    assert 'lang="mr"'.encode("utf-8") in home_mr.data
    assert "आपले शहर दुरुस्त करा".encode("utf-8") in home_mr.data
    assert "रस्ते".encode("utf-8") in home_mr.data

    # Switch to Hindi
    client.post("/set-lang", data={"lang": "hi", "next": "/"})
    home_hi = client.get("/")
    assert 'lang="hi"'.encode("utf-8") in home_hi.data
    assert "अपना शहर सुधारें".encode("utf-8") in home_hi.data
    assert "सड़कें".encode("utf-8") in home_hi.data

    # Invalid lang defaults safely
    client.post("/set-lang", data={"lang": "fr", "next": "/"})
    with client.session_transaction() as sess:
        assert sess["lang"] == "hi"  # unchanged

    # Staff pages stay in English even when citizen lang is Hindi
    client.post("/staff/login", data={"username": "admin", "password": "admin123"})
    dash = client.get("/staff/dashboard")
    assert dash.status_code == 200
    assert b"Operations dashboard" in dash.data


def test_db_values_and_user_text_stay_english_when_display_is_marathi(app, client):
    client.post("/set-lang", data={"lang": "mr", "next": "/"})
    client.post("/login", data={"phone": "9111111111"})
    with client.session_transaction() as sess:
        code = sess["otp_demo_code"]
    client.post("/verify-otp", data={"otp": code})

    # Report page keeps English data-category attribute values while displaying Marathi labels
    report_page = client.get("/report")
    assert report_page.status_code == 200
    assert b'data-category="Roads"' in report_page.data
    assert "रस्ते".encode("utf-8") in report_page.data

    custom_desc = "Unique English pothole description near Metro Pillar 42."
    sub = client.post("/report/submit", data={
        "category": "Roads",
        "sub_issue": "pothole (main road)",
        "description": custom_desc,
        "address": "JM Road, Pune",
        "latitude": "18.5314",
        "longitude": "73.8446",
    })
    assert sub.status_code == 200
    with app.app_context():
        inc = Incident.query.filter_by(address="JM Road, Pune").one()
        assert inc.category == "Roads"
        assert inc.sub_issue == "pothole (main road)"
        assert inc.status == "Reported"
        assert inc.description == custom_desc
        track_code = inc.code

    track = client.get(f"/track/{track_code}")
    assert track.status_code == 200
    assert "खड्डा (मुख्य रस्ता)".encode("utf-8") in track.data
    assert "JM Road, Pune".encode("utf-8") in track.data
