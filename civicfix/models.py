from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import UniqueConstraint

db = SQLAlchemy()


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    department = db.Column(db.String(20), nullable=True)
    display_name = db.Column(db.String(120), nullable=False)


class Incident(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    category = db.Column(db.String(30), nullable=False)
    sub_issue = db.Column(db.String(100), nullable=False)
    department = db.Column(db.String(20), nullable=False)
    description = db.Column(db.Text, nullable=False)
    tier = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="Reported")
    address = db.Column(db.String(255), nullable=False)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    photo_url = db.Column(db.String(500), nullable=True)
    video_url = db.Column(db.String(500), nullable=True)
    reporter_name = db.Column(db.String(120), nullable=True)
    reporter_phone = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    verified_at = db.Column(db.DateTime, nullable=True)
    estimated_completion = db.Column(db.DateTime, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    completion_photo_url = db.Column(db.String(500), nullable=True)
    completion_note = db.Column(db.Text, nullable=True)
    rejected_reason = db.Column(db.Text, nullable=True)


class StatusEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("incident.id"), nullable=False)
    status = db.Column(db.String(30), nullable=False)
    note = db.Column(db.Text, nullable=True)
    actor = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class Resource(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    type = db.Column(db.String(80), nullable=False)
    department = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="available")


class Assignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("incident.id"), nullable=False)
    resource_id = db.Column(db.Integer, db.ForeignKey("resource.id"), nullable=False)
    assigned_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    released_at = db.Column(db.DateTime, nullable=True)
