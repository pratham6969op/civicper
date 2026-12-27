import os
import json
import uuid
import secrets
import logging
from datetime import timedelta
import requests as http_requests
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash, abort
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from .models import (
    db, Incident, StatusEvent, Citizen, OtpCode, User, Resource,
    CredibilityEvent, WorkRating, TicketSupport, utcnow,
)
from .config import CATEGORIES
from .auth import citizen_login_required, current_citizen
from .priority import classify, estimated_completion, ESCALATION_WORDS, TARGET_HOURS, TIER_LEVEL, LEVEL_TIER
from .duplicates import find_nearby_open_incidents, SUPPORT_ESCALATION_THRESHOLD
from .credibility import (
    get_incident_credibility_snapshot,
    standing_for_admin,
    standing_for_citizen,
    rating_band,
)
from .storage import upload_file
from .translations import t, SUPPORTED_LANGS

public_bp = Blueprint("public", __name__)


@public_bp.route("/set-lang", methods=["POST"])
def set_lang():
    lang = (request.form.get("lang") or "en").strip().lower()
    if lang in SUPPORTED_LANGS:
        session["lang"] = lang
    next_url = request.form.get("next") or request.referrer or ""
    if not next_url.startswith("/") or next_url.startswith("//"):
        from urllib.parse import urlparse
        parsed = urlparse(next_url)
        if parsed.path and parsed.path.startswith("/"):
            next_url = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        else:
            next_url = url_for("public.home")
    return redirect(next_url)

OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 5


def _parse_float(raw):
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _send_otp_sms(phone, code):
    """Send OTP via configured SMS webhook; returns True if live SMS sent, False for demo mode."""
    webhook = os.environ.get("SMS_WEBHOOK_URL")
    if not webhook:
        return False
    try:
        http_requests.post(
            webhook,
            json={"phone": phone, "message": f"Your CivicFix verification code is {code}. Valid for 5 minutes."},
            timeout=10,
        )
        return True
    except Exception:
        logging.exception("SMS webhook delivery failed")
        return False


def _landing_stats():
    try:
        total = Incident.query.count()
        completed = Incident.query.filter_by(status="Completed").count()
        active = Incident.query.filter(
            Incident.status.notin_(("Completed", "Rejected"))
        ).count()
        rate = round((completed / total) * 100) if total else 0
        recent = (
            Incident.query.filter(Incident.status != "Rejected")
            .order_by(Incident.created_at.desc())
            .first()
        )
        dept_admins = User.query.filter_by(role="department").all()
        rated_admins = [u.avg_rating for u in dept_admins if u.avg_rating is not None]
        avg_admin_score = round(sum(rated_admins) / len(rated_admins), 1) if rated_admins else None
        return {
            "total": total,
            "completed": completed,
            "active": active,
            "rate": rate,
            "recent": recent,
            "avg_admin_score": avg_admin_score,
        }
    except SQLAlchemyError:
        db.session.rollback()
        return {
            "total": 0,
            "completed": 0,
            "active": 0,
            "rate": 0,
            "recent": None,
            "avg_admin_score": None,
        }


def _safe_next(raw):
    if not raw or not raw.startswith("/") or raw.startswith("//"):
        return url_for("public.report")
    return raw


@public_bp.route("/")
def home():
    return render_template(
        "landing.html",
        categories=CATEGORIES,
        stats=_landing_stats(),
    )


# ---- Citizen Mobile Number + OTP Authentication ----

@public_bp.route("/login", methods=["GET", "POST"])
def citizen_login():
    next_url = _safe_next(request.args.get("next") or request.form.get("next"))
    if current_citizen() and request.method == "GET":
        return redirect(next_url)

    if request.method == "POST":
        phone = (request.form.get("phone") or "").strip().replace(" ", "")
        if phone.startswith("+91"):
            phone = phone[3:]
        if not phone.isdigit() or len(phone) != 10:
            return render_template(
                "citizen_login.html",
                error=t("err_phone_invalid"),
                phone=phone,
                next_url=next_url,
            ), 400

        try:
            # Invalidate previous unused OTPs for this phone
            OtpCode.query.filter_by(phone=phone, used=False).update({"used": True})
            otp_code = f"{secrets.randbelow(10**6):06d}"
            db.session.add(OtpCode(
                phone=phone,
                code_hash=generate_password_hash(otp_code),
                expires_at=utcnow() + timedelta(minutes=OTP_EXPIRY_MINUTES),
                attempts=0,
                used=False,
            ))
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logging.exception("Failed to create OTP record (check that `flask --app app upgrade-db` has been run)")
            return render_template(
                "citizen_login.html",
                error=t("err_otp_db_unavailable"),
                phone=phone,
                next_url=next_url,
            ), 503

        sms_sent = _send_otp_sms(phone, otp_code)
        session["otp_phone"] = phone
        session["otp_next"] = next_url
        if not sms_sent:
            # Demo mode: display OTP on verification screen when SMS provider is not configured
            session["otp_demo_code"] = otp_code
        else:
            session.pop("otp_demo_code", None)
        return redirect(url_for("public.verify_otp"))

    return render_template("citizen_login.html", next_url=next_url)


@public_bp.route("/verify-otp", methods=["GET", "POST"])
def verify_otp():
    phone = session.get("otp_phone")
    next_url = _safe_next(session.get("otp_next"))
    if not phone:
        return redirect(url_for("public.citizen_login", next=next_url))

    demo_code = session.get("otp_demo_code")
    if request.method == "POST":
        entered = (request.form.get("otp") or "").strip()
        if not entered.isdigit() or len(entered) != 6:
            return render_template(
                "citizen_verify.html",
                phone=phone,
                demo_code=demo_code,
                error=t("err_otp_format"),
            ), 400

        otp_row = (
            OtpCode.query.filter_by(phone=phone, used=False)
            .order_by(OtpCode.created_at.desc())
            .first()
        )
        if not otp_row:
            return render_template(
                "citizen_verify.html",
                phone=phone,
                demo_code=demo_code,
                error=t("err_otp_missing"),
            ), 400
        if otp_row.expires_at < utcnow():
            otp_row.used = True
            db.session.commit()
            return render_template(
                "citizen_verify.html",
                phone=phone,
                demo_code=None,
                error=t("err_otp_expired"),
            ), 400
        if otp_row.attempts >= OTP_MAX_ATTEMPTS:
            otp_row.used = True
            db.session.commit()
            return render_template(
                "citizen_verify.html",
                phone=phone,
                demo_code=None,
                error=t("err_otp_attempts"),
            ), 400

        otp_row.attempts += 1
        if not check_password_hash(otp_row.code_hash, entered):
            db.session.commit()
            remaining = max(0, OTP_MAX_ATTEMPTS - otp_row.attempts)
            return render_template(
                "citizen_verify.html",
                phone=phone,
                demo_code=demo_code,
                error=f"{t('err_otp_wrong')} {remaining} {t('err_otp_left')}",
            ), 401

        otp_row.used = True
        citizen = Citizen.query.filter_by(phone=phone).first()
        if not citizen:
            citizen = Citizen(phone=phone, last_login_at=utcnow())
            db.session.add(citizen)
            db.session.flush()
        else:
            citizen.last_login_at = utcnow()
        db.session.commit()

        session["citizen_id"] = citizen.id
        session.pop("otp_phone", None)
        session.pop("otp_next", None)
        session.pop("otp_demo_code", None)
        flash(t("flash_otp_verified"), "success")
        return redirect(next_url)

    return render_template("citizen_verify.html", phone=phone, demo_code=demo_code)


@public_bp.route("/logout", methods=["POST"])
def citizen_logout():
    session.pop("citizen_id", None)
    session.pop("otp_phone", None)
    session.pop("otp_demo_code", None)
    flash(t("flash_signed_out"), "info")
    return redirect(url_for("public.home"))


@public_bp.route("/account")
@citizen_login_required
def citizen_account():
    citizen = current_citizen()
    incidents = (
        Incident.query.filter_by(citizen_id=citizen.id)
        .order_by(Incident.created_at.desc())
        .all()
    )
    events_by_incident = {}
    if incidents:
        ids = [i.id for i in incidents]
        for ev in CredibilityEvent.query.filter(
            CredibilityEvent.incident_id.in_(ids),
            CredibilityEvent.actor_type == "citizen",
            CredibilityEvent.actor_id == citizen.id,
        ).all():
            try:
                breakdown = json.loads(ev.breakdown_json) if ev.breakdown_json else []
            except (TypeError, ValueError):
                breakdown = []
            events_by_incident[ev.incident_id] = {
                "score": ev.score,
                "summary": ev.summary,
                "breakdown": breakdown,
            }
    standing, tone = standing_for_citizen(citizen.avg_rating)
    supported_incidents = (
        db.session.query(Incident)
        .join(TicketSupport, TicketSupport.incident_id == Incident.id)
        .filter(TicketSupport.citizen_id == citizen.id)
        .order_by(TicketSupport.created_at.desc())
        .all()
    )
    return render_template(
        "citizen_account.html",
        citizen=citizen,
        standing=standing,
        tone=tone,
        incidents=incidents,
        supported_incidents=supported_incidents,
        events_by_incident=events_by_incident,
    )


# ---- Reporting Flow (requires verified citizen OTP session) ----

@public_bp.route("/report")
@citizen_login_required
def report():
    initial_category = request.args.get("category", "")
    if initial_category not in CATEGORIES:
        initial_category = ""
    return render_template(
        "report.html",
        categories=CATEGORIES,
        escalation_words=ESCALATION_WORDS,
        initial_category=initial_category,
        citizen=current_citizen(),
    )


@public_bp.route("/api/detect-category", methods=["POST"])
def detect_category_api():
    file = request.files.get("photo")
    if not file:
        return jsonify({"suggestion": None})
    from .ai_hook import detect_category
    return jsonify({"suggestion": detect_category(file.read())})


@public_bp.route("/report/submit", methods=["POST"])
@citizen_login_required
def report_submit():
    citizen = current_citizen()
    category = (request.form.get("category") or "").strip()
    sub_issue = (request.form.get("sub_issue") or "").strip()
    description = (request.form.get("description") or "").strip()
    address = (request.form.get("address") or "").strip()
    name = (request.form.get("reporter_name") or "").strip() or citizen.name
    phone = citizen.phone

    errors = []
    if not category or category not in CATEGORIES:
        errors.append(t("err_choose_category"))
    valid_sub_issues = [x[0] for x in CATEGORIES.get(category, {}).get("sub_issues", [])]
    if sub_issue and sub_issue not in valid_sub_issues:
        errors.append(t("err_invalid_sub_issue"))
    if len(description) < 10:
        errors.append(t("err_desc_short"))
    if not address:
        errors.append(t("err_missing_location"))
    if errors:
        return render_template(
            "report.html",
            categories=CATEGORIES,
            escalation_words=ESCALATION_WORDS,
            errors=errors,
            form=request.form,
            initial_category=category if category in CATEGORIES else "",
            citizen=citizen,
        ), 400

    try:
        photo_url = upload_file(request.files.get("photo"), "citizen") if request.files.get("photo") else None
        video_url = upload_file(request.files.get("video"), "citizen") if request.files.get("video") else None
    except Exception as exc:
        return render_template(
            "report.html",
            categories=CATEGORIES,
            escalation_words=ESCALATION_WORDS,
            errors=[f"{t('err_upload_failed')}: {exc}", t("err_try_again")],
            form=request.form,
            initial_category=category if category in CATEGORIES else "",
            citizen=citizen,
        ), 502

    created = utcnow()
    tier, target_hours = classify(category, sub_issue, description)
    eta = estimated_completion(created, target_hours)
    stored_sub_issue = sub_issue or f"General {category} issue"
    incident = Incident(
        code=f"P-{uuid.uuid4().hex[:12]}",
        category=category,
        sub_issue=stored_sub_issue,
        department=CATEGORIES[category]["department"],
        description=description,
        tier=tier,
        status="Reported",
        address=address,
        latitude=_parse_float(request.form.get("latitude")),
        longitude=_parse_float(request.form.get("longitude")),
        photo_url=photo_url,
        video_url=video_url,
        reporter_name=name,
        reporter_phone=phone,
        citizen_id=citizen.id,
        created_at=created,
        original_estimated_completion=eta,
        estimated_completion=eta,
    )
    try:
        if name and not citizen.name:
            citizen.name = name
        citizen.reports_count = (citizen.reports_count or 0) + 1
        db.session.add(incident)
        db.session.flush()
        incident.code = f"CIV-{incident.id:04d}"
        db.session.add(StatusEvent(
            incident_id=incident.id,
            status="Reported",
            note="Verified citizen submitted report",
            actor=f"citizen (••••{phone[-4:]})",
        ))
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        logging.exception("Could not save citizen report")
        return render_template(
            "report.html",
            categories=CATEGORIES,
            escalation_words=ESCALATION_WORDS,
            errors=[t("err_save_failed")],
            form=request.form,
            initial_category=category if category in CATEGORIES else "",
            citizen=citizen,
        ), 503
    return render_template("confirmation.html", incident=incident)


# ---- Public Tracking & Transparency Leaderboard ----

@public_bp.route("/api/duplicates")
def detect_duplicates_api():
    """Return up to 3 nearby open tickets in the same category (within 50m).

    Never returns reporter PII, descriptions, or photos. Fails open with an
    empty list so reporting always continues cleanly.
    """
    try:
        category = (request.args.get("category") or "").strip()
        lat = _parse_float(request.args.get("lat"))
        lon = _parse_float(request.args.get("lon"))
        if not category or category not in CATEGORIES or lat is None or lon is None:
            return jsonify({"matches": []})
        matches = find_nearby_open_incidents(category, lat, lon, radius_m=50.0, limit=3)
        return jsonify({"matches": matches})
    except Exception:
        logging.exception("Duplicate check failed; continuing report flow")
        return jsonify({"matches": []})


@public_bp.route("/incidents/<code>/support", methods=["POST"])
@citizen_login_required
def support_incident(code):
    incident = Incident.query.filter_by(code=code).first_or_404()
    citizen = current_citizen()

    if incident.status in ("Completed", "Rejected"):
        flash(t("err_support_closed"), "error")
        return redirect(url_for("public.track", code=code))

    if incident.citizen_id == citizen.id:
        abort(403)

    existing = TicketSupport.query.filter_by(
        incident_id=incident.id, citizen_id=citizen.id
    ).first()
    if existing:
        flash(t("err_support_duplicate"), "error")
        return redirect(url_for("public.track", code=code))

    db.session.add(TicketSupport(incident_id=incident.id, citizen_id=citizen.id))
    escalated = False
    try:
        db.session.flush()
        supporter_count = TicketSupport.query.filter_by(incident_id=incident.id).count()
        if (
            supporter_count >= SUPPORT_ESCALATION_THRESHOLD
            and not incident.priority_escalated_by_support
        ):
            incident.priority_escalated_by_support = True
            current_level = TIER_LEVEL.get(incident.tier, 0)
            if current_level < 3:
                old_tier = incident.tier
                new_tier = LEVEL_TIER[current_level + 1]
                incident.tier = new_tier
                base = incident.verified_at or incident.created_at
                candidate_eta = estimated_completion(base, TARGET_HOURS[new_tier])
                # Never push ETA later
                if candidate_eta < incident.estimated_completion:
                    incident.estimated_completion = candidate_eta
                db.session.add(StatusEvent(
                    incident_id=incident.id,
                    status="Priority Escalated",
                    note=f"Reached {supporter_count} supporters: priority raised from {old_tier} to {new_tier}",
                    actor="system",
                ))
                escalated = True
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash(t("err_support_duplicate"), "error")
        return redirect(url_for("public.track", code=code))

    flash(t("flash_support_escalated" if escalated else "flash_support_added"), "success")
    return redirect(url_for("public.track", code=code))


@public_bp.route("/track")
@public_bp.route("/track/<code>")
def track(code=None):
    incident = Incident.query.filter_by(code=code).first() if code else None
    if code and not incident:
        return render_template("track.html", incident=None, code=code, not_found=True), 404
    cred = get_incident_credibility_snapshot(incident) if incident else None
    work_rating = WorkRating.query.filter_by(incident_id=incident.id).first() if incident else None
    citizen = current_citizen()
    can_rate = bool(
        incident
        and citizen
        and incident.status == "Completed"
        and incident.citizen_id == citizen.id
        and work_rating is None
    )
    supporter_count = TicketSupport.query.filter_by(incident_id=incident.id).count() if incident else 0
    is_reporter = bool(incident and citizen and incident.citizen_id == citizen.id)
    already_supported = bool(
        incident
        and citizen
        and TicketSupport.query.filter_by(incident_id=incident.id, citizen_id=citizen.id).first()
    )
    can_support = bool(
        incident
        and incident.status not in ("Completed", "Rejected")
        and citizen
        and not is_reporter
        and not already_supported
    )
    return render_template(
        "track.html",
        incident=incident,
        code=code,
        cred=cred,
        work_rating=work_rating,
        can_rate=can_rate,
        supporter_count=supporter_count,
        already_supported=already_supported,
        is_reporter=is_reporter,
        can_support=can_support,
    )


@public_bp.route("/track/<code>/rate", methods=["POST"])
@citizen_login_required
def rate_completed_work(code):
    incident = Incident.query.filter_by(code=code).first_or_404()
    citizen = current_citizen()

    if incident.citizen_id != citizen.id:
        abort(403)
    if incident.status != "Completed":
        flash(t("err_rate_incomplete"), "error")
        return redirect(url_for("public.track", code=code))

    existing = WorkRating.query.filter_by(incident_id=incident.id).first()
    if existing:
        flash(t("err_rate_duplicate"), "error")
        return redirect(url_for("public.track", code=code))

    was_fixed_raw = (request.form.get("was_fixed") or "").strip().lower()
    if was_fixed_raw not in ("yes", "no"):
        flash(t("err_rate_yesno"), "error")
        return redirect(url_for("public.track", code=code))
    was_fixed = was_fixed_raw == "yes"

    try:
        stars = int(request.form.get("stars") or "0")
    except (TypeError, ValueError):
        stars = 0
    if stars < 1 or stars > 5:
        flash(t("err_rate_stars"), "error")
        return redirect(url_for("public.track", code=code))

    comment = (request.form.get("comment") or "").strip()[:500] or None

    rating = WorkRating(
        incident_id=incident.id,
        citizen_id=citizen.id,
        was_fixed=was_fixed,
        stars=stars,
        comment=comment,
    )
    db.session.add(rating)
    actor = f"citizen (••••{citizen.phone[-4:]})"
    if not was_fixed:
        incident.needs_super_admin_review = True
        note = f"Citizen reported issue NOT fixed ({stars}/5 stars)"
        if comment:
            note += f" — {comment}"
        db.session.add(StatusEvent(
            incident_id=incident.id,
            status="Not Fixed Flagged",
            note=note,
            actor=actor,
        ))
    else:
        note = f"Citizen confirmed fixed ({stars}/5 stars)"
        if comment:
            note += f" — {comment}"
        db.session.add(StatusEvent(
            incident_id=incident.id,
            status="Citizen Feedback",
            note=note,
            actor=actor,
        ))

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash(t("err_rate_duplicate"), "error")
        return redirect(url_for("public.track", code=code))

    if not was_fixed:
        flash(t("flash_rate_flagged"), "info")
    else:
        flash(t("flash_rate_saved"), "success")
    return redirect(url_for("public.track", code=code))


@public_bp.route("/credibility")
def credibility_board():
    admins = User.query.filter_by(role="department").order_by(
        User.avg_rating.desc().nullslast(), User.display_name.asc()
    ).all()
    admin_rows = []
    for u in admins:
        label, tone = standing_for_admin(u.avg_rating)
        dept_total = Incident.query.filter_by(department=u.department).count()
        dept_done = Incident.query.filter_by(department=u.department, status="Completed").count()
        wr_avg, wr_count = (
            db.session.query(func.avg(WorkRating.stars), func.count(WorkRating.id))
            .join(Incident, WorkRating.incident_id == Incident.id)
            .filter(Incident.department == u.department)
            .one()
        )
        wr_fixed = (
            db.session.query(func.count(WorkRating.id))
            .join(Incident, WorkRating.incident_id == Incident.id)
            .filter(Incident.department == u.department, WorkRating.was_fixed.is_(True))
            .scalar()
        ) or 0
        admin_rows.append({
            "user": u,
            "standing": label,
            "tone": tone,
            "total": dept_total,
            "completed": dept_done,
            "avg_work_stars": round(float(wr_avg), 1) if wr_avg is not None else None,
            "work_rating_count": int(wr_count or 0),
            "fixed_pct": round((wr_fixed / wr_count) * 100) if wr_count else None,
        })

    # Response teams: show rating only (no raw formula breakdown showcased)
    teams = Resource.query.order_by(
        Resource.avg_rating.desc().nullslast(), Resource.department.asc(), Resource.name.asc()
    ).all()
    team_rows = [
        {"resource": r, "tone": rating_band(r.avg_rating)}
        for r in teams
    ]
    return render_template("credibility.html", admin_rows=admin_rows, team_rows=team_rows)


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
        "description": incident.description,
        "address": incident.address,
        "latitude": incident.latitude,
        "longitude": incident.longitude,
        "photo_url": incident.photo_url,
        "video_url": incident.video_url,
        "completion_photo_url": incident.completion_photo_url,
        "completion_note": incident.completion_note,
        "inspection_team_name": incident.inspection_team_name,
        "extension_count": incident.extension_count,
        "extension_reason": incident.extension_reason,
        "work_updates_count": incident.work_updates_count,
        "admin_score": incident.admin_score,
        "team_score": incident.team_score,
        "citizen_score": incident.citizen_score,
        "supporter_count": TicketSupport.query.filter_by(incident_id=incident.id).count(),
        "created_at": incident.created_at.isoformat(),
        "estimated_completion": incident.estimated_completion.isoformat(),
        "completed_at": incident.completed_at.isoformat() if incident.completed_at else None,
        "rejected_reason": incident.rejected_reason,
        "timeline": [{"status": e.status, "note": e.note, "actor": e.actor,
                      "created_at": e.created_at.isoformat()} for e in events],
    })
