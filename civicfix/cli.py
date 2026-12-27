from datetime import timedelta
import click
from werkzeug.security import generate_password_hash
from sqlalchemy.engine import make_url
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from .models import (
    db, User, Citizen, Resource, Incident, StatusEvent, Assignment, utcnow
)
from .priority import classify
from .credibility import record_incident_scores


def _ensure_missing_columns():
    """Add new columns to pre-existing SQLite/Postgres tables without losing data."""
    inspector = inspect(db.engine)
    dialect = db.engine.dialect.name
    ts_type = "TIMESTAMP" if dialect == "postgresql" else "DATETIME"
    float_type = "DOUBLE PRECISION" if dialect == "postgresql" else "REAL"
    bool_false_def = "BOOLEAN NOT NULL DEFAULT FALSE" if dialect == "postgresql" else "BOOLEAN NOT NULL DEFAULT 0"

    alterations = {
        "user": [
            ("avg_rating", float_type),
            ("rating_count", "INTEGER NOT NULL DEFAULT 0"),
        ],
        "resource": [
            ("avg_rating", float_type),
            ("rating_count", "INTEGER NOT NULL DEFAULT 0"),
        ],
        "assignment": [
            ("arrived_at", ts_type),
            ("team_score", float_type),
        ],
        "incident": [
            ("citizen_id", "INTEGER"),
            ("inspection_dispatched_at", ts_type),
            ("inspection_team_name", "VARCHAR(120)"),
            ("assigned_at", ts_type),
            ("arrived_at", ts_type),
            ("original_estimated_completion", ts_type),
            ("extension_count", "INTEGER NOT NULL DEFAULT 0"),
            ("extension_reason", "TEXT"),
            ("work_updates_count", "INTEGER NOT NULL DEFAULT 0"),
            ("rejection_type", "VARCHAR(20)"),
            ("handled_by_id", "INTEGER"),
            ("admin_score", float_type),
            ("team_score", float_type),
            ("citizen_score", float_type),
            ("scored_at", ts_type),
            ("needs_super_admin_review", bool_false_def),
            ("priority_escalated_by_support", bool_false_def),
        ],
    }

    added = 0
    with db.engine.begin() as conn:
        for table_name, columns in alterations.items():
            if not inspector.has_table(table_name):
                continue
            existing = {c["name"] for c in inspector.get_columns(table_name)}
            quoted_table = f'"{table_name}"' if table_name == "user" else table_name
            for col_name, col_def in columns:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {quoted_table} ADD COLUMN {col_name} {col_def}"))
                    added += 1
    return added


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        db.create_all()
        print("Database tables created.")

    @app.cli.command("upgrade-db")
    def upgrade_db():
        db.create_all()
        added = _ensure_missing_columns()
        print(f"Database upgraded. New columns added: {added}.")

    @app.cli.command("check-db")
    def check_db():
        database_url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
        if database_url.drivername.startswith("postgresql") and (
            not database_url.host or database_url.host.startswith("@")
        ):
            raise click.ClickException(
                "DATABASE_URL appears malformed. Copy the full Supabase connection URI; "
                "URL-encode any special characters in the password. Do not share the URI."
            )
        try:
            with db.engine.connect() as connection:
                tables = set(inspect(connection).get_table_names())
        except SQLAlchemyError as exc:
            raise click.ClickException(f"Database connection failed: {exc}") from exc

        required_tables = {
            "user", "citizen", "otp_code", "incident", "status_event",
            "resource", "assignment", "credibility_event", "work_rating",
            "ticket_support",
        }
        missing_tables = required_tables - tables
        if missing_tables:
            raise click.ClickException(
                "Database is reachable, but tables are missing: "
                + ", ".join(sorted(missing_tables))
                + ". Run `flask --app app upgrade-db` against this DATABASE_URL."
            )
        print("Database connection and CivicFix tables are ready.")

    @app.cli.command("seed-demo")
    def seed_demo():
        db.create_all()
        _ensure_missing_columns()

        accounts = [
            ("admin", "admin123", "super_admin", None, "Super Admin"),
            ("electricity", "elec123", "department", "electricity", "Electricity Department"),
            ("water", "water123", "department", "water", "Water Department"),
            ("roads", "roads123", "department", "roads", "Roads Department"),
            ("sanitation", "sanit123", "department", "sanitation", "Sanitation Department"),
        ]
        user_map = {}
        for username, password, role, department, display in accounts:
            user = User.query.filter_by(username=username).first()
            if not user:
                user = User(
                    username=username,
                    password_hash=generate_password_hash(password),
                    role=role,
                    department=department,
                    display_name=display,
                )
                db.session.add(user)
                db.session.flush()
            user_map[username] = user

        resource_templates = {
            "roads": [("Road Repair Crew 1", "crew"), ("Road Repair Crew 2", "crew"), ("Road Inspection Van", "vehicle")],
            "water": [("Water Tanker 1", "tanker"), ("Pipeline Repair Team", "crew"), ("Leak Inspection Van", "vehicle")],
            "electricity": [("Electrician Team 1", "crew"), ("Electrician Team 2", "crew"), ("Power Inspection Van", "vehicle")],
            "sanitation": [("Garbage Truck 1", "vehicle"), ("Drain Cleaning Crew", "crew"), ("Sanitation Team 2", "crew")],
        }
        resource_by_dept = {}
        for department, resources in resource_templates.items():
            resource_by_dept[department] = []
            for name, type_name in resources:
                r = Resource.query.filter_by(name=name).first()
                if not r:
                    r = Resource(name=name, type=type_name, department=department)
                    db.session.add(r)
                    db.session.flush()
                resource_by_dept[department].append(r)

        demo_citizens = [
            ("9876543210", "Aarav Kulkarni"),
            ("9822001122", "Meera Deshmukh"),
            ("9765432109", "Rohan Patil"),
        ]
        citizens = []
        for phone, name in demo_citizens:
            c = Citizen.query.filter_by(phone=phone).first()
            if not c:
                c = Citizen(phone=phone, name=name, last_login_at=utcnow())
                db.session.add(c)
                db.session.flush()
            citizens.append(c)

        demo = [
            ("Roads", "pothole (main road)", "roads", "Large pothole near the bus stop causing vehicles to swerve", "JM Road, Pune", 18.5314, 73.8446),
            ("Roads", "pothole (minor)", "roads", "Minor pothole near apartment entrance gate", "Baner Road, Pune", 18.5590, 73.7851),
            ("Roads", "waterlogging on road", "roads", "Road flooding and traffic accident risk near junction", "Kothrud, Pune", 18.5074, 73.8077),
            ("Water", "pipeline burst", "water", "Major pipeline burst with water flooding the entire lane", "Warje, Pune", 18.4881, 73.8210),
            ("Water", "no water supply", "water", "No water supply in the residential area since morning", "Pimpri, Pune", 18.6279, 73.8000),
            ("Water", "contaminated water", "water", "Dirty brown water leaking from main pipeline near school", "Aundh, Pune", 18.5642, 73.8077),
            ("Electricity", "live wire down", "electricity", "Live wire down after a fire, injured person nearby", "Shivajinagar, Pune", 18.5308, 73.8475),
            ("Electricity", "streetlight not working", "electricity", "Streetlight has been dark for several nights near park", "Chinchwad, Pune", 18.6279, 73.7811),
            ("Electricity", "power outage", "electricity", "Complete power outage in housing society since 2 AM", "Nigdi, Pune", 18.6500, 73.7700),
            ("Sanitation", "garbage on road", "sanitation", "Garbage piled on roadside blocking pedestrian walkway", "Hadapsar, Pune", 18.5089, 73.9260),
            ("Sanitation", "sewage overflow", "sanitation", "Sewage overflow causing severe flooding near lane 4", "Kondhwa, Pune", 18.4728, 73.8855),
            ("Sanitation", "overflowing dustbin", "sanitation", "Dustbin overflowing beside vegetable market entrance", "Swargate, Pune", 18.4994, 73.8563),
        ]
        statuses = [
            "Reported", "Inspection Dispatched", "Verified",
            "Resources Assigned", "Work In Progress", "Completed",
        ]
        now = utcnow()
        for i, (category, sub_issue, department, description, address, lat, lon) in enumerate(demo, 1):
            code = f"CIV-{i:04d}"
            incident = Incident.query.filter_by(code=code).first()
            if incident:
                continue
            tier, hours = classify(category, sub_issue, description)
            created = now - timedelta(hours=(i % 5) * 8 + 4)
            status = statuses[(i - 1) % len(statuses)]
            cit = citizens[(i - 1) % len(citizens)]
            cit.reports_count = (cit.reports_count or 0) + 1
            handler = user_map[department]
            eta = created + timedelta(hours=hours)

            incident = Incident(
                code=code,
                category=category,
                sub_issue=sub_issue,
                department=department,
                description=description,
                tier=tier,
                status=status,
                address=address,
                latitude=lat,
                longitude=lon,
                reporter_name=cit.name,
                reporter_phone=cit.phone,
                citizen_id=cit.id,
                handled_by_id=handler.id,
                created_at=created,
                original_estimated_completion=eta,
                estimated_completion=eta,
            )
            db.session.add(incident)
            db.session.flush()
            db.session.add(StatusEvent(
                incident_id=incident.id, status="Reported",
                note="Verified citizen submitted report", actor=f"citizen (••••{cit.phone[-4:]})",
                created_at=created,
            ))

            if status in ("Inspection Dispatched", "Verified", "Resources Assigned", "Work In Progress", "Completed"):
                # Realistic timing: Sanitation slightly delayed for demo contrast
                delay_min = 25 if department != "sanitation" else 190
                incident.inspection_dispatched_at = created + timedelta(minutes=delay_min)
                incident.inspection_team_name = f"{department.capitalize()} Checking Team"
                db.session.add(StatusEvent(
                    incident_id=incident.id, status="Inspection Dispatched",
                    note=f"Checking team sent: {incident.inspection_team_name}",
                    actor=handler.username, created_at=incident.inspection_dispatched_at,
                ))

            if status in ("Verified", "Resources Assigned", "Work In Progress", "Completed"):
                incident.verified_at = incident.inspection_dispatched_at + timedelta(minutes=30)
                incident.original_estimated_completion = incident.verified_at + timedelta(hours=hours)
                incident.estimated_completion = incident.original_estimated_completion
                db.session.add(StatusEvent(
                    incident_id=incident.id, status="Verified",
                    note="Checking team confirmed genuine issue",
                    actor=handler.username, created_at=incident.verified_at,
                ))

            if status in ("Resources Assigned", "Work In Progress", "Completed"):
                # Roads/Water assign simultaneously; others have slight gap
                gap_min = 2 if department in ("roads", "water") else 95
                incident.assigned_at = incident.verified_at + timedelta(minutes=gap_min)
                team = resource_by_dept[department][0]
                assignment = Assignment(
                    incident_id=incident.id,
                    resource_id=team.id,
                    assigned_at=incident.assigned_at,
                )
                if status != "Completed":
                    team.status = "busy"
                db.session.add(assignment)
                db.session.add(StatusEvent(
                    incident_id=incident.id, status="Resources Assigned",
                    note=f"Assigned: {team.name}",
                    actor=handler.username, created_at=incident.assigned_at,
                ))

            if status in ("Work In Progress", "Completed"):
                incident.arrived_at = incident.assigned_at + timedelta(minutes=40)
                assignment.arrived_at = incident.arrived_at
                incident.work_updates_count = 1
                db.session.add(StatusEvent(
                    incident_id=incident.id, status="Work In Progress",
                    note="Response team arrived on site & started work",
                    actor=handler.username, created_at=incident.arrived_at,
                ))
                db.session.add(StatusEvent(
                    incident_id=incident.id, status="Progress Update",
                    note="Materials staged and work actively underway.",
                    actor=handler.username, created_at=incident.arrived_at + timedelta(minutes=45),
                ))

            if status == "Completed":
                incident.completed_at = incident.arrived_at + timedelta(hours=2)
                incident.completion_note = "Resolved cleanly and area cleared for public use."
                assignment.released_at = incident.completed_at
                db.session.add(StatusEvent(
                    incident_id=incident.id, status="Completed",
                    note=incident.completion_note,
                    actor=handler.username, created_at=incident.completed_at,
                ))
                record_incident_scores(incident, admin_user=handler)

        db.session.commit()
        print("Demo data seeded with credibility ratings.")
        print("Staff accounts:")
        print("  admin / admin123")
        print("  electricity / elec123")
        print("  water / water123")
        print("  roads / roads123")
        print("  sanitation / sanit123")
        print("Citizen demo phones (use OTP shown in demo banner): 9876543210, 9822001122, 9765432109")
