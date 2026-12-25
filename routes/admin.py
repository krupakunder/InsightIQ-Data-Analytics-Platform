import sqlite3
from flask import Blueprint, render_template, request, flash, session
import flask
from routes.auth import roles_required
from database.db import get_db
from werkzeug.security import generate_password_hash

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/admin/users", methods=["GET", "POST"])
@roles_required("admin")
def users():
    db = get_db(flask.current_app)
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            try:
                role = request.form["role"]
                password = request.form["password"]
                if role not in {"admin", "hr", "student"}:
                    raise ValueError("Choose a valid user role.")
                if len(password) < 8:
                    raise ValueError("Password must contain at least 8 characters.")
                db.execute(
                    "INSERT INTO users(username,password_hash,full_name,email,role) VALUES(?,?,?,?,?)",
                    (
                        request.form["username"].strip(),
                        generate_password_hash(password),
                        request.form["full_name"].strip(),
                        request.form["email"].strip() or None,
                        role,
                    ),
                )
                db.commit()
                flash("User created successfully.", "success")
            except sqlite3.IntegrityError:
                db.rollback()
                flash("Username or email is already in use.", "error")
            except (KeyError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "update":
            try:
                user_id = int(request.form["user_id"])
                role = request.form["role"]
                if role not in {"admin", "hr", "student"}:
                    raise ValueError("Choose a valid user role.")
                if user_id == session["user_id"] and role != "admin":
                    raise ValueError("You cannot remove your own administrator role.")
                name = request.form["full_name"].strip()
                username = request.form["username"].strip()
                email = request.form.get("email", "").strip() or None
                password = request.form.get("password", "")
                if not name or not username:
                    raise ValueError("Name and username are required.")
                if password and len(password) < 8:
                    raise ValueError("Password must contain at least 8 characters.")
                if password:
                    db.execute(
                        "UPDATE users SET full_name=?,username=?,email=?,role=?,password_hash=? WHERE id=?",
                        (name, username, email, role, generate_password_hash(password), user_id),
                    )
                else:
                    db.execute(
                        "UPDATE users SET full_name=?,username=?,email=?,role=? WHERE id=?",
                        (name, username, email, role, user_id),
                    )
                db.commit()
                flash("User account updated.", "success")
            except sqlite3.IntegrityError:
                db.rollback()
                flash("Username or email is already in use.", "error")
            except (KeyError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "toggle":
            db.execute(
                "UPDATE users SET is_active=CASE is_active WHEN 1 THEN 0 ELSE 1 END WHERE id=? AND id<>?",
                (int(request.form["user_id"]), session["user_id"]),
            )
            if db.execute("SELECT changes()").fetchone()[0]:
                db.commit()
                flash("Account status updated.", "success")
            else:
                db.rollback()
                flash("You cannot deactivate your own administrator account.", "error")
    users = db.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
    return render_template("settings.html", user=None, users=users, message=None)


@admin_bp.route("/admin/settings", methods=["GET", "POST"])
@roles_required("admin")
def application_settings():
    db = get_db(flask.current_app)
    if request.method == "POST":
        try:
            max_upload_mb = int(request.form.get("max_upload_mb", ""))
            if not 5 <= max_upload_mb <= 100:
                raise ValueError("Upload size must be between 5 and 100 MB.")
            db.execute(
                "UPDATE app_settings SET setting_value=?,updated_at=CURRENT_TIMESTAMP WHERE setting_key='max_upload_mb'",
                (str(max_upload_mb),),
            )
            db.commit()
            flask.current_app.config["MAX_CONTENT_LENGTH"] = max_upload_mb * 1024 * 1024
            flash("Application settings saved.", "success")
        except ValueError as exc:
            flash(str(exc), "error")
    setting = db.execute(
        "SELECT setting_value FROM app_settings WHERE setting_key='max_upload_mb'"
    ).fetchone()
    return render_template(
        "settings.html", user=None, users=None, message=None,
        max_upload_mb=int(setting["setting_value"]),
    )