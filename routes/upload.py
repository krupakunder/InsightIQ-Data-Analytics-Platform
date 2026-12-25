import time
from pathlib import Path
from flask import Blueprint, render_template, request, flash, session, send_file, redirect, url_for
import flask
from routes.auth import login_required
from database.db import get_db
from services.data_io import read_dataset, secure_name
from services.data_profiling import profile_dataframe

upload_bp = Blueprint("upload", __name__)

@upload_bp.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    db = get_db(flask.current_app)
    preview = profile = None
    if request.method == "POST":
        file = request.files.get("dataset")
        if not file or not file.filename:
            flash("Please select a CSV or Excel file.", "error")
        else:
            ext = file.filename.rsplit(".", 1)[-1].lower()
            if ext not in flask.current_app.config["ALLOWED_EXTENSIONS"]:
                flash("Only CSV, XLS and XLSX files are supported.", "error")
            else:
                filename = secure_name(file.filename)
                destination = Path(flask.current_app.config["UPLOAD_FOLDER"]) / (
                    f"{session['user_id']}_{int(time.time())}_{filename}"
                )
                file.save(destination)
                try:
                    df = read_dataset(destination)
                    if df.empty:
                        destination.unlink(missing_ok=True)
                        raise ValueError("The dataset is empty.")
                    name = request.form.get("dataset_name", "").strip() or Path(filename).stem
                    cursor = db.execute(
                        """
                        INSERT INTO datasets(user_id,name,original_filename,file_path,file_type,file_size,total_rows,total_columns)
                        VALUES(?,?,?,?,?,?,?,?)
                        """,
                        (session["user_id"], name, filename, str(destination), ext,
                         destination.stat().st_size, len(df), len(df.columns)),
                    )
                    db.commit()
                    dataset_id = cursor.lastrowid
                    db.execute(
                        "INSERT INTO activities(user_id,action,details) VALUES(?,?,?)",
                        (session["user_id"], "Uploaded Dataset", f"{name} ({len(df)} rows)"),
                    )
                    db.commit()
                    flash("Dataset uploaded and profiled successfully.", "success")
                    preview = df.head(20).to_dict(orient="records")
                    profile = profile_dataframe(df)
                    return render_template("upload.html", preview=preview, profile=profile,
                                           columns=df.columns.tolist(), dataset_id=dataset_id)
                except Exception as exc:
                    if destination.exists():
                        destination.unlink(missing_ok=True)
                    flash(f"Could not process dataset: {exc}", "error")
    recent = db.execute(
        "SELECT * FROM datasets WHERE user_id=? ORDER BY uploaded_at DESC LIMIT 10",
        (session["user_id"],),
    ).fetchall()
    samples = [
        {"name":"IBM HR Attrition","filename":"ibm_hr_attrition.csv"},
        {"name":"SuperStore Sales","filename":"superstore_sales.csv"},
        {"name":"Amazon Laptop Sales","filename":"amazon_laptop_sales.csv"},
    ]
    return render_template("upload.html", preview=preview, profile=profile,
                           recent=recent, samples=samples)

@upload_bp.route("/sample/<filename>")
@login_required
def download_sample(filename):
    allowed = {"ibm_hr_attrition.csv","superstore_sales.csv","amazon_laptop_sales.csv"}
    if filename not in allowed:
        return "Not found", 404
    path = Path(flask.current_app.config["SAMPLE_FOLDER"]) / filename
    if not path.exists():
        return "Sample dataset is not available.", 404
    return send_file(path, as_attachment=True)


@upload_bp.route("/datasets/<int:dataset_id>/delete", methods=["POST"])
@login_required
def delete_dataset(dataset_id):
    db = get_db(flask.current_app)
    if session["role"] == "admin":
        dataset = db.execute(
            "SELECT * FROM datasets WHERE id=?", (dataset_id,)
        ).fetchone()
    else:
        dataset = db.execute(
            "SELECT * FROM datasets WHERE id=? AND user_id=?",
            (dataset_id, session["user_id"]),
        ).fetchone()

    if dataset is None:
        flash("Dataset was not found or you do not have permission to delete it.", "error")
        return redirect(url_for("upload.upload"))

    report_paths = db.execute(
        "SELECT file_path FROM reports WHERE dataset_id=?", (dataset_id,)
    ).fetchall()
    candidate_paths = [dataset["file_path"]]
    candidate_paths.extend(report["file_path"] for report in report_paths)
    export_dir = Path(flask.current_app.config["EXPORT_FOLDER"])
    candidate_paths.extend(
        str(path) for path in export_dir.glob(f"cleaned_{dataset_id}_*.csv")
    )
    candidate_paths.extend(
        str(path) for path in export_dir.glob(f"working_{dataset_id}_*.csv*")
    )

    safe_paths = []
    safe_roots = (
        Path(flask.current_app.config["UPLOAD_FOLDER"]).resolve(),
        export_dir.resolve(),
    )
    for candidate in candidate_paths:
        path = Path(candidate).resolve()
        if any(path != root and root in path.parents for root in safe_roots):
            safe_paths.append(path)

    db.execute("DELETE FROM datasets WHERE id=?", (dataset_id,))
    db.commit()

    cleanup_failed = False
    for path in safe_paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            cleanup_failed = True

    if cleanup_failed:
        flash("Dataset deleted, but one or more stored files could not be removed.", "error")
    else:
        flash("Dataset and its associated reports were deleted.", "success")
    return redirect(url_for("upload.upload"))