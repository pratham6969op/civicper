import os
from flask import Flask, abort, redirect, request, session, send_from_directory
from .config import Config
from .models import db


def create_app(config=None):
    app = Flask(__name__, template_folder="../templates", static_folder="../static")
    app.config.from_object(Config)
    if config:
        app.config.update(config)

    db.init_app(app)

    @app.after_request
    def add_asset_headers(response):
        if request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
        return response

    @app.route("/static/<path:filename>")
    def serve_static(filename):
        return send_from_directory(app.static_folder, filename)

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
        from .auth import current_user, current_citizen
        from .credibility import standing_for_admin, standing_for_citizen, rating_band
        from .translations import (
            t, t_category, t_sub_issue, t_status, t_tier, t_dept, t_standing,
            get_lang, SUPPORTED_LANGS, LANG_LABELS, js_translations,
        )
        lang = get_lang()
        return {
            "csrf_token": session["_csrf_token"],
            "current_user": current_user,
            "current_citizen": current_citizen,
            "standing_for_admin": standing_for_admin,
            "standing_for_citizen": standing_for_citizen,
            "rating_band": rating_band,
            "t": t,
            "t_category": t_category,
            "t_sub_issue": t_sub_issue,
            "t_status": t_status,
            "t_tier": t_tier,
            "t_dept": t_dept,
            "t_standing": t_standing,
            "current_lang": lang,
            "supported_langs": SUPPORTED_LANGS,
            "lang_labels": LANG_LABELS,
            "i18n_js": js_translations(lang),
        }

    return app
