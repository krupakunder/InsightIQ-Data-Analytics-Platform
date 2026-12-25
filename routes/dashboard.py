from flask import Blueprint, render_template, session, redirect, url_for
import flask
from routes.auth import login_required, roles_required
from database.db import get_db

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
@dashboard_bp.route("/dashboard")
@login_required
def dashboard():
    endpoint = {
        "admin": "dashboard.admin_dashboard",
        "hr": "dashboard.hr_dashboard",
        "student": "dashboard.student_dashboard",
    }.get(session.get("role"))
    if endpoint is None:
        return redirect(url_for("auth.logout"))
    return redirect(url_for(endpoint))


@dashboard_bp.route("/admin/dashboard")
@roles_required("admin")
def admin_dashboard():
    return render_role_dashboard("admin")


@dashboard_bp.route("/hr/dashboard")
@roles_required("hr")
def hr_dashboard():
    return render_role_dashboard("hr")


@dashboard_bp.route("/student/dashboard")
@roles_required("student")
def student_dashboard():
    return render_role_dashboard("student")


def render_role_dashboard(role):
    db = get_db(flask.current_app)
    uid = session["user_id"]

    if role == "admin":
        datasets = db.execute("SELECT COUNT(*) FROM datasets").fetchone()[0]
        records = db.execute(
            "SELECT COALESCE(SUM(total_rows),0) FROM datasets"
        ).fetchone()[0]
        analyses = db.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        recent = db.execute(
            """
            SELECT a.action, a.details, a.created_at, u.full_name
            FROM activities a
            JOIN users u ON u.id = a.user_id
            ORDER BY a.created_at DESC LIMIT 8
            """
        ).fetchall()
        uploaded = db.execute(
            """
            SELECT d.*, u.full_name
            FROM datasets d
            JOIN users u ON u.id = d.user_id
            ORDER BY d.uploaded_at DESC LIMIT 6
            """
        ).fetchall()
        chart_datasets = db.execute(
            "SELECT name, total_rows FROM datasets ORDER BY uploaded_at DESC LIMIT 10"
        ).fetchall()
        analysis_types = db.execute(
            "SELECT analysis_type, COUNT(*) AS total FROM analyses GROUP BY analysis_type"
        ).fetchall()
    else:
        datasets = db.execute(
            "SELECT COUNT(*) FROM datasets WHERE user_id=?", (uid,)
        ).fetchone()[0]
        records = db.execute(
            "SELECT COALESCE(SUM(total_rows),0) FROM datasets WHERE user_id=?", (uid,)
        ).fetchone()[0]
        analyses = db.execute(
            "SELECT COUNT(*) FROM analyses WHERE user_id=?", (uid,)
        ).fetchone()[0]
        recent = db.execute(
            """
            SELECT action, details, created_at, '' AS full_name
            FROM activities
            WHERE user_id=?
            ORDER BY created_at DESC LIMIT 8
            """,
            (uid,),
        ).fetchall()
        uploaded = db.execute(
            """
            SELECT * FROM datasets
            WHERE user_id=?
            ORDER BY uploaded_at DESC LIMIT 6
            """,
            (uid,),
        ).fetchall()
        chart_datasets = db.execute(
            "SELECT name, total_rows FROM datasets WHERE user_id=? ORDER BY uploaded_at DESC LIMIT 10",
            (uid,),
        ).fetchall()
        analysis_types = db.execute(
            "SELECT analysis_type, COUNT(*) AS total FROM analyses WHERE user_id=? GROUP BY analysis_type",
            (uid,),
        ).fetchall()

    if role == "admin":
        user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        insights = db.execute(
            "SELECT COUNT(*) FROM analyses WHERE analysis_type='insights'"
        ).fetchone()[0]
        file_types = db.execute(
            "SELECT file_type,COUNT(*) AS total FROM datasets GROUP BY file_type"
        ).fetchall()
    else:
        user_count = None
        insights = db.execute(
            "SELECT COUNT(*) FROM analyses WHERE analysis_type='insights' AND user_id=?",
            (uid,),
        ).fetchone()[0]
        file_types = db.execute(
            "SELECT file_type,COUNT(*) AS total FROM datasets WHERE user_id=? GROUP BY file_type",
            (uid,),
        ).fetchall()
    if role == "admin":
        recent_analyses = db.execute(
            """
            SELECT a.analysis_type,a.created_at,d.name AS dataset_name,u.username
            FROM analyses a JOIN datasets d ON d.id=a.dataset_id
            JOIN users u ON u.id=a.user_id
            ORDER BY a.created_at DESC LIMIT 5
            """
        ).fetchall()
    else:
        recent_analyses = db.execute(
            """
            SELECT a.analysis_type, a.created_at, d.name AS dataset_name,u.username
            FROM analyses a JOIN datasets d ON d.id=a.dataset_id
            JOIN users u ON u.id=a.user_id
            WHERE a.user_id=? ORDER BY a.created_at DESC LIMIT 5
            """,
            (uid,),
        ).fetchall()
    return render_template(
        "dashboard.html",
        stats={
            "datasets": datasets,
            "records": records,
            "analyses": analyses,
            "insights": insights,
        },
        recent=recent,
        uploaded=uploaded,
        chart_datasets=chart_datasets,
        analysis_types=analysis_types,
        user_count=user_count,
        recent_analyses=recent_analyses,
        file_types=file_types,
    )