from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    department = db.Column(db.String(20), nullable=True)
    display_name = db.Column(db.String(120), nullable=False)
    avg_rating = db.Column(db.Float, nullable=True)
    rating_count = db.Column(db.Integer, nullable=False, default=0)


class Citizen(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(15), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_login_at = db.Column(db.DateTime, nullable=True)
    avg_rating = db.Column(db.Float, nullable=True)
    rating_count = db.Column(db.Integer, nullable=False, default=0)
    reports_count = db.Column(db.Integer, nullable=False, default=0)
    false_reports_count = db.Column(db.Integer, nullable=False, default=0)


class OtpCode(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(15), nullable=False, index=True)
    code_hash = db.Column(db.String(255), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    used = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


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
    citizen_id = db.Column(db.Integer, db.ForeignKey("citizen.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    inspection_dispatched_at = db.Column(db.DateTime, nullable=True)
    inspection_team_name = db.Column(db.String(120), nullable=True)
    verified_at = db.Column(db.DateTime, nullable=True)
    assigned_at = db.Column(db.DateTime, nullable=True)
    arrived_at = db.Column(db.DateTime, nullable=True)
    original_estimated_completion = db.Column(db.DateTime, nullable=True)
    estimated_completion = db.Column(db.DateTime, nullable=False)
    extension_count = db.Column(db.Integer, nullable=False, default=0)
    extension_reason = db.Column(db.Text, nullable=True)
    work_updates_count = db.Column(db.Integer, nullable=False, default=0)
    completed_at = db.Column(db.DateTime, nullable=True)
    completion_photo_url = db.Column(db.String(500), nullable=True)
    completion_note = db.Column(db.Text, nullable=True)
    rejected_reason = db.Column(db.Text, nullable=True)
    rejection_type = db.Column(db.String(20), nullable=True)  # "false" | "duplicate" | "other"
    handled_by_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    admin_score = db.Column(db.Float, nullable=True)
    team_score = db.Column(db.Float, nullable=True)
    citizen_score = db.Column(db.Float, nullable=True)
    scored_at = db.Column(db.DateTime, nullable=True)
    needs_super_admin_review = db.Column(db.Boolean, nullable=False, default=False)
    priority_escalated_by_support = db.Column(db.Boolean, nullable=False, default=False)


class TicketSupport(db.Model):
    __table_args__ = (
        db.UniqueConstraint("incident_id", "citizen_id", name="uq_ticket_support_incident_citizen"),
    )
    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("incident.id"), nullable=False, index=True)
    citizen_id = db.Column(db.Integer, db.ForeignKey("citizen.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class WorkRating(db.Model):
    __table_args__ = (
        db.CheckConstraint("stars >= 1 AND stars <= 5", name="ck_work_rating_stars"),
    )
    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("incident.id"), nullable=False, unique=True, index=True)
    citizen_id = db.Column(db.Integer, db.ForeignKey("citizen.id"), nullable=False, index=True)
    was_fixed = db.Column(db.Boolean, nullable=False)
    stars = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class StatusEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("incident.id"), nullable=False)
    status = db.Column(db.String(30), nullable=False)
    note = db.Column(db.Text, nullable=True)
    actor = db.Column(db.String(120), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Resource(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    type = db.Column(db.String(80), nullable=False)
    department = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="available")
    avg_rating = db.Column(db.Float, nullable=True)
    rating_count = db.Column(db.Integer, nullable=False, default=0)


class Assignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("incident.id"), nullable=False)
    resource_id = db.Column(db.Integer, db.ForeignKey("resource.id"), nullable=False)
    assigned_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    arrived_at = db.Column(db.DateTime, nullable=True)
    released_at = db.Column(db.DateTime, nullable=True)
    team_score = db.Column(db.Float, nullable=True)


class CredibilityEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey("incident.id"), nullable=False, index=True)
    actor_type = db.Column(db.String(20), nullable=False, index=True)  # "admin" | "team" | "citizen"
    actor_id = db.Column(db.Integer, nullable=False, index=True)
    score = db.Column(db.Float, nullable=False)
    max_score = db.Column(db.Float, nullable=False, default=10.0)
    breakdown_json = db.Column(db.Text, nullable=True)
    summary = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
