from datetime import datetime, timezone
from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify, abort, flash
from werkzeug.security import check_password_hash
from .auth import login_required, current_user, visible_incidents, get_visible_incident
from .models import db, User, Incident, StatusEvent, Resource, Assignment
from .config import DEPARTMENTS
from .priority import classify, estimated_completion, TARGET_HOURS
from .storage import upload_file

staff_bp = Blueprint("staff", __name__, url_prefix="/staff")


def _utc_now_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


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
    base_query = visible_incidents()
    all_visible = base_query.all()
    now = _utc_now_naive()
    open_count = sum(i.status not in ("Completed", "Rejected") for i in all_visible)
    critical_count = sum(i.tier == "critical" and i.status not in ("Completed", "Rejected") for i in all_visible)
    completed_today = sum(
        i.status == "Completed" and i.completed_at and i.completed_at.date() == now.date()
        for i in all_visible
    )
    overdue_count = sum(
        i.status not in ("Completed", "Rejected") and i.estimated_completion < now
        for i in all_visible
    )

    incidents = base_query
    status_filter = request.args.get("status", "").strip()
    tier_filter = request.args.get("tier", "").strip()
    department_filter = request.args.get("department", "").strip()
    search_query = request.args.get("q", "").strip().lower()
    if status_filter:
        incidents = incidents.filter_by(status=status_filter)
    if tier_filter:
        incidents = incidents.filter_by(tier=tier_filter)
    if department_filter and current_user().role == "super_admin":
        incidents = incidents.filter_by(department=department_filter)

    tier_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    visible = incidents.all()
    if search_query:
        visible = [
            i for i in visible
            if search_query in i.code.lower()
            or search_query in (i.sub_issue or "").lower()
            or search_query in (i.address or "").lower()
            or search_query in (i.category or "").lower()
        ]
    visible.sort(key=lambda i: (tier_order.get(i.tier, 4),
                                -(i.created_at.timestamp() if i.created_at else 0)))
    return render_template(
        "staff/dashboard.html",
        incidents=visible,
        total_count=len(all_visible),
        open_count=open_count,
        critical_count=critical_count,
        completed_today=completed_today,
        overdue_count=overdue_count,
        departments=DEPARTMENTS,
        now=now,
    )


@staff_bp.route("/api/incidents")
@login_required
def incidents_map():
    items = []
    for i in visible_incidents().all():
        items.append({"code": i.code, "sub_issue": i.sub_issue, "status": i.status,
                      "tier": i.tier, "latitude": i.latitude, "longitude": i.longitude,
                      "address": i.address,
                      "url": url_for("staff.incident", code=i.code)})
    return jsonify(items)


def _render_incident(i, user, error=None, status_code=200):
    assignments = (
        db.session.query(Assignment, Resource)
        .join(Resource, Assignment.resource_id == Resource.id)
        .filter(Assignment.incident_id == i.id, Assignment.released_at.is_(None))
        .all()
    )
    active_resources = [resource for _, resource in assignments]
    return render_template(
        "staff/incident.html",
        incident=i,
        resources=available_resources(i, user),
        active_resources=active_resources,
        events=incident_events(i),
        departments=DEPARTMENTS,
        error=error,
    ), status_code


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
            i.verified_at = _utc_now_naive()
            _, hours = classify(i.category, i.sub_issue, i.description)
            i.estimated_completion = estimated_completion(i.verified_at, hours)
            db.session.add(StatusEvent(incident_id=i.id, status="Verified",
                                       note="Report verified by staff", actor=user.username))
            flash("Incident verified and ETA updated.", "success")
        elif action == "reject" and i.status == "Reported":
            reason = (request.form.get("reason") or "").strip()
            if not reason:
                return _render_incident(i, user, error="A rejection reason is required.", status_code=400)
            i.status = "Rejected"
            i.rejected_reason = reason
            db.session.add(StatusEvent(incident_id=i.id, status="Rejected",
                                       note=reason, actor=user.username))
            flash("Incident marked as rejected.", "info")
        elif action == "assign" and i.status == "Verified":
            selected = request.form.getlist("resource_ids")
            if not selected:
                flash("Select at least one resource.", "error")
                return redirect(url_for("staff.incident", code=i.code))
            assigned_names = []
            for resource_id in selected:
                try:
                    rid = int(resource_id)
                except (TypeError, ValueError):
                    abort(400)
                resource = db.session.get(Resource, rid)
                if not resource or (user.role != "super_admin" and resource.department != user.department):
                    abort(403)
                db.session.add(Assignment(incident_id=i.id, resource_id=resource.id))
                resource.status = "busy"
                assigned_names.append(resource.name)
            i.status = "Resources Assigned"
            db.session.add(StatusEvent(incident_id=i.id, status="Resources Assigned",
                                       note=f"Assigned: {', '.join(assigned_names)}", actor=user.username))
            flash("Resources assigned.", "success")
        elif action == "start" and i.status == "Resources Assigned":
            i.status = "Work In Progress"
            db.session.add(StatusEvent(incident_id=i.id, status="Work In Progress",
                                       note="Field work started", actor=user.username))
            flash("Work marked in progress.", "success")
        elif action == "complete" and i.status == "Work In Progress":
            file = request.files.get("completion_photo")
            if not file or not file.filename:
                return _render_incident(i, user, error="Completion photo is required.", status_code=400)
            try:
                i.completion_photo_url = upload_file(file, "completions")
            except Exception as exc:
                return _render_incident(i, user, error=f"Upload failed: {exc}", status_code=502)
            i.status = "Completed"
            i.completed_at = _utc_now_naive()
            i.completion_note = (request.form.get("completion_note") or "").strip() or None
            for assignment in Assignment.query.filter_by(incident_id=i.id, released_at=None).all():
                assignment.released_at = _utc_now_naive()
                resource = db.session.get(Resource, assignment.resource_id)
                if resource:
                    resource.status = "available"
            db.session.add(StatusEvent(incident_id=i.id, status="Completed",
                                       note=i.completion_note or "Work completed", actor=user.username))
            flash("Incident completed and resources released.", "success")
        elif action == "reassign" and user.role == "super_admin":
            department = request.form.get("department")
            if department in DEPARTMENTS:
                i.department = department
                db.session.add(StatusEvent(incident_id=i.id, status=i.status,
                                           note=f"Department reassigned to {department}", actor=user.username))
                flash(f"Reassigned to {department}.", "success")
        elif action == "tier" and user.role == "super_admin":
            tier = request.form.get("tier")
            note = (request.form.get("note") or "").strip()
            if tier in TARGET_HOURS:
                i.tier = tier
                base = i.verified_at or i.created_at
                i.estimated_completion = estimated_completion(base, TARGET_HOURS[tier])
                db.session.add(StatusEvent(incident_id=i.id, status=i.status,
                                           note=f"Tier changed to {tier}: {note}".strip(), actor=user.username))
                flash(f"Priority updated to {tier}.", "success")
        else:
            abort(400)
        db.session.commit()
        return redirect(url_for("staff.incident", code=i.code))

    return _render_incident(i, user)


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
                flash(f"Added resource {name}.", "success")
        elif action == "toggle":
            try:
                rid = int(request.form.get("resource_id"))
            except (TypeError, ValueError):
                abort(400)
            resource = db.session.get(Resource, rid)
            if not resource or (user.role != "super_admin" and resource.department != user.department):
                abort(403)
            resource.status = "busy" if resource.status == "available" else "available"
        elif action == "rename":
            try:
                rid = int(request.form.get("resource_id"))
            except (TypeError, ValueError):
                abort(400)
            resource = db.session.get(Resource, rid)
            if not resource or (user.role != "super_admin" and resource.department != user.department):
                abort(403)
            name = (request.form.get("name") or "").strip()
            if name:
                resource.name = name
                flash("Resource renamed.", "success")
        db.session.commit()
        return redirect(url_for("staff.resources"))

    query = Resource.query
    if user.role != "super_admin":
        query = query.filter_by(department=user.department)
    all_resources = query.order_by(Resource.department, Resource.name).all()
    available_count = sum(r.status == "available" for r in all_resources)
    busy_count = sum(r.status == "busy" for r in all_resources)
    return render_template(
        "staff/resources.html",
        resources=all_resources,
        available_count=available_count,
        busy_count=busy_count,
        departments=DEPARTMENTS,
    )
