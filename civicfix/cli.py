from datetime import datetime, timedelta
import click
from werkzeug.security import generate_password_hash
from sqlalchemy.engine import make_url
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError
from .models import db, User, Resource, Incident, StatusEvent
from .priority import classify, estimated_completion


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        db.create_all()
        print("Database tables created.")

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

        required_tables = {"user", "incident", "status_event", "resource", "assignment"}
        missing_tables = required_tables - tables
        if missing_tables:
            raise click.ClickException(
                "Database is reachable, but tables are missing: "
                + ", ".join(sorted(missing_tables))
                + ". Run `flask --app app init-db` against this DATABASE_URL."
            )
        print("Database connection and CivicFix tables are ready.")

    @app.cli.command("seed-demo")
    def seed_demo():
        db.create_all()
        accounts = [
            ("admin", "admin123", "super_admin", None, "Super Admin"),
            ("electricity", "elec123", "department", "electricity", "Electricity Department"),
            ("water", "water123", "department", "water", "Water Department"),
            ("roads", "roads123", "department", "roads", "Roads Department"),
            ("sanitation", "sanit123", "department", "sanitation", "Sanitation Department"),
        ]
        for username, password, role, department, display in accounts:
            user = User.query.filter_by(username=username).first()
            if not user:
                db.session.add(User(username=username, password_hash=generate_password_hash(password),
                                     role=role, department=department, display_name=display))

        resource_templates = {
            "roads": [("Road Repair Crew 1", "crew"), ("Road Repair Crew 2", "crew"), ("Road Inspection Van", "vehicle")],
            "water": [("Water Tanker 1", "tanker"), ("Pipeline Repair Team", "crew"), ("Leak Inspection Van", "vehicle")],
            "electricity": [("Electrician Team 1", "crew"), ("Electrician Team 2", "crew"), ("Power Inspection Van", "vehicle")],
            "sanitation": [("Garbage Truck 1", "vehicle"), ("Drain Cleaning Crew", "crew"), ("Sanitation Team 2", "crew")],
        }
        for department, resources in resource_templates.items():
            for name, type_name in resources:
                if not Resource.query.filter_by(name=name).first():
                    db.session.add(Resource(name=name, type=type_name, department=department))

        demo = [
            ("Roads", "pothole (main road)", "roads", "Large pothole near the bus stop", "JM Road, Pune", 18.5314, 73.8446),
            ("Roads", "pothole (minor)", "roads", "Minor pothole near apartment entrance", "Baner Road, Pune", 18.5590, 73.7851),
            ("Roads", "waterlogging on road", "roads", "Road flooding and traffic accident risk", "Kothrud, Pune", 18.5074, 73.8077),
            ("Water", "pipeline burst", "water", "Major pipeline burst with water flooding", "Warje, Pune", 18.4881, 73.8210),
            ("Water", "no water supply", "water", "No water supply in the area since morning", "Pimpri, Pune", 18.6279, 73.8000),
            ("Water", "contaminated water", "water", "Dirty water leaking from pipeline", "Aundh, Pune", 18.5642, 73.8077),
            ("Electricity", "live wire down", "electricity", "Live wire down after a fire, injured person nearby", "Shivajinagar, Pune", 18.5308, 73.8475),
            ("Electricity", "streetlight not working", "electricity", "Streetlight has been dark for several nights", "Chinchwad, Pune", 18.6279, 73.7811),
            ("Electricity", "power outage", "electricity", "Complete power outage in housing society", "Nigdi, Pune", 18.6500, 73.7700),
            ("Sanitation", "garbage on road", "sanitation", "Garbage piled on roadside", "Hadapsar, Pune", 18.5089, 73.9260),
            ("Sanitation", "sewage overflow", "sanitation", "Sewage overflow causing flooding", "Kondhwa, Pune", 18.4728, 73.8855),
            ("Sanitation", "overflowing dustbin", "sanitation", "Dustbin overflowing beside market", "Swargate, Pune", 18.4994, 73.8563),
        ]
        statuses = ["Reported", "Verified", "Resources Assigned", "Work In Progress", "Completed"]
        for i, (category, sub_issue, department, description, address, lat, lon) in enumerate(demo, 1):
            code = f"CIV-{i:04d}"
            incident = Incident.query.filter_by(code=code).first()
            if incident:
                continue
            tier, hours = classify(category, sub_issue, description)
            created = datetime.utcnow() - timedelta(hours=(i % 5) * 8)
            status = statuses[(i - 1) % len(statuses)]
            incident = Incident(code=code, category=category, sub_issue=sub_issue,
                                department=department, description=description, tier=tier,
                                status=status, address=address, latitude=lat, longitude=lon,
                                created_at=created,
                                estimated_completion=created + timedelta(hours=hours))
            if status != "Reported":
                incident.verified_at = created + timedelta(hours=1)
                incident.estimated_completion = incident.verified_at + timedelta(hours=hours)
            if status == "Completed":
                incident.completed_at = datetime.utcnow()
            db.session.add(incident)
            db.session.flush()
            db.session.add(StatusEvent(incident_id=incident.id, status="Reported",
                                       note="Report submitted by citizen", actor="citizen"))
        db.session.commit()
        print("Demo data seeded.")
        print("Accounts:")
        print("  admin / admin123")
        print("  electricity / elec123")
        print("  water / water123")
        print("  roads / roads123")
        print("  sanitation / sanit123")
