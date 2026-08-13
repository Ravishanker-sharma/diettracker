import functools

import requests
from flask import Flask, flash, redirect, render_template, request, session as flask_session, url_for
from sqlalchemy.orm import joinedload

import config
from db import Entry, SessionLocal, Setting, User, apply_schema


def send_telegram_message(chat_id: int, text: str) -> tuple[bool, str]:
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=15,
        )
        resp.raise_for_status()
        return True, "sent"
    except requests.exceptions.RequestException as e:
        return False, str(e)


def create_app():
    apply_schema()

    app = Flask(__name__)
    app.secret_key = config.ADMIN_SECRET_KEY

    def login_required(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            if not flask_session.get("logged_in"):
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapped

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        if request.method == "POST":
            if (
                request.form.get("username") == config.ADMIN_USERNAME
                and request.form.get("password") == config.ADMIN_PASSWORD
            ):
                flask_session["logged_in"] = True
                return redirect(url_for("dashboard"))
            error = "Invalid credentials"
        return render_template("login.html", error=error)

    @app.route("/logout")
    def logout():
        flask_session.clear()
        return redirect(url_for("login"))

    @app.route("/")
    @login_required
    def dashboard():
        with SessionLocal() as db:
            user_count = db.query(User).count()
            entry_count = db.query(Entry).count()
        return render_template("dashboard.html", user_count=user_count, entry_count=entry_count)

    @app.route("/users", methods=["GET", "POST"])
    @login_required
    def users():
        with SessionLocal() as db:
            if request.method == "POST":
                telegram_id = request.form.get("telegram_id", "").strip()
                name = request.form.get("name", "").strip()
                if telegram_id:
                    db.add(User(telegram_id=int(telegram_id), name=name or None))
                    db.commit()
            
            search = request.args.get("search", "").strip()
            query = db.query(User)
            if search:
                query = query.filter(User.name.ilike(f"%{search}%"))
            all_users = query.order_by(User.id).all()
        return render_template("users.html", users=all_users, search=search)

    @app.route("/users/<int:user_id>/toggle", methods=["POST"])
    @login_required
    def toggle_user(user_id):
        with SessionLocal() as db:
            user = db.get(User, user_id)
            if user:
                user.is_active = not user.is_active
                db.commit()
        return redirect(url_for("users"))

    @app.route("/users/<int:user_id>/edit", methods=["POST"])
    @login_required
    def edit_user(user_id):
        name = request.form.get("name", "").strip()[:20]
        with SessionLocal() as db:
            user = db.get(User, user_id)
            if user:
                user.name = name or None
                db.commit()
        return redirect(url_for("users"))

    @app.route("/users/<int:user_id>/delete", methods=["POST"])
    @login_required
    def delete_user(user_id):
        with SessionLocal() as db:
            user = db.get(User, user_id)
            if user:
                db.delete(user)
                db.commit()
        return redirect(url_for("users"))

    @app.route("/users/<int:user_id>/message", methods=["POST"])
    @login_required
    def message_user(user_id):
        text = request.form.get("text", "").strip()
        with SessionLocal() as db:
            user = db.get(User, user_id)
        if user and text:
            ok, detail = send_telegram_message(user.telegram_id, text)
            flash("Message sent." if ok else f"Failed to send: {detail}")
        return redirect(url_for("users"))

    @app.route("/entries")
    @login_required
    def entries():
        with SessionLocal() as db:
            all_entries = (
                db.query(Entry)
                .options(joinedload(Entry.user))
                .order_by(Entry.entry_date.desc(), Entry.id.desc())
                .limit(200)
                .all()
            )
        return render_template("entries.html", entries=all_entries)

    @app.route("/settings", methods=["GET", "POST"])
    @login_required
    def settings():
        with SessionLocal() as db:
            if request.method == "POST":
                for key, value in request.form.items():
                    row = db.get(Setting, key)
                    if row:
                        row.value = value
                    else:
                        db.add(Setting(key=key, value=value))
                db.commit()
                flash("Settings saved successfully.")
            all_settings = db.query(Setting).order_by(Setting.key).all()
        return render_template("settings.html", settings=all_settings)

    @app.route("/settings/test-ai", methods=["POST"])
    @login_required
    def test_ai():
        from bot.ai import run_ai
        with SessionLocal() as db:
            try:
                response = run_ai(db, "This is a connection test. Please reply with only the word 'OK'.", raise_error=True)
                flash(f"AI Connection Test Successful! Response: {response}")
            except Exception as e:
                flash(f"AI Connection Test Failed: {str(e)}")
        return redirect(url_for("settings"))

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=8080)
