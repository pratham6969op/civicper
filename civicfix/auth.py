from functools import wraps
from flask import session, redirect, url_for, abort, request
from .models import db, User, Citizen


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("staff.login"))
        return view(*args, **kwargs)
    return wrapped


def super_admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("staff.login"))
        user = current_user()
        if not user or user.role != "super_admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def citizen_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        citizen = current_citizen()
        if not citizen:
            next_url = request.full_path.rstrip("?") if request.method == "GET" else url_for("public.report")
            return redirect(url_for("public.citizen_login", next=next_url))
        return view(*args, **kwargs)
    return wrapped


def current_user():
    user_id = session.get("user_id")
    return db.session.get(User, user_id) if user_id else None


def current_citizen():
    citizen_id = session.get("citizen_id")
    return db.session.get(Citizen, citizen_id) if citizen_id else None


def visible_incidents():
    from .models import Incident
    user = current_user()
    if not user:
        return Incident.query.filter(False)
    if user.role == "super_admin":
        return Incident.query
    return Incident.query.filter_by(department=user.department)


def get_visible_incident(code):
    from .models import Incident
    incident = Incident.query.filter_by(code=code).first_or_404()
    user = current_user()
    if user.role != "super_admin" and incident.department != user.department:
        abort(403)
    return incident
