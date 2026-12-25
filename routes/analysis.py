from flask import Blueprint, render_template, request, session, flash, send_file, redirect
import flask
from pathlib import Path
import json
from routes.auth import login_required
from database.db import get_db
from services.data_io import (
    read_user_dataset,
    undo_working_dataset,
    working_copy_paths,
    write_working_dataset,
)
from services.data_cleaning import clean_dataframe
from services.data_profiling import profile_dataframe
from services.data_analysis import descriptive_stats, group_analysis, aggregate_dataframe, date_group_analysis, AGGREGATIONS
from services.visualization import chart_config, recommend_charts

analysis_bp = Blueprint("analysis", __name__)

def accessible_dataset(db, dataset_id):
    if session["role"] == "admin":
        return db.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    return db.execute("SELECT * FROM datasets WHERE id=? AND user_id=?",
                      (dataset_id, session["user_id"])).fetchone()

@analysis_bp.route("/analysis", methods=["GET", "POST"])
@login_required
def analysis():
    db = get_db(flask.current_app)
    if session["role"] == "admin":
        datasets = db.execute("SELECT * FROM datasets ORDER BY uploaded_at DESC").fetchall()
    else:
        datasets = db.execute("SELECT * FROM datasets WHERE user_id=? ORDER BY uploaded_at DESC",
                              (session["user_id"],)).fetchall()
    dashboards = db.execute(
        "SELECT * FROM user_dashboards WHERE user_id=? ORDER BY updated_at DESC",
        (session["user_id"],),
    ).fetchall()
    selected = request.values.get("dataset_id")
    if selected and not selected.isdigit():
        flash("Invalid dataset selection.", "error")
        return redirect(flask.url_for("analysis.analysis"))
    context = {"datasets":datasets,"selected":selected,"profile":None,"stats":None,
               "chart":None,"columns":[],"clean_preview":None,
               "dashboards":dashboards,"aggregations":AGGREGATIONS,"aggregate_result":None,
               "recommendations":[],"clean_profile":None,"working_preview":[],
               "has_working_copy":False,"undo_available":False}
    if selected:
        row = accessible_dataset(db, int(selected))
        if not row:
            flash("Dataset was not found or is not available to your account.", "error")
            return redirect(flask.url_for("analysis.analysis"))
        if row:
            df = read_user_dataset(
                row["file_path"], flask.current_app.config["EXPORT_FOLDER"],
                row["id"], session["user_id"],
            )
            context["columns"] = df.columns.tolist()
            context["profile"] = profile_dataframe(df)
            context["recommendations"] = recommend_charts(df)
            if request.method == "POST":
                action = request.form.get("action", "stats")
                log_analysis = True
                chart_df = df
                filter_column = request.form.get("filter_column", "")
                filter_value = request.form.get("filter_value", "")
                if filter_column in df.columns and filter_value:
                    chart_df = df[df[filter_column].astype(str) == filter_value]
                if action == "clean":
                    cleaned = clean_dataframe(df, request.form.getlist("operations"))
                    context["clean_preview"] = cleaned.head(20).to_dict(orient="records")
                    context["clean_profile"] = profile_dataframe(cleaned)
                    output = Path(flask.current_app.config["EXPORT_FOLDER"]) / f"cleaned_{row['id']}_{session['user_id']}.csv"
                    cleaned.to_csv(output, index=False)
                elif action == "delete_rows":
                    try:
                        selected_indices = request.form.getlist("row_indices")
                        if not selected_indices:
                            raise ValueError("Select at least one row to delete.")
                        indices = {int(value) for value in selected_indices}
                        if any(index not in df.index for index in indices):
                            raise ValueError("One or more selected rows are no longer available.")
                        if len(indices) >= len(df):
                            raise ValueError("At least one dataset row must remain.")
                        previous_df = df
                        df = df.drop(index=list(indices)).reset_index(drop=True)
                        write_working_dataset(
                            df, flask.current_app.config["EXPORT_FOLDER"],
                            row["id"], session["user_id"],
                            backup_df=previous_df,
                        )
                        flash(f"Deleted {len(indices)} row(s) from your working copy.", "success")
                    except (OSError, ValueError) as exc:
                        log_analysis = False
                        flash(str(exc), "error")
                elif action == "delete_columns":
                    try:
                        selected_columns = request.form.getlist("column_names")
                        if not selected_columns:
                            raise ValueError("Select at least one column to delete.")
                        if len(set(selected_columns)) != len(selected_columns) or any(
                            column not in df.columns for column in selected_columns
                        ):
                            raise ValueError("One or more selected columns are no longer available.")
                        if len(selected_columns) >= len(df.columns):
                            raise ValueError("At least one dataset column must remain.")
                        previous_df = df
                        df = df.drop(columns=selected_columns)
                        write_working_dataset(
                            df, flask.current_app.config["EXPORT_FOLDER"],
                            row["id"], session["user_id"],
                            backup_df=previous_df,
                        )
                        flash(f"Deleted {len(selected_columns)} column(s) from your working copy.", "success")
                    except (OSError, ValueError) as exc:
                        log_analysis = False
                        flash(str(exc), "error")
                elif action == "undo_changes":
                    try:
                        if not undo_working_dataset(
                            flask.current_app.config["EXPORT_FOLDER"],
                            row["id"], session["user_id"],
                        ):
                            raise ValueError("There are no recent row or column changes to undo.")
                        df = read_user_dataset(
                            row["file_path"], flask.current_app.config["EXPORT_FOLDER"],
                            row["id"], session["user_id"],
                        )
                        flash("The most recent row or column change was undone.", "success")
                    except (OSError, ValueError) as exc:
                        log_analysis = False
                        flash(str(exc), "error")
                elif action == "stats":
                    context["stats"] = descriptive_stats(df)
                elif action == "chart":
                    try:
                        context["chart"] = chart_config(
                            chart_df, request.form.get("chart_type","bar"),
                            request.form["x_col"], request.form.get("y_col") or None,
                            request.form.get("title","InsightIQ Chart"),
                            operation=request.form.get("aggregation","sum"),
                        )
                    except ValueError as exc:
                        flash(str(exc), "error")
                elif action == "add_to_dashboard":
                    target = db.execute(
                        "SELECT id FROM user_dashboards WHERE id=? AND user_id=?",
                        (request.form.get("dashboard_id"), session["user_id"]),
                    ).fetchone()
                    chart_type = request.form.get("chart_type", "bar")
                    x_col = request.form.get("x_col", "")
                    y_col = request.form.get("y_col", "") or None
                    operation = request.form.get("aggregation", "sum")
                    title = request.form.get("title", "").strip() or "InsightIQ Chart"
                    if not target:
                        flash("Create or select your own dashboard first.", "error")
                    else:
                        try:
                            chart_config(chart_df, chart_type, x_col, y_col, title, operation)
                            config = {"dataset_id": row["id"], "chart_type": chart_type,
                                      "x_col": x_col, "y_col": y_col, "aggregation": operation}
                            position = db.execute(
                                "SELECT COALESCE(MAX(position),-1)+1 FROM dashboard_widgets WHERE dashboard_id=?",
                                (target["id"],),
                            ).fetchone()[0]
                            db.execute(
                                "INSERT INTO dashboard_widgets(dashboard_id,widget_type,title,config,position) VALUES(?,?,?,?,?)",
                                (target["id"], "chart", title, json.dumps(config), position),
                            )
                            db.commit()
                            flash("Chart added to your dashboard.", "success")
                            context["chart"] = chart_config(chart_df, chart_type, x_col, y_col, title, operation)
                        except ValueError as exc:
                            flash(str(exc), "error")
                elif action == "aggregate":
                    try:
                        result = aggregate_dataframe(
                            df, request.form["column"], request.form["aggregation"]
                        )
                        context["aggregate_result"] = {
                            "column": request.form["column"],
                            "aggregation": AGGREGATIONS[request.form["aggregation"]],
                            "value": result,
                        }
                    except (KeyError, ValueError) as exc:
                        flash(str(exc), "error")
                elif action == "date_group":
                    try:
                        context["stats"] = date_group_analysis(
                            df, request.form["date_column"], request.form["value_column"],
                            request.form["aggregation"], request.form["frequency"],
                        )
                    except (KeyError, ValueError) as exc:
                        flash(str(exc), "error")
                elif action == "group":
                    context["stats"] = group_analysis(
                        df, request.form["group_col"], request.form["value_col"],
                        request.form.get("operation","sum"),
                    )
                if log_analysis:
                    db.execute("INSERT INTO analyses(dataset_id,user_id,analysis_type,status) VALUES(?,?,?,?)",
                               (row["id"], session["user_id"], action, "completed"))
                    db.execute("INSERT INTO activities(user_id,action,details) VALUES(?,?,?)",
                               (session["user_id"], "Performed Analysis", f"{row['name']}: {action}"))
                    db.commit()
            working_path, backup_path = working_copy_paths(
                flask.current_app.config["EXPORT_FOLDER"], row["id"], session["user_id"]
            )
            context.update(
                columns=df.columns.tolist(),
                profile=profile_dataframe(df),
                recommendations=recommend_charts(df),
                working_preview=[
                    {"index": index, "values": values}
                    for index, values in df.head(100).iterrows()
                ],
                has_working_copy=working_path.is_file(),
                undo_available=backup_path.is_file(),
            )
    return render_template("analysis.html", **context)

@analysis_bp.route("/analysis/download-clean/<int:dataset_id>")
@login_required
def download_clean(dataset_id):
    db = get_db(flask.current_app)
    dataset = accessible_dataset(db, dataset_id)
    if not dataset:
        flash("Dataset was not found or is not available to your account.", "error")
        return redirect(flask.url_for("analysis.analysis"))
    if request.args.get("kind") == "working":
        path, _ = working_copy_paths(
            flask.current_app.config["EXPORT_FOLDER"], dataset_id, session["user_id"]
        )
    else:
        path = Path(flask.current_app.config["EXPORT_FOLDER"]) / f"cleaned_{dataset_id}_{session['user_id']}.csv"
    if not path.exists():
        flash("No modified dataset is available to download yet.", "error")
        return redirect(flask.url_for("analysis.analysis", dataset_id=dataset_id))
    return send_file(path, as_attachment=True)