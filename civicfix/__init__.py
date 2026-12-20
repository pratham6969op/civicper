import os
from flask import Flask, abort, redirect, request, session
from .config import Config
from .models import db


def create_app(config=None):
    app = Flask(__name__, template_folder="../templates", static_folder="../static")
    app.config.from_object(Config)
    if config:
        app.config.update(config)

    db.init_app(app)

    from .routes_public import public_bp
    from .routes_staff import staff_bp
    from .cli import register_cli

    app.register_blueprint(public_bp)
    app.register_blueprint(staff_bp)
    register_cli(app)

    @app.before_request
    def csrf_protection():
        if app.config.get("TESTING"):
            return
        if request.method == "POST":
            token = session.get("_csrf_token")
            supplied = request.form.get("_csrf_token") or request.headers.get("X-CSRF-Token")
            if not token or supplied != token:
                abort(400, "Invalid or missing CSRF token")

    @app.context_processor
    def inject_csrf():
        import secrets
        if "_csrf_token" not in session:
            session["_csrf_token"] = secrets.token_hex(32)
        from .auth import current_user
        return {"csrf_token": session["_csrf_token"], "current_user": current_user}

    return app
