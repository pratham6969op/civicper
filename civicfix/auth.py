from functools import wraps
from flask import session, redirect, url_for, abort
from .models import User


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("staff.login"))
        return view(*args, **kwargs)
    return wrapped


def current_user():
    user_id = session.get("user_id")
    return User.query.get(user_id) if user_id else None


def visible_incidents():
    from .models import Incident
    user = current_user()
    if not user:
        return Incident.query.filter(False)
    if user.role == "super_admin":
        return Incident.query
    return Incident.query.filter_by(department=user.department)


def get_visible_incident(code):
    from flask import abort
    from .models import Incident
    incident = Incident.query.filter_by(code=code).first_or_404()
    user = current_user()
    if user.role != "super_admin" and incident.department != user.department:
        abort(403)
    return incident
