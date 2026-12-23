"""CivicFix 10-point Credibility & Transparency Scoring Engine.

Scores all three participants per incident on a 0–10 scale and keeps rolling
averages up to date on User (departmental admin), Resource (response team),
and Citizen records.
"""

import json
from sqlalchemy import func
from .models import db, User, Resource, Citizen, Assignment, CredibilityEvent, utcnow

# SLA windows (hours) by incident priority tier
INSPECTION_WINDOW_HOURS = {"critical": 1.0, "high": 2.0, "medium": 4.0, "low": 8.0}
ARRIVAL_WINDOW_HOURS = {"critical": 1.0, "high": 2.0, "medium": 4.0, "low": 8.0}


def _clamp10(value):
    return round(max(0.0, min(10.0, float(value))), 1)


def _hours_between(start, end):
    if not start or not end:
        return None
    return max(0.0, (end - start).total_seconds() / 3600.0)


def standing_for_admin(score):
    if score is None:
        return ("Unrated", "muted")
    if score >= 8.5:
        return ("Exemplary", "low")
    if score >= 7.0:
        return ("Good", "brand")
    if score >= 5.0:
        return ("Watchlist", "medium")
    return ("Alert", "critical")


def standing_for_citizen(score):
    if score is None:
        return ("New Citizen", "muted")
    if score >= 8.5:
        return ("Verified Citizen", "low")
    if score >= 6.5:
        return ("Trusted", "brand")
    if score >= 4.0:
        return ("Standard", "medium")
    return ("Low Credibility", "critical")


def rating_band(score):
    if score is None:
        return "muted"
    if score >= 8.5:
        return "low"
    if score >= 7.0:
        return "brand"
    if score >= 5.0:
        return "medium"
    return "critical"


def score_admin(incident):
    """Score departmental admin handling out of 10.0 with transparent breakdown."""
    window = INSPECTION_WINDOW_HOURS.get(incident.tier, 4.0)
    breakdown = []

    if incident.status == "Rejected":
        inspect_h = _hours_between(incident.created_at, incident.inspection_dispatched_at)
        if incident.inspection_dispatched_at:
            if inspect_h is not None and inspect_h <= window:
                inspect_pts, note = 5.0, f"Checking team sent in {inspect_h:.1f}h (within {window:.0f}h SLA)"
            elif inspect_h is not None and inspect_h <= window * 2:
                inspect_pts, note = 3.5, f"Checking team sent late ({inspect_h:.1f}h vs {window:.0f}h SLA)"
            else:
                inspect_pts, note = 2.0, "Checking team dispatched very late"
        else:
            inspect_pts, note = 3.5, "Rejected directly without field inspection team"
        breakdown.append({"label": "Inspection verification", "points": inspect_pts, "max": 5.0, "note": note})

        end_h = _hours_between(incident.created_at, incident.scored_at or utcnow())
        reason_ok = bool((incident.rejected_reason or "").strip())
        if reason_ok and (end_h is None or end_h <= window * 2):
            closure_pts, c_note = 5.0, "Clear rejection reason logged promptly"
        elif reason_ok:
            closure_pts, c_note = 3.5, "Reason logged, response was delayed"
        else:
            closure_pts, c_note = 0.0, "Missing rejection reason"
        breakdown.append({"label": "Transparent closure", "points": closure_pts, "max": 5.0, "note": c_note})

        total = _clamp10(inspect_pts + closure_pts)
        summary = "Properly checked & closed rejected report" if total >= 8.5 else "Delayed or skipped field check on rejection"
        return total, breakdown, summary

    # 1. Immediate inspection dispatch (2.5 pts)
    if incident.inspection_dispatched_at:
        ih = _hours_between(incident.created_at, incident.inspection_dispatched_at)
        if ih is not None and ih <= window:
            p1, n1 = 2.5, f"Checking team dispatched in {ih:.1f}h (SLA {window:.0f}h)"
        elif ih is not None and ih <= window * 2:
            p1, n1 = 1.5, f"Late dispatch ({ih:.1f}h vs {window:.0f}h SLA)"
        else:
            p1, n1 = 0.5, f"Very late dispatch ({ih:.1f}h vs {window:.0f}h SLA)"
    else:
        p1, n1 = 0.5, "Skipped checking team (verified without field check)"
    breakdown.append({"label": "Inspection dispatch", "points": p1, "max": 2.5, "note": n1})

    # 2. Verification + simultaneous response team assignment (2.5 pts)
    assign_gap = _hours_between(incident.verified_at, incident.assigned_at)
    if incident.verified_at and incident.assigned_at:
        if assign_gap is not None and assign_gap <= 0.25:
            p2, n2 = 2.5, "Response team assigned simultaneously with confirmation"
        elif assign_gap is not None and assign_gap <= 2.0:
            p2, n2 = 1.5, f"Response team assigned {assign_gap:.1f}h after verification"
        elif assign_gap is not None and assign_gap <= 6.0:
            p2, n2 = 1.0, f"Delayed team assignment ({assign_gap:.1f}h after verification)"
        else:
            p2, n2 = 0.25, "Very slow team assignment after verification"
    else:
        p2, n2 = 0.0, "Verification or assignment timestamp missing"
    breakdown.append({"label": "Simultaneous team dispatch", "points": p2, "max": 2.5, "note": n2})

    # 3. Transparent status & work updates (2.0 pts)
    work_duration = _hours_between(incident.arrived_at or incident.assigned_at, incident.completed_at)
    updates = incident.work_updates_count or 0
    if updates >= 1:
        p3, n3 = 2.0, f"{updates} progress update{'s' if updates != 1 else ''} shared during work"
    elif work_duration is not None and work_duration <= 2.0:
        p3, n3 = 1.5, "Resolved quickly (<2h); no mid-work update required"
    else:
        p3, n3 = 0.5, "No progress update posted during extended work"
    breakdown.append({"label": "Progress transparency", "points": p3, "max": 2.0, "note": n3})

    # 4. Deadline / Extension honesty (1.0 pt)
    orig_eta = incident.original_estimated_completion or incident.estimated_completion
    ext_count = incident.extension_count or 0
    if incident.completed_at and orig_eta and incident.completed_at <= orig_eta:
        p4, n4 = 1.0, "Completed on or before original SLA"
    elif ext_count > 0 and incident.completed_at and incident.completed_at <= incident.estimated_completion:
        p4, n4 = 0.75, f"Proactively extended ({ext_count}x) with reason & met new ETA"
    elif ext_count > 0:
        p4, n4 = 0.25, "Extended ETA but still missed revised deadline"
    else:
        p4, n4 = 0.0, "Missed original ETA without posting an extension"
    breakdown.append({"label": "Deadline honesty", "points": p4, "max": 1.0, "note": n4})

    # 5. Completion proof & note (2.0 pts)
    has_photo = bool(incident.completion_photo_url)
    has_note = bool((incident.completion_note or "").strip())
    if has_photo and has_note:
        p5, n5 = 2.0, "Completion proof photo & summary note attached"
    elif has_photo:
        p5, n5 = 1.5, "Completion photo attached (no summary note)"
    elif has_note:
        p5, n5 = 0.75, "Summary note logged without proof photo"
    else:
        p5, n5 = 0.0, "Missing completion proof and note"
    breakdown.append({"label": "Completion proof", "points": p5, "max": 2.0, "note": n5})

    total = _clamp10(p1 + p2 + p3 + p4 + p5)
    if total >= 8.5:
        summary = "Full transparent workflow executed on time"
    elif total >= 7.0:
        summary = "Good handling with minor delay or missing note"
    elif total >= 5.0:
        summary = "Watchlist: delayed action or missing update"
    else:
        summary = "Accountability alert: missed SLA or skipped steps"
    return total, breakdown, summary


def score_team(incident, assignment=None):
    """Score response team out of 10.0 (internal breakdown; UI displays rating only)."""
    window = ARRIVAL_WINDOW_HOURS.get(incident.tier, 4.0)
    assigned_at = (assignment.assigned_at if assignment else None) or incident.assigned_at
    arrived_at = (assignment.arrived_at if assignment else None) or incident.arrived_at
    finished_at = incident.completed_at or utcnow()

    # Arrival time (3.5 pts)
    ah = _hours_between(assigned_at, arrived_at)
    if ah is not None:
        if ah <= window:
            p1, n1 = 3.5, f"Arrived in {ah:.1f}h"
        elif ah <= window * 1.5:
            p1, n1 = 2.2, f"Arrived slightly late ({ah:.1f}h)"
        elif ah <= window * 2.5:
            p1, n1 = 1.0, f"Late arrival ({ah:.1f}h)"
        else:
            p1, n1 = 0.0, f"Very late arrival ({ah:.1f}h)"
    else:
        p1, n1 = 1.5, "Arrival timestamp not logged"

    # Work updates (2.5 pts)
    updates = incident.work_updates_count or 0
    work_h = _hours_between(arrived_at or assigned_at, finished_at)
    if updates >= 2:
        p2, n2 = 2.5, f"{updates} work updates logged"
    elif updates == 1:
        p2, n2 = 1.8, "1 work update logged"
    elif work_h is not None and work_h <= 2.0:
        p2, n2 = 2.0, "Quick resolution under 2h"
    else:
        p2, n2 = 0.5, "No work updates during long task"

    # Finishing on time & quality (4.0 pts)
    orig_eta = incident.original_estimated_completion or incident.estimated_completion
    if orig_eta and finished_at <= orig_eta:
        p3, n3 = 4.0, "Completed on schedule"
    elif incident.extension_count and finished_at <= incident.estimated_completion:
        p3, n3 = 3.0, "Completed within approved extension"
    elif orig_eta and _hours_between(orig_eta, finished_at) <= 6.0:
        p3, n3 = 2.0, "Slightly past ETA"
    else:
        p3, n3 = 0.8, "Significantly overdue"

    if not incident.completion_photo_url:
        p3 = max(0.0, p3 - 1.5)
        n3 += " (missing proof photo)"

    total = _clamp10(p1 + p2 + p3)
    breakdown = [
        {"label": "Arrival", "points": p1, "max": 3.5, "note": n1},
        {"label": "Updates", "points": p2, "max": 2.5, "note": n2},
        {"label": "Completion", "points": p3, "max": 4.0, "note": n3},
    ]
    return total, breakdown, f"Team performance rating {total:.1f}/10"


def score_citizen(incident):
    """Score citizen report credibility out of 10.0."""
    breakdown = []

    # 1. Genuine outcome (5.0 pts)
    if incident.status == "Rejected":
        rtype = (incident.rejection_type or "false").lower()
        if rtype == "duplicate":
            p1, n1 = 3.0, "Duplicate report (submitted in good faith)"
        else:
            p1, n1 = 0.0, "Confirmed false or invalid report"
    else:
        p1, n1 = 5.0, "Verified genuine civic issue"
    breakdown.append({"label": "Genuineness", "points": p1, "max": 5.0, "note": n1})

    # 2. Visual proof (2.5 pts)
    if incident.photo_url or incident.video_url:
        p2, n2 = 2.5, "Proper photo/video evidence attached"
    else:
        p2, n2 = 0.5, "No photo or video attached"
    breakdown.append({"label": "Photo / video proof", "points": p2, "max": 2.5, "note": n2})

    # 3. Description quality (1.5 pts)
    dlen = len((incident.description or "").strip())
    if dlen >= 40:
        p3, n3 = 1.5, f"Clear detailed description ({dlen} chars)"
    elif dlen >= 20:
        p3, n3 = 1.0, f"Adequate description ({dlen} chars)"
    else:
        p3, n3 = 0.5, f"Brief description ({dlen} chars)"
    breakdown.append({"label": "Description quality", "points": p3, "max": 1.5, "note": n3})

    # 4. Exact location pin (1.0 pt)
    if incident.latitude is not None and incident.longitude is not None:
        p4, n4 = 1.0, "Exact map/GPS coordinates pinned"
    else:
        p4, n4 = 0.5, "Text address only (no map pin)"
    breakdown.append({"label": "Location accuracy", "points": p4, "max": 1.0, "note": n4})

    total = p1 + p2 + p3 + p4
    if incident.status == "Rejected" and (incident.rejection_type or "false").lower() == "false":
        total = min(2.0, total)
        summary = "Penalized: false/invalid complaint"
    elif total >= 8.5:
        summary = "High-credibility verified report"
    elif total >= 6.5:
        summary = "Credible report (missing media or detail)"
    else:
        summary = "Low score — add clear photo, detail, and pin"
    return _clamp10(total), breakdown, summary


def _upsert_event(incident_id, actor_type, actor_id, score, breakdown, summary):
    existing = CredibilityEvent.query.filter_by(
        incident_id=incident_id, actor_type=actor_type, actor_id=actor_id
    ).first()
    payload = json.dumps(breakdown)
    if existing:
        existing.score = score
        existing.breakdown_json = payload
        existing.summary = summary
        existing.created_at = utcnow()
    else:
        db.session.add(CredibilityEvent(
            incident_id=incident_id,
            actor_type=actor_type,
            actor_id=actor_id,
            score=score,
            max_score=10.0,
            breakdown_json=payload,
            summary=summary,
        ))


def recompute_actor_average(actor_type, actor_id):
    avg_val, count_val = db.session.query(
        func.avg(CredibilityEvent.score), func.count(CredibilityEvent.id)
    ).filter_by(actor_type=actor_type, actor_id=actor_id).one()

    rounded_avg = round(float(avg_val), 2) if avg_val is not None else None
    if actor_type == "admin":
        user = db.session.get(User, actor_id)
        if user:
            user.avg_rating = rounded_avg
            user.rating_count = int(count_val or 0)
    elif actor_type == "team":
        res = db.session.get(Resource, actor_id)
        if res:
            res.avg_rating = rounded_avg
            res.rating_count = int(count_val or 0)
    elif actor_type == "citizen":
        cit = db.session.get(Citizen, actor_id)
        if cit:
            cit.avg_rating = rounded_avg
            cit.rating_count = int(count_val or 0)


def record_incident_scores(incident, admin_user=None):
    """Calculate, persist, and average scores for admin, response team(s), and citizen."""
    now = utcnow()
    incident.scored_at = now

    # Resolve handling admin (prefer recorded handler, fall back to acting dept admin)
    handler = None
    if incident.handled_by_id:
        handler = db.session.get(User, incident.handled_by_id)
    if not handler and admin_user and admin_user.role == "department":
        handler = admin_user
        incident.handled_by_id = admin_user.id
    if not handler:
        handler = User.query.filter_by(role="department", department=incident.department).first()
        if handler:
            incident.handled_by_id = handler.id

    if handler:
        a_score, a_break, a_summary = score_admin(incident)
        incident.admin_score = a_score
        _upsert_event(incident.id, "admin", handler.id, a_score, a_break, a_summary)
        db.session.flush()
        recompute_actor_average("admin", handler.id)

    # Response teams (only for non-rejected completed jobs with assignments)
    if incident.status == "Completed":
        assignments = Assignment.query.filter_by(incident_id=incident.id).all()
        team_scores = []
        for a in assignments:
            t_score, t_break, t_summary = score_team(incident, a)
            a.team_score = t_score
            team_scores.append(t_score)
            _upsert_event(incident.id, "team", a.resource_id, t_score, t_break, t_summary)
            db.session.flush()
            recompute_actor_average("team", a.resource_id)
        if team_scores:
            incident.team_score = round(sum(team_scores) / len(team_scores), 1)

    # Citizen
    if incident.citizen_id:
        c_score, c_break, c_summary = score_citizen(incident)
        incident.citizen_score = c_score
        _upsert_event(incident.id, "citizen", incident.citizen_id, c_score, c_break, c_summary)
        cit = db.session.get(Citizen, incident.citizen_id)
        if cit and incident.status == "Rejected" and (incident.rejection_type or "false") == "false":
            cit.false_reports_count = (cit.false_reports_count or 0) + 1
        db.session.flush()
        recompute_actor_average("citizen", incident.citizen_id)


def get_incident_credibility_snapshot(incident):
    """Return structured transparency data for templates."""
    events = CredibilityEvent.query.filter_by(incident_id=incident.id).all()
    data = {"admin": None, "teams": [], "citizen": None}
    for e in events:
        try:
            breakdown = json.loads(e.breakdown_json) if e.breakdown_json else []
        except (TypeError, ValueError):
            breakdown = []
        if e.actor_type == "admin":
            u = db.session.get(User, e.actor_id)
            label, tone = standing_for_admin(e.score)
            data["admin"] = {
                "name": u.display_name if u else "Department Admin",
                "score": e.score,
                "avg": u.avg_rating if u else None,
                "standing": label,
                "tone": tone,
                "summary": e.summary,
                "breakdown": breakdown,
            }
        elif e.actor_type == "team":
            r = db.session.get(Resource, e.actor_id)
            # Per spec: display rating only for response teams (no raw breakdown showcased)
            data["teams"].append({
                "name": r.name if r else "Response Team",
                "type": r.type if r else "crew",
                "score": e.score,
                "avg": r.avg_rating if r else None,
                "tone": rating_band(e.score),
            })
        elif e.actor_type == "citizen":
            cit = db.session.get(Citizen, e.actor_id)
            label, tone = standing_for_citizen(e.score)
            data["citizen"] = {
                "phone_masked": f"••••••{cit.phone[-4:]}" if cit and len(cit.phone) >= 4 else "Verified",
                "score": e.score,
                "avg": cit.avg_rating if cit else None,
                "standing": label,
                "tone": tone,
                "summary": e.summary,
                "breakdown": breakdown,
            }
    return data
