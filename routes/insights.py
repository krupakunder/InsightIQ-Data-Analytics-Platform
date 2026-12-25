from flask import Blueprint, render_template, request, session, redirect, url_for
import flask
from routes.auth import login_required
from database.db import get_db
from services.data_io import read_user_dataset
from services.ai_insights import generate_insights
from services.question_answering import answer_question

insights_bp = Blueprint("insights", __name__)

def owned_datasets(db):
    if session["role"] == "admin":
        return db.execute("SELECT * FROM datasets ORDER BY uploaded_at DESC").fetchall()
    return db.execute("SELECT * FROM datasets WHERE user_id=? ORDER BY uploaded_at DESC",
                      (session["user_id"],)).fetchall()

def get_dataset(db, dataset_id):
    if session["role"] == "admin":
        return db.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    return db.execute("SELECT * FROM datasets WHERE id=? AND user_id=?",
                      (dataset_id, session["user_id"])).fetchone()

@insights_bp.route("/insights", methods=["GET", "POST"])
@login_required
def insights():
    db = get_db(flask.current_app)
    datasets = owned_datasets(db)
    dataset_id = request.values.get("dataset_id")
    findings = []
    if dataset_id:
        selected = get_dataset(db, int(dataset_id))
        if selected:
            findings = generate_insights(read_user_dataset(
                selected["file_path"], flask.current_app.config["EXPORT_FOLDER"],
                selected["id"], session["user_id"],
            ))
            db.execute("INSERT INTO analyses(dataset_id,user_id,analysis_type,status) VALUES(?,?,?,?)",
                       (selected["id"], session["user_id"], "insights", "completed"))
            db.commit()
    return render_template("insights.html", datasets=datasets, findings=findings, selected=dataset_id)

@insights_bp.route("/ask", methods=["GET", "POST"])
@login_required
def ask():
    return redirect(url_for("builder.builder"))