import json
from datetime import timedelta
from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify, abort, flash
from werkzeug.security import check_password_hash
from .auth import login_required, super_admin_required, current_user, visible_incidents, get_visible_incident
from sqlalchemy import func
from .models import (
    db, User, Citizen, Incident, StatusEvent, Resource,
    Assignment, CredibilityEvent, WorkRating, TicketSupport, utcnow,
)
from .config import DEPARTMENTS
from .priority import classify, estimated_completion, TARGET_HOURS
from .credibility import (
    record_incident_scores,
    get_incident_credibility_snapshot,
    standing_for_admin,
    standing_for_citizen,
    rating_band,
)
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
    user = current_user()
    base_query = visible_incidents()
    all_visible = base_query.all()
    now = utcnow()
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
    review_flag_count = sum(bool(i.needs_super_admin_review) for i in all_visible)

    incidents = base_query
    status_filter = request.args.get("status", "").strip()
    tier_filter = request.args.get("tier", "").strip()
    department_filter = request.args.get("department", "").strip()
    review_filter = request.args.get("review", "").strip()
    search_query = request.args.get("q", "").strip().lower()
    if status_filter:
        incidents = incidents.filter_by(status=status_filter)
    if tier_filter:
        incidents = incidents.filter_by(tier=tier_filter)
    if review_filter == "1":
        incidents = incidents.filter_by(needs_super_admin_review=True)
    if department_filter and user.role == "super_admin":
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

    # Quick admin credibility summary for department admin
    dept_standing, dept_tone = standing_for_admin(user.avg_rating if user else None)
    supporter_counts = {}
    if visible:
        inc_ids = [i.id for i in visible]
        for inc_id, cnt in (
            db.session.query(TicketSupport.incident_id, func.count(TicketSupport.id))
            .filter(TicketSupport.incident_id.in_(inc_ids))
            .group_by(TicketSupport.incident_id)
            .all()
        ):
            supporter_counts[inc_id] = int(cnt)
    return render_template(
        "staff/dashboard.html",
        incidents=visible,
        total_count=len(all_visible),
        open_count=open_count,
        critical_count=critical_count,
        completed_today=completed_today,
        overdue_count=overdue_count,
        review_flag_count=review_flag_count,
        supporter_counts=supporter_counts,
        dept_standing=dept_standing,
        dept_tone=dept_tone,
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


def _assign_resources_to_incident(incident, selected_ids, user):
    assigned_names = []
    now = utcnow()
    for resource_id in selected_ids:
        try:
            rid = int(resource_id)
        except (TypeError, ValueError):
            abort(400)
        resource = db.session.get(Resource, rid)
        if not resource or (user.role != "super_admin" and resource.department != user.department):
            abort(403)
        db.session.add(Assignment(incident_id=incident.id, resource_id=resource.id, assigned_at=now))
        resource.status = "busy"
        assigned_names.append(resource.name)
    return assigned_names, now


def _render_incident(i, user, error=None, status_code=200):
    assignments = (
        db.session.query(Assignment, Resource)
        .join(Resource, Assignment.resource_id == Resource.id)
        .filter(Assignment.incident_id == i.id, Assignment.released_at.is_(None))
        .all()
    )
    active_resources = [resource for _, resource in assignments]
    citizen = db.session.get(Citizen, i.citizen_id) if i.citizen_id else None
    cit_standing, cit_tone = standing_for_citizen(citizen.avg_rating if citizen else None)
    work_rating = WorkRating.query.filter_by(incident_id=i.id).first()
    supporter_count = TicketSupport.query.filter_by(incident_id=i.id).count()
    return render_template(
        "staff/incident.html",
        incident=i,
        resources=available_resources(i, user),
        active_resources=active_resources,
        events=incident_events(i),
        departments=DEPARTMENTS,
        citizen_profile=citizen,
        citizen_standing=cit_standing,
        citizen_tone=cit_tone,
        cred=get_incident_credibility_snapshot(i),
        work_rating=work_rating,
        supporter_count=supporter_count,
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
        now = utcnow()

        if user.role == "department" and not i.handled_by_id:
            i.handled_by_id = user.id

        if action == "dispatch_inspection" and i.status == "Reported":
            team_name = (request.form.get("inspection_team_name") or "").strip() or f"{i.department.capitalize()} Inspection Team"
            i.status = "Inspection Dispatched"
            i.inspection_dispatched_at = now
            i.inspection_team_name = team_name
            db.session.add(StatusEvent(
                incident_id=i.id,
                status="Inspection Dispatched",
                note=f"Checking team sent: {team_name}",
                actor=user.username,
            ))
            flash(f"Checking team dispatched ({team_name}).", "success")

        elif action == "confirm_and_assign" and i.status == "Inspection Dispatched":
            i.verified_at = now
            _, hours = classify(i.category, i.sub_issue, i.description)
            new_eta = estimated_completion(now, hours)
            if not i.original_estimated_completion:
                i.original_estimated_completion = new_eta
            i.estimated_completion = new_eta
            note = (request.form.get("verify_note") or "").strip() or "Checking team confirmed genuine issue"
            db.session.add(StatusEvent(incident_id=i.id, status="Verified", note=note, actor=user.username))

            selected = request.form.getlist("resource_ids")
            if selected:
                assigned_names, assign_ts = _assign_resources_to_incident(i, selected, user)
                i.assigned_at = assign_ts
                i.status = "Resources Assigned"
                db.session.add(StatusEvent(
                    incident_id=i.id,
                    status="Resources Assigned",
                    note=f"Simultaneously dispatched: {', '.join(assigned_names)}",
                    actor=user.username,
                ))
                flash("Issue confirmed and response team(s) dispatched simultaneously (+full bonus).", "success")
            else:
                i.status = "Verified"
                flash("Issue confirmed. Assign response team(s) quickly for full credibility points.", "info")

        elif action == "verify" and i.status == "Reported":
            # Direct verify kept for compatibility (earns lower inspection score than sending checking team)
            i.status = "Verified"
            i.verified_at = now
            _, hours = classify(i.category, i.sub_issue, i.description)
            new_eta = estimated_completion(now, hours)
            if not i.original_estimated_completion:
                i.original_estimated_completion = new_eta
            i.estimated_completion = new_eta
            db.session.add(StatusEvent(
                incident_id=i.id,
                status="Verified",
                note="Report verified directly (no checking team logged)",
                actor=user.username,
            ))
            flash("Verified directly. Note: dispatching a checking team first earns higher credibility.", "info")

        elif action == "reject" and i.status in ("Reported", "Inspection Dispatched"):
            reason = (request.form.get("reason") or "").strip()
            rejection_type = (request.form.get("rejection_type") or "false").strip().lower()
            if rejection_type not in ("false", "duplicate", "other"):
                rejection_type = "false"
            if not reason:
                return _render_incident(i, user, error="A rejection reason is required.", status_code=400)
            i.status = "Rejected"
            i.rejected_reason = reason
            i.rejection_type = rejection_type
            db.session.add(StatusEvent(
                incident_id=i.id,
                status="Rejected",
                note=f"[{rejection_type.capitalize()}] {reason}",
                actor=user.username,
            ))
            record_incident_scores(i, admin_user=user)
            flash("Incident rejected and credibility scores updated.", "info")

        elif action == "assign" and i.status == "Verified":
            selected = request.form.getlist("resource_ids")
            if not selected:
                flash("Select at least one resource.", "error")
                return redirect(url_for("staff.incident", code=i.code))
            assigned_names, assign_ts = _assign_resources_to_incident(i, selected, user)
            i.assigned_at = assign_ts
            i.status = "Resources Assigned"
            db.session.add(StatusEvent(
                incident_id=i.id,
                status="Resources Assigned",
                note=f"Assigned: {', '.join(assigned_names)}",
                actor=user.username,
            ))
            flash("Response team(s) assigned.", "success")

        elif action == "start" and i.status == "Resources Assigned":
            i.status = "Work In Progress"
            i.arrived_at = now
            for assignment in Assignment.query.filter_by(incident_id=i.id, released_at=None).all():
                if not assignment.arrived_at:
                    assignment.arrived_at = now
            db.session.add(StatusEvent(
                incident_id=i.id,
                status="Work In Progress",
                note="Response team arrived on site & started work",
                actor=user.username,
            ))
            flash("Team arrival logged and work started.", "success")

        elif action == "update" and i.status == "Work In Progress":
            note = (request.form.get("update_note") or "").strip()
            if not note:
                return _render_incident(i, user, error="Enter a progress update note.", status_code=400)
            i.work_updates_count = (i.work_updates_count or 0) + 1
            db.session.add(StatusEvent(
                incident_id=i.id,
                status="Progress Update",
                note=note,
                actor=user.username,
            ))
            flash("Transparent progress update posted.", "success")

        elif action == "extend" and i.status == "Work In Progress":
            reason = (request.form.get("extension_reason") or "").strip()
            try:
                hours = float(request.form.get("extension_hours") or "0")
            except ValueError:
                hours = 0
            if not reason:
                return _render_incident(i, user, error="A clear reason is required to extend the ETA.", status_code=400)
            if hours < 1 or hours > 168:
                return _render_incident(i, user, error="Extension must be between 1 and 168 hours.", status_code=400)
            if not i.original_estimated_completion:
                i.original_estimated_completion = i.estimated_completion
            i.estimated_completion = i.estimated_completion + timedelta(hours=hours)
            i.extension_count = (i.extension_count or 0) + 1
            i.extension_reason = reason
            db.session.add(StatusEvent(
                incident_id=i.id,
                status="ETA Extended",
                note=f"+{hours:g}h · Reason: {reason}",
                actor=user.username,
            ))
            flash(f"ETA extended by {hours:g}h with transparent citizen notice.", "info")

        elif action == "complete" and i.status == "Work In Progress":
            file = request.files.get("completion_photo")
            if not file or not file.filename:
                return _render_incident(i, user, error="Completion photo is required.", status_code=400)
            try:
                i.completion_photo_url = upload_file(file, "completions")
            except Exception as exc:
                return _render_incident(i, user, error=f"Upload failed: {exc}", status_code=502)
            i.status = "Completed"
            i.completed_at = now
            i.completion_note = (request.form.get("completion_note") or "").strip() or None
            for assignment in Assignment.query.filter_by(incident_id=i.id, released_at=None).all():
                assignment.released_at = now
                resource = db.session.get(Resource, assignment.resource_id)
                if resource:
                    resource.status = "available"
            db.session.add(StatusEvent(
                incident_id=i.id,
                status="Completed",
                note=i.completion_note or "Work completed",
                actor=user.username,
            ))
            record_incident_scores(i, admin_user=user)
            flash("Incident completed, crews released, and 10-point credibility scores recorded.", "success")

        elif action == "reassign" and user.role == "super_admin":
            department = request.form.get("department")
            if department in DEPARTMENTS:
                i.department = department
                new_handler = User.query.filter_by(role="department", department=department).first()
                if new_handler:
                    i.handled_by_id = new_handler.id
                db.session.add(StatusEvent(incident_id=i.id, status=i.status,
                                           note=f"Department reassigned to {department}", actor=user.username))
                flash(f"Reassigned to {department}.", "success")

        elif action == "tier" and user.role == "super_admin":
            tier = request.form.get("tier")
            note = (request.form.get("note") or "").strip()
            if tier in TARGET_HOURS:
                i.tier = tier
                base = i.verified_at or i.created_at
                new_eta = estimated_completion(base, TARGET_HOURS[tier])
                i.estimated_completion = new_eta
                if not i.original_estimated_completion:
                    i.original_estimated_completion = new_eta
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


@staff_bp.route("/credibility")
@super_admin_required
def credibility_oversight():
    dept_admins = User.query.filter_by(role="department").order_by(
        User.avg_rating.desc().nullslast(), User.display_name.asc()
    ).all()
    admin_rows = []
    alerts = []
    for u in dept_admins:
        standing, tone = standing_for_admin(u.avg_rating)
        ev_rows = CredibilityEvent.query.filter_by(actor_type="admin", actor_id=u.id).all()
        dim_totals = {}
        dim_counts = {}
        for ev in ev_rows:
            try:
                items = json.loads(ev.breakdown_json) if ev.breakdown_json else []
            except (TypeError, ValueError):
                items = []
            for item in items:
                label = item.get("label")
                if not label or item.get("max", 0) <= 0:
                    continue
                pct = (item.get("points", 0) / item["max"]) * 100
                dim_totals[label] = dim_totals.get(label, 0.0) + pct
                dim_counts[label] = dim_counts.get(label, 0) + 1
        dim_avgs = {k: round(dim_totals[k] / dim_counts[k]) for k in dim_totals}
        row = {
            "user": u,
            "standing": standing,
            "tone": tone,
            "open_cases": Incident.query.filter(
                Incident.department == u.department,
                Incident.status.notin_(("Completed", "Rejected")),
            ).count(),
            "scored_cases": u.rating_count or 0,
            "dim_avgs": dim_avgs,
        }
        admin_rows.append(row)
        if u.avg_rating is not None and u.avg_rating < 7.0:
            alerts.append(row)

    teams = Resource.query.order_by(
        Resource.avg_rating.desc().nullslast(), Resource.department.asc(), Resource.name.asc()
    ).all()
    team_rows = [{"resource": r, "tone": rating_band(r.avg_rating)} for r in teams]

    citizens = Citizen.query.order_by(
        Citizen.avg_rating.asc().nullslast(), Citizen.false_reports_count.desc()
    ).limit(20).all()
    citizen_rows = []
    for c in citizens:
        st, tn = standing_for_citizen(c.avg_rating)
        citizen_rows.append({"citizen": c, "standing": st, "tone": tn})

    recent_events = CredibilityEvent.query.filter_by(actor_type="admin").order_by(
        CredibilityEvent.created_at.desc()
    ).limit(12).all()
    recent_audit = []
    for ev in recent_events:
        inc = db.session.get(Incident, ev.incident_id)
        u = db.session.get(User, ev.actor_id)
        recent_audit.append({
            "event": ev,
            "incident_code": inc.code if inc else f"#{ev.incident_id}",
            "admin_name": u.display_name if u else "Admin",
            "tone": rating_band(ev.score),
        })

    return render_template(
        "staff/credibility.html",
        admin_rows=admin_rows,
        alerts=alerts,
        team_rows=team_rows,
        citizen_rows=citizen_rows,
        recent_audit=recent_audit,
    )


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
