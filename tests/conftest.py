import pytest
from civicfix import create_app
from civicfix.models import db, User, Incident
from werkzeug.security import generate_password_hash


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SQLALCHEMY_ENGINE_OPTIONS": {},
        "WTF_CSRF_ENABLED": False,
    })
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def seed_users(app):
    with app.app_context():
        db.session.add(User(username="admin", password_hash=generate_password_hash("admin123"),
                            role="super_admin", department=None, display_name="Admin"))
        db.session.add(User(username="water", password_hash=generate_password_hash("water123"),
                            role="department", department="water", display_name="Water"))
        db.session.commit()
