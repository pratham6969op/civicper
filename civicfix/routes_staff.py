from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify, abort, flash
from werkzeug.security import check_password_hash
from .auth import login_required, current_user, visible_incidents, get_visible_incident
from .models import db, User, Incident, StatusEvent, Resource, Assignment
from .config import DEPARTMENTS
from .priority import classify, estimated_completion
from .storage import upload_file

staff_bp = Blueprint("staff", __name__, url_prefix="/staff")


@staff_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username", "").strip()).first()
        if user and check_password_hash(user.password_hash, request.form.get("password", "")):
            session["user_id"] = user.id
            return redirect(url_for("staff.dashboard"))
        return render_template("staff/login.html", error="Invalid username or password"), 401
    return render_template("staff/login.html")


@staff_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.pop("user_id", None)
    return redirect(url_for("staff.login"))


@staff_bp.route("/")
@staff_bp.route("/dashboard")
@login_required
def dashboard():
    incidents = visible_incidents()
    status_filter = request.args.get("status")
    tier_filter = request.args.get("tier")
    department_filter = request.args.get("department")
    if status_filter:
        incidents = incidents.filter_by(status=status_filter)
    if tier_filter:
        incidents = incidents.filter_by(tier=tier_filter)
    if department_filter and current_user().role == "super_admin":
        incidents = incidents.filter_by(department=department_filter)

    tier_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    visible = incidents.all()
    visible.sort(key=lambda i: (tier_order.get(i.tier, 4),
                                -(i.created_at.timestamp() if i.created_at else 0)))
    now = datetime.utcnow()
    open_count = sum(i.status not in ("Completed", "Rejected") for i in visible)
    critical_count = sum(i.tier == "critical" and i.status not in ("Completed", "Rejected") for i in visible)
    completed_today = sum(i.status == "Completed" and i.completed_at and i.completed_at.date() == now.date() for i in visible)
    return render_template("staff/dashboard.html", incidents=visible, open_count=open_count,
                           critical_count=critical_count, completed_today=completed_today,
                           departments=DEPARTMENTS, now=now)


@staff_bp.route("/api/incidents")
@login_required
def incidents_map():
    items = []
    for i in visible_incidents().all():
        items.append({"code": i.code, "sub_issue": i.sub_issue, "status": i.status,
                      "tier": i.tier, "latitude": i.latitude, "longitude": i.longitude,
                      "url": url_for("staff.incident", code=i.code)})
    return jsonify(items)


@staff_bp.route("/incidents/<code>", methods=["GET", "POST"])
@login_required
def incident(code):
    i = get_visible_incident(code)
    if i is None:
        abort(403)
    user = current_user()

    if request.method == "POST":
        action = request.form.get("action")
        if action == "verify" and i.status == "Reported":
            i.status = "Verified"
            i.verified_at = datetime.utcnow()
            _, hours = classify(i.category, i.sub_issue, i.description)
            i.estimated_completion = estimated_completion(i.verified_at, hours)
            db.session.add(StatusEvent(incident_id=i.id, status="Verified",
                                       note="Report verified by staff", actor=user.username))
        elif action == "reject" and i.status == "Reported":
            reason = (request.form.get("reason") or "").strip()
            if not reason:
                return render_template("staff/incident.html", incident=i,
                                       resources=available_resources(i, user),
                                       events=incident_events(i), error="A rejection reason is required."), 400
            i.status = "Rejected"
            i.rejected_reason = reason
            db.session.add(StatusEvent(incident_id=i.id, status="Rejected",
                                       note=reason, actor=user.username))
        elif action == "assign" and i.status == "Verified":
            selected = request.form.getlist("resource_ids")
            if not selected:
                flash("Select at least one resource.")
                return redirect(url_for("staff.incident", code=i.code))
            for resource_id in selected:
                resource = Resource.query.get(int(resource_id))
                if not resource or (user.role != "super_admin" and resource.department != user.department):
                    abort(403)
                db.session.add(Assignment(incident_id=i.id, resource_id=resource.id))
                resource.status = "busy"
            i.status = "Resources Assigned"
            db.session.add(StatusEvent(incident_id=i.id, status="Resources Assigned",
                                       note="Resources assigned", actor=user.username))
        elif action == "start" and i.status == "Resources Assigned":
            i.status = "Work In Progress"
            db.session.add(StatusEvent(incident_id=i.id, status="Work In Progress",
                                       note="Field work started", actor=user.username))
        elif action == "complete" and i.status == "Work In Progress":
            file = request.files.get("completion_photo")
            if not file or not file.filename:
                return render_template("staff/incident.html", incident=i,
                                       resources=available_resources(i, user),
                                       events=incident_events(i),
                                       error="Completion photo is required."), 400
            try:
                i.completion_photo_url = upload_file(file, "completions")
            except Exception as exc:
                return render_template("staff/incident.html", incident=i,
                                       resources=available_resources(i, user),
                                       events=incident_events(i),
                                       error=f"Upload failed: {exc}"), 502
            i.status = "Completed"
            i.completed_at = datetime.utcnow()
            i.completion_note = (request.form.get("completion_note") or "").strip() or None
            for assignment in Assignment.query.filter_by(incident_id=i.id, released_at=None).all():
                assignment.released_at = datetime.utcnow()
                resource = Resource.query.get(assignment.resource_id)
                if resource:
                    resource.status = "available"
            db.session.add(StatusEvent(incident_id=i.id, status="Completed",
                                       note=i.completion_note or "Work completed", actor=user.username))
        elif action == "reassign" and user.role == "super_admin":
            department = request.form.get("department")
            if department in DEPARTMENTS:
                i.department = department
                db.session.add(StatusEvent(incident_id=i.id, status=i.status,
                                           note=f"Department reassigned to {department}", actor=user.username))
        elif action == "tier" and user.role == "super_admin":
            tier = request.form.get("tier")
            note = (request.form.get("note") or "").strip()
            if tier in ("critical", "high", "medium", "low"):
                i.tier = tier
                _, hours = classify(i.category, i.sub_issue, i.description)
                base = i.verified_at or i.created_at
                i.estimated_completion = estimated_completion(base, {"critical": 4, "high": 12,
                                                                      "medium": 36, "low": 96}[tier])
                db.session.add(StatusEvent(incident_id=i.id, status=i.status,
                                           note=f"Tier changed to {tier}: {note}".strip(), actor=user.username))
        else:
            abort(400)
        db.session.commit()
        return redirect(url_for("staff.incident", code=i.code))

    return render_template("staff/incident.html", incident=i,
                           resources=available_resources(i, user),
                           events=incident_events(i), departments=DEPARTMENTS)


def available_resources(i, user):
    query = Resource.query.filter_by(status="available")
    if user.role != "super_admin":
        query = query.filter_by(department=user.department)
    elif i.department:
        query = query.filter_by(department=i.department)
    return query.all()


def incident_events(i):
    return StatusEvent.query.filter_by(incident_id=i.id).order_by(StatusEvent.created_at.asc()).all()


@staff_bp.route("/resources", methods=["GET", "POST"])
@login_required
def resources():
    user = current_user()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add":
            name = (request.form.get("name") or "").strip()
            type_name = (request.form.get("type") or "crew").strip()
            if name:
                department = request.form.get("department") if user.role == "super_admin" else user.department
                db.session.add(Resource(name=name, type=type_name, department=department, status="available"))
        elif action == "toggle":
            resource = Resource.query.get(int(request.form.get("resource_id")))
            if not resource or (user.role != "super_admin" and resource.department != user.department):
                abort(403)
            resource.status = "busy" if resource.status == "available" else "available"
        elif action == "rename":
            resource = Resource.query.get(int(request.form.get("resource_id")))
            if not resource or (user.role != "super_admin" and resource.department != user.department):
                abort(403)
            name = (request.form.get("name") or "").strip()
            if name:
                resource.name = name
        db.session.commit()
        return redirect(url_for("staff.resources"))

    query = Resource.query
    if user.role != "super_admin":
        query = query.filter_by(department=user.department)
    return render_template("staff/resources.html", resources=query.order_by(Resource.department, Resource.name).all(),
                           departments=DEPARTMENTS)
