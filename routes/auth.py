from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import check_password_hash, generate_password_hash
from database.db import get_db
import flask

auth_bp = Blueprint("auth", __name__)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("auth.login"))
        user = get_db(flask.current_app).execute(
            "SELECT username,full_name,role FROM users WHERE id=? AND is_active=1",
            (session["user_id"],),
        ).fetchone()
        if not user:
            session.clear()
            flash("Your account is inactive. Contact an administrator.", "error")
            return redirect(url_for("auth.login"))
        session.update(username=user["username"], full_name=user["full_name"], role=user["role"])
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("auth.login"))
            user = get_db(flask.current_app).execute(
                "SELECT username,full_name,role FROM users WHERE id=? AND is_active=1",
                (session["user_id"],),
            ).fetchone()
            if not user:
                session.clear()
                flash("Your account is inactive. Contact an administrator.", "error")
                return redirect(url_for("auth.login"))
            session.update(
                username=user["username"], full_name=user["full_name"], role=user["role"]
            )
            if user["role"] not in roles:
                flash("You do not have permission to access this page.", "error")
                return redirect(url_for({
                    "admin": "dashboard.admin_dashboard",
                    "hr": "dashboard.hr_dashboard",
                    "student": "dashboard.student_dashboard",
                }[user["role"]]))
            return view(*args, **kwargs)
        return wrapped
    return decorator


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for({
            "admin": "dashboard.admin_dashboard",
            "hr": "dashboard.hr_dashboard",
            "student": "dashboard.student_dashboard",
        }[session["role"]]))
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        db = get_db(flask.current_app)
        user = db.execute(
            "SELECT * FROM users WHERE username=? AND is_active=1", (username,)
        ).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session.update(
                user_id=user["id"],
                username=user["username"],
                role=user["role"],
                full_name=user["full_name"],
            )
            db.execute(
                "INSERT INTO activities(user_id,action,details) VALUES(?,?,?)",
                (user["id"], "Login", "User signed in"),
            )
            db.commit()
            return redirect(url_for({
                "admin": "dashboard.admin_dashboard",
                "hr": "dashboard.hr_dashboard",
                "student": "dashboard.student_dashboard",
            }[user["role"]]))
        error = "Invalid username or password."
    return render_template("login.html", error=error)


@auth_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@auth_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    db = get_db(flask.current_app)
    message = None
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        if full_name:
            db.execute(
                "UPDATE users SET full_name=?, email=? WHERE id=?",
                (full_name, email or None, session["user_id"]),
            )
            session["full_name"] = full_name
        if password:
            if len(password) < 8:
                message = ("error", "Password must contain at least 8 characters.")
            else:
                db.execute(
                    "UPDATE users SET password_hash=? WHERE id=?",
                    (generate_password_hash(password), session["user_id"]),
                )
                message = ("success", "Profile and password updated.")
        db.commit()
        if not message:
            message = ("success", "Profile updated.")
    user = db.execute(
        "SELECT * FROM users WHERE id=?", (session["user_id"],)
    ).fetchone()
    return render_template("settings.html", user=user, message=message)