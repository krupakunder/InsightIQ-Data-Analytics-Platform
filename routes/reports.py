from flask import Blueprint, render_template, request, session, send_file, flash, redirect, url_for
import flask
import sqlite3
from pathlib import Path
from routes.auth import login_required, roles_required
from database.db import get_db
from services.data_io import read_user_dataset
from services.report_generator import generate_report

reports_bp = Blueprint("reports", __name__)

def can_access(db, dataset_id):
    if session["role"] == "admin":
        return db.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    return db.execute("SELECT * FROM datasets WHERE id=? AND user_id=?",
                      (dataset_id, session["user_id"])).fetchone()

@reports_bp.route("/reports", methods=["GET","POST"])
@login_required
def reports():
    db = get_db(flask.current_app)
    if session["role"] == "admin":
        datasets = db.execute("SELECT * FROM datasets ORDER BY uploaded_at DESC").fetchall()
        reports_rows = db.execute("""
            SELECT r.*,d.name,u.full_name FROM reports r
            JOIN datasets d ON d.id=r.dataset_id JOIN users u ON u.id=r.user_id
            ORDER BY r.created_at DESC
        """).fetchall()
    else:
        datasets = db.execute("SELECT * FROM datasets WHERE user_id=? ORDER BY uploaded_at DESC",
                              (session["user_id"],)).fetchall()
        reports_rows = db.execute("""
            SELECT r.*,d.name,'' AS full_name FROM reports r
            JOIN datasets d ON d.id=r.dataset_id WHERE r.user_id=?
            ORDER BY r.created_at DESC
        """,(session["user_id"],)).fetchall()
    generated = None
    if request.method == "POST":
        dataset_id = int(request.form["dataset_id"])
        row = can_access(db, dataset_id)
        if row:
            output = Path(flask.current_app.config["EXPORT_FOLDER"]) / f"InsightIQ_{dataset_id}_{session['user_id']}.pdf"
            df = read_user_dataset(
                row["file_path"], flask.current_app.config["EXPORT_FOLDER"],
                row["id"], session["user_id"],
            )
            generate_report(df, row["name"], output)
            db.execute("INSERT INTO reports(dataset_id,user_id,title,file_path) VALUES(?,?,?,?)",
                       (dataset_id, session["user_id"], f"InsightIQ - {row['name']}", str(output)))
            db.execute("INSERT INTO activities(user_id,action,details) VALUES(?,?,?)",
                       (session["user_id"], "Generated Report", row["name"]))
            db.commit()
            generated = str(output)
        else:
            flash("Dataset is not accessible.", "error")
    return render_template("reports.html", datasets=datasets, reports=reports_rows, generated=generated)

@reports_bp.route("/reports/<int:report_id>/download")
@login_required
def download_report(report_id):
    db = get_db(flask.current_app)
    if session["role"] == "admin":
        row = db.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    else:
        row = db.execute("SELECT * FROM reports WHERE id=? AND user_id=?",
                         (report_id, session["user_id"])).fetchone()
    if not row or not Path(row["file_path"]).exists():
        flash("Report could not be found.", "error")
        return render_template("reports.html", datasets=[], reports=[], generated=None)
    return send_file(row["file_path"], as_attachment=True)

@reports_bp.route("/history")
@login_required
def history():
    db = get_db(flask.current_app)
    query = request.args.get("q", "").strip()
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()
    where = []
    params = []
    if session["role"] != "admin":
        where.append("a.user_id=?")
        params.append(session["user_id"])
    if query:
        where.append("(u.username LIKE ? OR d.name LIKE ? OR a.analysis_type LIKE ?)")
        params.extend([f"%{query}%"] * 3)
    if start_date:
        where.append("date(a.created_at) >= date(?)")
        params.append(start_date)
    if end_date:
        where.append("date(a.created_at) <= date(?)")
        params.append(end_date)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    rows = db.execute(f"""
        SELECT a.id AS analysis_id,u.username,d.name,a.analysis_type,a.status,a.created_at,
               d.total_rows,d.id AS dataset_id
        FROM analyses a
        JOIN datasets d ON d.id=a.dataset_id
        JOIN users u ON u.id=a.user_id
        {clause}
        ORDER BY a.created_at DESC
    """, params).fetchall()
    return render_template("reports.html", datasets=[], reports=[], history=rows,
                           generated=None, query=query, start_date=start_date, end_date=end_date)


@reports_bp.route("/admin/history/<int:analysis_id>/delete", methods=["POST"])
@roles_required("admin")
def delete_history_record(analysis_id):
    db = get_db(flask.current_app)
    cursor = db.execute("DELETE FROM analyses WHERE id=?", (analysis_id,))
    db.commit()
    if cursor.rowcount:
        flash("Analysis history record deleted. The dataset was not affected.", "success")
    else:
        flash("Analysis history record was not found.", "error")
    return redirect(url_for(
        "reports.history",
        q=request.form.get("q", ""),
        start_date=request.form.get("start_date", ""),
        end_date=request.form.get("end_date", ""),
    ))


@reports_bp.route("/admin/history/clear", methods=["POST"])
@roles_required("admin")
def clear_history():
    db = get_db(flask.current_app)
    try:
        db.execute("DELETE FROM analyses")
        db.commit()
        flash("All analysis history was cleared. Uploaded datasets and saved dashboards were preserved.", "success")
    except sqlite3.Error:
        db.rollback()
        flask.current_app.logger.exception("Could not clear analysis history")
        flash("Could not clear analysis history. No datasets or dashboards were changed.", "error")
    return redirect(url_for(
        "reports.history",
        q=request.form.get("q", ""),
        start_date=request.form.get("start_date", ""),
        end_date=request.form.get("end_date", ""),
    ))