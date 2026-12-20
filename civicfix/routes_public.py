from datetime import datetime
import uuid
import logging
from flask import Blueprint, render_template, request, jsonify
from sqlalchemy.exc import SQLAlchemyError
from .models import db, Incident, StatusEvent
from .config import CATEGORIES
from .priority import classify, estimated_completion
from .storage import upload_file

public_bp = Blueprint("public", __name__)


@public_bp.route("/")
def report():
    return render_template("report.html", categories=CATEGORIES)


@public_bp.route("/api/detect-category", methods=["POST"])
def detect_category_api():
    file = request.files.get("photo")
    if not file:
        return jsonify({"suggestion": None})
    from .ai_hook import detect_category
    return jsonify({"suggestion": detect_category(file.read())})


@public_bp.route("/report/submit", methods=["POST"])
def report_submit():
    category = request.form.get("category")
    sub_issue = request.form.get("sub_issue")
    description = (request.form.get("description") or "").strip()
    address = (request.form.get("address") or "").strip()
    name = (request.form.get("reporter_name") or "").strip() or None
    phone = (request.form.get("reporter_phone") or "").strip() or None

    errors = []
    if not category or category not in CATEGORIES:
        errors.append("Please choose a category.")
    valid_sub_issues = [x[0] for x in CATEGORIES.get(category, {}).get("sub_issues", [])]
    if sub_issue not in valid_sub_issues:
        errors.append("Please choose a sub-issue.")
    if len(description) < 10:
        errors.append("Description must be at least 10 characters.")
    if not address:
        errors.append("Please provide a location.")
    if phone and (not phone.isdigit() or len(phone) != 10):
        errors.append("Mobile number must contain exactly 10 digits.")
    if errors:
        return render_template("report.html", categories=CATEGORIES, errors=errors,
                               form=request.form), 400

    try:
        photo_url = upload_file(request.files.get("photo"), "citizen") if request.files.get("photo") else None
        video_url = upload_file(request.files.get("video"), "citizen") if request.files.get("video") else None
    except Exception as exc:
        return render_template("report.html", categories=CATEGORIES,
                               errors=[f"Upload failed: {exc}", "Please try again."],
                               form=request.form), 502

    created = datetime.utcnow()
    tier, target_hours = classify(category, sub_issue, description)
    incident = Incident(
        # Keep the temporary value within the database column's String(20) limit.
        code=f"P-{uuid.uuid4().hex[:12]}",
        category=category,
        sub_issue=sub_issue,
        department=CATEGORIES[category]["department"],
        description=description,
        tier=tier,
        status="Reported",
        address=address,
        latitude=float(request.form["latitude"]) if request.form.get("latitude") else None,
        longitude=float(request.form["longitude"]) if request.form.get("longitude") else None,
        photo_url=photo_url,
        video_url=video_url,
        reporter_name=name,
        reporter_phone=phone,
        created_at=created,
        estimated_completion=estimated_completion(created, target_hours),
    )
    try:
        db.session.add(incident)
        db.session.flush()
        incident.code = f"CIV-{incident.id:04d}"
        db.session.add(StatusEvent(incident_id=incident.id, status="Reported",
                                   note="Report submitted by citizen", actor="citizen"))
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logging.exception("Could not save citizen report")
        return render_template(
            "report.html",
            categories=CATEGORIES,
            errors=["We couldn't save your report right now. Please try again shortly."],
            form=request.form,
        ), 503
    return render_template("confirmation.html", incident=incident)


@public_bp.route("/track")
@public_bp.route("/track/<code>")
def track(code=None):
    incident = Incident.query.filter_by(code=code).first() if code else None
    if code and not incident:
        return render_template("track.html", incident=None, code=code, not_found=True), 404
    return render_template("track.html", incident=incident, code=code)


@public_bp.route("/api/incidents/<code>")
def incident_status(code):
    incident = Incident.query.filter_by(code=code).first()
    if not incident:
        return jsonify({"error": "Not found"}), 404
    events = StatusEvent.query.filter_by(incident_id=incident.id).order_by(StatusEvent.created_at.asc()).all()
    return jsonify({
        "code": incident.code,
        "category": incident.category,
        "sub_issue": incident.sub_issue,
        "department": incident.department,
        "tier": incident.tier,
        "status": incident.status,
        "address": incident.address,
        "latitude": incident.latitude,
        "longitude": incident.longitude,
        "photo_url": incident.photo_url,
        "completion_photo_url": incident.completion_photo_url,
        "estimated_completion": incident.estimated_completion.isoformat(),
        "rejected_reason": incident.rejected_reason,
        "timeline": [{"status": e.status, "note": e.note, "actor": e.actor,
                      "created_at": e.created_at.isoformat()} for e in events],
    })
