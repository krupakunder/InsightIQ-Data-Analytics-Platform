import json
import math
import re
import uuid
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from flask import Blueprint, flash, jsonify, redirect, render_template, request, send_file, session, url_for
import flask
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Image as ReportImage
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
import plotly.io as plotly_io

from database.db import get_db
from routes.auth import login_required
from services.data_analysis import AGGREGATIONS, aggregate_dataframe
from services.data_io import read_user_dataset
from services.data_profiling import profile_dataframe
from services.question_answering import answer_question
from services.visualization import chart_config

builder_bp = Blueprint("builder", __name__)
CHART_TYPES = {"bar", "line", "pie", "scatter", "histogram", "heatmap", "box", "area"}
FONT_FAMILIES = {"Arial", "Georgia", "Segoe UI", "Tahoma", "Trebuchet MS", "Verdana"}
DEFAULT_DESIGN = {
    "font_family": "Segoe UI",
    "font_size": 14,
    "font_color": "#263254",
    "bold": False,
    "italic": False,
    "alignment": "left",
    "chart_title_color": "#263254",
    "chart_text_color": "#263254",
    "chart_background_color": "#ffffff",
}


def _read_user_dataset(dataset):
    return read_user_dataset(
        dataset["file_path"], flask.current_app.config["EXPORT_FOLDER"],
        dataset["id"], session["user_id"],
    )


def _dashboard_slicers(dashboard):
    return json.loads(dashboard["filters"] or "[]")


def _dashboard_design(dashboard):
    saved = json.loads(dashboard["format_config"] or "{}")
    design = DEFAULT_DESIGN.copy()
    if saved.get("font_family") in FONT_FAMILIES:
        design["font_family"] = saved["font_family"]
    for key in ("font_color", "chart_title_color", "chart_text_color", "chart_background_color"):
        value = saved.get(key)
        if isinstance(value, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            design[key] = value
    if saved.get("alignment") in {"left", "center", "right"}:
        design["alignment"] = saved["alignment"]
    if isinstance(saved.get("font_size"), int) and 12 <= saved["font_size"] <= 24:
        design["font_size"] = saved["font_size"]
    for key in ("bold", "italic"):
        if isinstance(saved.get(key), bool):
            design[key] = saved[key]
    return design


def _slicer_kind(df, column):
    detected_type = profile_dataframe(df[column].to_frame())["detected_types"][column]
    if detected_type == "DateTime":
        return "date"
    if pd.api.types.is_numeric_dtype(df[column]):
        return "numeric"
    return "categorical"


def _slicer_views(db, slicers, parameters):
    views = []
    state = {}
    for slicer in slicers:
        dataset = _dataset(db, int(slicer["dataset_id"]))
        view = {
            **slicer,
            "dataset_name": dataset["name"] if dataset else "Unavailable dataset",
            "options": [],
            "column_options": [],
            "minimum": None,
            "maximum": None,
            "start": "",
            "end": "",
            "selected": [],
            "error": None,
        }
        if not dataset:
            view["error"] = "The source dataset is no longer available."
            views.append(view)
            continue
        df = _read_user_dataset(dataset)
        view["column_options"] = df.columns.tolist()
        column = slicer["column"]
        if column not in df.columns:
            view["error"] = f"Column '{column}' is no longer available."
            views.append(view)
            continue
        kind = _slicer_kind(df, column)
        view["kind"] = kind
        series = df[column]
        if kind == "categorical":
            view["options"] = series.dropna().astype(str).unique().tolist()
            selected = parameters.getlist(f"slicer_{slicer['id']}_value")
            if slicer.get("selection", "multiple") == "single" and len(selected) > 1:
                raise ValueError(f"Choose one value for slicer '{slicer['title']}'.")
            if any(value not in view["options"] for value in selected):
                raise ValueError(f"A selected value is not valid for slicer '{slicer['title']}'.")
            view["selected"] = selected
            if selected:
                state[slicer["id"]] = {"values": selected}
        elif kind == "numeric":
            numbers = pd.to_numeric(series, errors="coerce").dropna()
            if numbers.empty:
                view["error"] = f"Column '{column}' has no numeric values."
                views.append(view)
                continue
            view["minimum"] = float(numbers.min())
            view["maximum"] = float(numbers.max())
            low_key = f"slicer_{slicer['id']}_min"
            high_key = f"slicer_{slicer['id']}_max"
            low_text = parameters.get(low_key)
            high_text = parameters.get(high_key)
            low = view["minimum"] if low_text in (None, "") else float(low_text)
            high = view["maximum"] if high_text in (None, "") else float(high_text)
            if not math.isfinite(low) or not math.isfinite(high) or low > high:
                raise ValueError(f"Enter a valid numeric range for slicer '{slicer['title']}'.")
            view["selected"] = [low, high]
            state[slicer["id"]] = {"min": low, "max": high}
        else:
            dates = pd.to_datetime(series, errors="coerce")
            start = parameters.get(f"slicer_{slicer['id']}_start", "")
            end = parameters.get(f"slicer_{slicer['id']}_end", "")
            try:
                if start:
                    pd.Timestamp(start)
                if end:
                    pd.Timestamp(end)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Enter valid dates for slicer '{slicer['title']}'.") from exc
            if start and end and pd.Timestamp(start) > pd.Timestamp(end):
                raise ValueError(f"The start date must not be after the end date for '{slicer['title']}'.")
            view["start"] = start
            view["end"] = end
            if start or end:
                state[slicer["id"]] = {"start": start, "end": end}
            valid_dates = dates.dropna()
            view["minimum"] = valid_dates.min().strftime("%Y-%m-%d") if not valid_dates.empty else ""
            view["maximum"] = valid_dates.max().strftime("%Y-%m-%d") if not valid_dates.empty else ""
        views.append(view)
    return views, state


def _apply_dashboard_filters(df, dataset_id, slicer_views, filter_state):
    result = df
    for slicer in slicer_views:
        if slicer.get("error") or int(slicer["dataset_id"]) != int(dataset_id):
            continue
        selected = filter_state.get(slicer["id"])
        if not selected:
            continue
        column = slicer["column"]
        if slicer["kind"] == "categorical":
            result = result[result[column].astype(str).isin(selected["values"])]
        elif slicer["kind"] == "numeric":
            numbers = pd.to_numeric(result[column], errors="coerce")
            result = result[numbers.between(selected["min"], selected["max"])]
        else:
            dates = pd.to_datetime(result[column], errors="coerce")
            mask = dates.notna()
            if selected.get("start"):
                mask &= dates >= pd.Timestamp(selected["start"])
            if selected.get("end"):
                mask &= dates < pd.Timestamp(selected["end"]) + pd.Timedelta(days=1)
            result = result[mask]
    return result


def _filtered_dashboard_df(dataset, slicer_views, filter_state, legacy_filter=None):
    df = _read_user_dataset(dataset)
    if legacy_filter and int(dataset["id"]) == int(legacy_filter[0]):
        _, column, value = legacy_filter
        if column in df.columns and value:
            df = df[df[column].astype(str) == value]
    return _apply_dashboard_filters(df, dataset["id"], slicer_views, filter_state)


def _parse_design(form):
    design = {
        "font_family": form.get("font_family", ""),
        "font_color": form.get("font_color", ""),
        "font_size": int(form.get("font_size", "")),
        "bold": form.get("bold") == "on",
        "italic": form.get("italic") == "on",
        "alignment": form.get("alignment", ""),
        "chart_title_color": form.get("chart_title_color", ""),
        "chart_text_color": form.get("chart_text_color", ""),
        "chart_background_color": form.get("chart_background_color", ""),
    }
    if design["font_family"] not in FONT_FAMILIES:
        raise ValueError("Choose a supported font family.")
    if not 12 <= design["font_size"] <= 24:
        raise ValueError("Font size must be between 12 and 24 px.")
    if design["alignment"] not in {"left", "center", "right"}:
        raise ValueError("Choose a supported text alignment.")
    for key in ("font_color", "chart_title_color", "chart_text_color", "chart_background_color"):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", design[key]):
            raise ValueError("Choose a valid six-digit hex colour.")
    return design


def _dashboard(db, dashboard_id):
    return db.execute(
        "SELECT * FROM user_dashboards WHERE id=? AND user_id=?",
        (dashboard_id, session["user_id"]),
    ).fetchone()


def _dataset(db, dataset_id):
    if session.get("role") == "admin":
        return db.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    return db.execute(
        "SELECT * FROM datasets WHERE id=? AND user_id=?",
        (dataset_id, session["user_id"]),
    ).fetchone()


def _add_widget(db, dashboard_id, kind, title, config):
    config.setdefault("width", 1)
    config.setdefault("height", 320)
    position = db.execute(
        "SELECT COALESCE(MAX(position),-1)+1 FROM dashboard_widgets WHERE dashboard_id=?",
        (dashboard_id,),
    ).fetchone()[0]
    db.execute(
        "INSERT INTO dashboard_widgets(dashboard_id,widget_type,title,config,position) VALUES(?,?,?,?,?)",
        (dashboard_id, kind, title, json.dumps(config), position),
    )
    db.execute(
        "UPDATE user_dashboards SET updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (dashboard_id,),
    )


@builder_bp.route("/dashboard-builder", defaults={"dashboard_id": None}, methods=["GET", "POST"])
@builder_bp.route("/dashboard-builder/<int:dashboard_id>", methods=["GET", "POST"])
@login_required
def builder(dashboard_id):
    db = get_db(flask.current_app)
    if session["role"] == "admin":
        datasets = db.execute(
            "SELECT * FROM datasets ORDER BY uploaded_at DESC"
        ).fetchall()
    else:
        datasets = db.execute(
            "SELECT * FROM datasets WHERE user_id=? ORDER BY uploaded_at DESC",
            (session["user_id"],),
        ).fetchall()
    dashboards = db.execute(
        "SELECT * FROM user_dashboards WHERE user_id=? ORDER BY updated_at DESC",
        (session["user_id"],),
    ).fetchall()

    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "create":
            title = request.form.get("title", "").strip()
            if not title:
                flash("Enter a dashboard title.", "error")
                return redirect(url_for("builder.builder"))
            cursor = db.execute(
                "INSERT INTO user_dashboards(user_id,title,description) VALUES(?,?,?)",
                (session["user_id"], title, request.form.get("description", "").strip()),
            )
            db.commit()
            return redirect(url_for("builder.builder", dashboard_id=cursor.lastrowid))

        selected = _dashboard(db, dashboard_id) if dashboard_id else None
        if not selected:
            flash("Select a dashboard that belongs to your account.", "error")
            return redirect(url_for("builder.builder"))
        slicers = _dashboard_slicers(selected)

        if action == "update":
            title = request.form.get("title", "").strip()
            if not title:
                flash("Dashboard title cannot be empty.", "error")
            else:
                db.execute(
                    "UPDATE user_dashboards SET title=?,description=?,is_shared=0,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (title, request.form.get("description", "").strip(), dashboard_id),
                )
                db.commit()
                flash("Dashboard saved privately.", "success")
        elif action in {"save_design", "reset_design"}:
            try:
                design = DEFAULT_DESIGN.copy() if action == "reset_design" else _parse_design(request.form)
                db.execute(
                    "UPDATE user_dashboards SET format_config=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (json.dumps(design), dashboard_id),
                )
                db.commit()
                flash(
                    "Dashboard design reset to defaults." if action == "reset_design"
                    else "Dashboard design saved.",
                    "success",
                )
            except (KeyError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "add_slicer":
            try:
                dataset = _dataset(db, int(request.form["dataset_id"]))
                if not dataset:
                    raise ValueError("Choose one of your available datasets.")
                df = _read_user_dataset(dataset)
                column = request.form.get("column", "")
                if column not in df.columns:
                    raise ValueError("Choose a column in the selected dataset.")
                selection = request.form.get("selection", "multiple")
                if selection not in {"single", "multiple"}:
                    raise ValueError("Choose a valid slicer selection mode.")
                slicers.append({
                    "id": uuid.uuid4().hex[:12],
                    "dataset_id": dataset["id"],
                    "column": column,
                    "title": request.form.get("title", "").strip() or column,
                    "kind": _slicer_kind(df, column),
                    "selection": selection,
                })
                db.execute(
                    "UPDATE user_dashboards SET filters=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (json.dumps(slicers), dashboard_id),
                )
                db.commit()
                flash("Dashboard slicer added.", "success")
            except (KeyError, TypeError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "update_slicer":
            try:
                slicer = next(item for item in slicers if item["id"] == request.form["slicer_id"])
                dataset = _dataset(db, int(request.form["dataset_id"]))
                if not dataset:
                    raise ValueError("Choose one of your available datasets.")
                df = _read_user_dataset(dataset)
                column = request.form.get("column", "")
                selection = request.form.get("selection", "multiple")
                if column not in df.columns:
                    raise ValueError("Choose a column in the selected dataset.")
                if selection not in {"single", "multiple"}:
                    raise ValueError("Choose a valid slicer selection mode.")
                slicer.update({
                    "dataset_id": dataset["id"],
                    "column": column,
                    "title": request.form.get("title", "").strip() or column,
                    "kind": _slicer_kind(df, column),
                    "selection": selection,
                })
                db.execute(
                    "UPDATE user_dashboards SET filters=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (json.dumps(slicers), dashboard_id),
                )
                db.commit()
                flash("Dashboard slicer updated.", "success")
            except (KeyError, StopIteration, TypeError, ValueError) as exc:
                flash(str(exc) or "Dashboard slicer was not found.", "error")
        elif action in {"remove_slicer", "move_slicer"}:
            slicer_id = request.form.get("slicer_id", "")
            index = next((i for i, item in enumerate(slicers) if item["id"] == slicer_id), None)
            if index is None:
                flash("Dashboard slicer was not found.", "error")
            elif action == "remove_slicer":
                slicers.pop(index)
                db.execute(
                    "UPDATE user_dashboards SET filters=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (json.dumps(slicers), dashboard_id),
                )
                db.commit()
                flash("Dashboard slicer removed.", "success")
            else:
                direction = -1 if request.form.get("direction") == "up" else 1
                destination = index + direction
                if 0 <= destination < len(slicers):
                    slicers[index], slicers[destination] = slicers[destination], slicers[index]
                    db.execute(
                        "UPDATE user_dashboards SET filters=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (json.dumps(slicers), dashboard_id),
                    )
                    db.commit()
        elif action in {"add_chart", "add_kpi", "save_chart"}:
            try:
                dataset = _dataset(db, int(request.form["dataset_id"]))
                if not dataset:
                    raise ValueError("Choose one of your own datasets.")
                df = _read_user_dataset(dataset)
                column = request.form.get("column", "")
                operation = request.form.get("aggregation", "count")
                if action == "add_kpi":
                    value = aggregate_dataframe(df, column, operation)
                    config = {"dataset_id": dataset["id"], "column": column,
                              "aggregation": operation, "value": value}
                    _add_widget(db, dashboard_id, "kpi",
                                request.form.get("title", "").strip() or column, config)
                else:
                    chart_type = request.form.get("chart_type", "bar")
                    x_col = request.form.get("x_col", "")
                    y_col = request.form.get("y_col", "")
                    if chart_type not in CHART_TYPES:
                        raise ValueError("Choose a supported chart type.")
                    config = {
                        "dataset_id": dataset["id"], "chart_type": chart_type,
                        "x_col": x_col, "y_col": y_col or None,
                        "aggregation": operation,
                        "x_label": request.form.get("x_label", "").strip(),
                        "y_label": request.form.get("y_label", "").strip(),
                    }
                    chart_config(df, chart_type, x_col, y_col or None,
                                 request.form.get("title", "").strip() or "InsightIQ Chart",
                                 operation=operation,
                                 x_label=request.form.get("x_label") or None,
                                 y_label=request.form.get("y_label") or None,
                                 design=_dashboard_design(selected))
                    widget_title = request.form.get("title", "").strip() or "InsightIQ Chart"
                    _add_widget(db, dashboard_id, "chart", widget_title, config)
                db.execute("UPDATE user_dashboards SET updated_at=CURRENT_TIMESTAMP WHERE id=?",
                           (dashboard_id,))
                db.commit()
                flash("Widget added to your dashboard.", "success")
            except (KeyError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "update_chart":
            try:
                widget_id = int(request.form["widget_id"])
                widget = db.execute(
                    "SELECT * FROM dashboard_widgets WHERE id=? AND dashboard_id=? AND widget_type='chart'",
                    (widget_id, dashboard_id),
                ).fetchone()
                if not widget:
                    raise ValueError("The chart to edit was not found on this dashboard.")
                dataset = _dataset(db, int(request.form["dataset_id"]))
                if not dataset:
                    raise ValueError("Choose one of your available datasets.")
                df = _read_user_dataset(dataset)
                chart_type = request.form.get("chart_type", "")
                x_col = request.form.get("x_col", "")
                y_col = request.form.get("y_col", "") or None
                operation = request.form.get("aggregation", "")
                title = request.form.get("title", "").strip()
                filter_column = request.form.get("filter_column", "")
                filter_value = request.form.get("filter_value", "")
                if chart_type not in CHART_TYPES:
                    raise ValueError("Choose a supported chart type.")
                if filter_column and filter_column not in df.columns:
                    raise ValueError("Choose a valid chart filter column.")
                chart_df = df
                if filter_column and filter_value:
                    chart_df = df[df[filter_column].astype(str) == filter_value]
                chart_config(
                    chart_df, chart_type, x_col, y_col, title or "InsightIQ Chart",
                    operation=operation,
                    x_label=request.form.get("x_label") or None,
                    y_label=request.form.get("y_label") or None,
                    design=_dashboard_design(selected),
                )
                old_config = json.loads(widget["config"])
                config = {
                    key: old_config[key]
                    for key in ("width", "height")
                    if key in old_config
                }
                config.update({
                    "dataset_id": dataset["id"],
                    "chart_type": chart_type,
                    "x_col": x_col,
                    "y_col": y_col,
                    "aggregation": operation,
                    "x_label": request.form.get("x_label", "").strip(),
                    "y_label": request.form.get("y_label", "").strip(),
                    "filter_column": filter_column,
                    "filter_value": filter_value,
                })
                db.execute(
                    "UPDATE dashboard_widgets SET title=?,config=? WHERE id=? AND dashboard_id=?",
                    (title or "InsightIQ Chart", json.dumps(config), widget_id, dashboard_id),
                )
                db.execute(
                    "UPDATE user_dashboards SET updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (dashboard_id,),
                )
                db.commit()
                flash("Chart updated in place.", "success")
            except (KeyError, TypeError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "add_text":
            text = request.form.get("text", "").strip()
            if not text:
                flash("Enter text to add.", "error")
            else:
                _add_widget(db, dashboard_id, "text",
                            request.form.get("title", "").strip() or "Note", {"text": text})
                db.commit()
                flash("Text added to your dashboard.", "success")
        elif action == "add_answer":
            question = request.form.get("question", "").strip()
            try:
                dataset = _dataset(db, int(request.form["dataset_id"]))
                if not dataset or not question:
                    raise ValueError("Choose your dataset and enter a question.")
                config = {"dataset_id": dataset["id"], "question": question}
                _add_widget(db, dashboard_id, "answer", "Data answer", config)
                db.commit()
                flash("Answer added to your dashboard.", "success")
                return redirect(url_for("builder.builder", dashboard_id=dashboard_id,
                                        ask_question=question, ask_dataset_id=dataset["id"]))
            except (KeyError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "add_answer_chart":
            question = request.form.get("question", "").strip()
            try:
                dataset = _dataset(db, int(request.form["dataset_id"]))
                if not dataset or not question:
                    raise ValueError("Choose your dataset and enter a question.")
                result = answer_question(_read_user_dataset(dataset), question)
                spec = result.get("chart_spec")
                if not spec:
                    raise ValueError("This answer does not have a supporting chart.")
                config = {"dataset_id": dataset["id"], **spec}
                _add_widget(db, dashboard_id, "chart", spec["title"], config)
                db.commit()
                flash("Supporting chart added to your dashboard.", "success")
                return redirect(url_for("builder.builder", dashboard_id=dashboard_id,
                                        ask_question=question, ask_dataset_id=dataset["id"]))
            except (KeyError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "ask":
            question = request.form.get("question", "").strip()
            dataset_id = request.form.get("dataset_id", "")
            if not question or not dataset_id.isdigit() or not _dataset(db, int(dataset_id)):
                flash("Choose one of your datasets and enter a question.", "error")
                return redirect(url_for("builder.builder", dashboard_id=dashboard_id))
            db.execute(
                "INSERT INTO analyses(dataset_id,user_id,analysis_type,status) VALUES(?,?,?,?)",
                (int(dataset_id), session["user_id"], "dashboard_question", "completed"),
            )
            db.execute(
                "INSERT INTO activities(user_id,action,details) VALUES(?,?,?)",
                (session["user_id"], "Asked Data", question[:120]),
            )
            db.commit()
            return redirect(url_for("builder.builder", dashboard_id=dashboard_id,
                                    ask_question=question, ask_dataset_id=dataset_id))
        elif action == "remove_widget":
            db.execute("DELETE FROM dashboard_widgets WHERE id=? AND dashboard_id=?",
                       (request.form.get("widget_id"), dashboard_id))
            db.commit()
        elif action == "resize_widget":
            try:
                widget_id = int(request.form["widget_id"])
                width = int(request.form["width"])
                height = int(request.form["height"])
                if width not in {1, 2} or height not in {220, 320, 440, 560}:
                    raise ValueError("Choose one of the available widget sizes.")
                widget = db.execute(
                    "SELECT config FROM dashboard_widgets WHERE id=? AND dashboard_id=?",
                    (widget_id, dashboard_id),
                ).fetchone()
                if not widget:
                    raise ValueError("Dashboard widget was not found.")
                config = json.loads(widget["config"])
                config.update({"width": width, "height": height})
                db.execute(
                    "UPDATE dashboard_widgets SET config=? WHERE id=? AND dashboard_id=?",
                    (json.dumps(config), widget_id, dashboard_id),
                )
                db.commit()
            except (KeyError, ValueError) as exc:
                flash(str(exc), "error")
        elif action == "delete":
            db.execute("DELETE FROM user_dashboards WHERE id=? AND user_id=?",
                       (dashboard_id, session["user_id"]))
            db.commit()
            flash("Dashboard deleted.", "success")
            return redirect(url_for("builder.builder"))
        return redirect(url_for("builder.builder", dashboard_id=dashboard_id,
                                presentation=request.args.get("presentation")))

    selected_dashboard = _dashboard(db, dashboard_id) if dashboard_id else None
    if dashboard_id is not None and selected_dashboard is None:
        flash("Dashboard was not found or is private to another account.", "error")
        return redirect(url_for("builder.builder"))
    slicers = _dashboard_slicers(selected_dashboard) if selected_dashboard else []
    try:
        slicer_views, filter_state = _slicer_views(db, slicers, request.args)
    except (TypeError, ValueError) as exc:
        flash(str(exc), "error")
        return redirect(url_for(
            "builder.builder", dashboard_id=dashboard_id,
            dataset_id=request.args.get("dataset_id"),
        ))
    filter_column = request.args.get("filter_column", "")
    filter_value = request.args.get("filter_value", "")
    source_dataset_id = request.args.get("dataset_id") or (
        str(datasets[0]["id"]) if datasets else ""
    )
    if source_dataset_id and not source_dataset_id.isdigit():
        flash("Choose a valid source dataset.", "error")
        return redirect(url_for("builder.builder", dashboard_id=dashboard_id))
    source_dataset = _dataset(db, int(source_dataset_id)) if source_dataset_id else None
    legacy_filter = (
        (int(source_dataset_id), filter_column, filter_value)
        if source_dataset_id and filter_column and filter_value
        else None
    )
    design = _dashboard_design(selected_dashboard) if selected_dashboard else DEFAULT_DESIGN.copy()
    ask_question = request.args.get("ask_question", "")
    ask_dataset_id = request.args.get("ask_dataset_id", "")
    ask_result = None
    if selected_dashboard and ask_question and ask_dataset_id.isdigit():
        ask_dataset = _dataset(db, int(ask_dataset_id))
        if ask_dataset:
            ask_df = _filtered_dashboard_df(
                ask_dataset, slicer_views, filter_state, legacy_filter
            )
            ask_result = answer_question(ask_df, ask_question)
    widgets = []
    if selected_dashboard:
        widgets = db.execute(
            "SELECT * FROM dashboard_widgets WHERE dashboard_id=? ORDER BY position,id",
            (dashboard_id,),
        ).fetchall()
        rendered = []
        for widget in widgets:
            item = dict(widget)
            config = json.loads(widget["config"])
            item["config_data"] = config
            dataset = _dataset(db, config["dataset_id"]) if "dataset_id" in config else None
            item["editable_columns"] = []
            if widget["widget_type"] in {"chart", "kpi", "answer"}:
                if not dataset:
                    item["error"] = "The source dataset is no longer available."
                else:
                    df = _filtered_dashboard_df(
                        dataset, slicer_views, filter_state, legacy_filter
                    )
                    item["editable_columns"] = _read_user_dataset(dataset).columns.tolist()
                    try:
                        if widget["widget_type"] == "chart":
                            chart_filter_column = config.get("filter_column", "")
                            chart_filter_value = config.get("filter_value", "")
                            if chart_filter_column and chart_filter_column not in df.columns:
                                raise ValueError("The saved chart filter column is no longer available.")
                            if chart_filter_column and chart_filter_value:
                                df = df[df[chart_filter_column].astype(str) == chart_filter_value]
                            item["chart_json"] = chart_config(
                                df, config["chart_type"], config["x_col"], config.get("y_col"),
                                widget["title"], operation=config.get("aggregation", "sum"),
                                x_label=config.get("x_label") or None,
                                y_label=config.get("y_label") or None,
                                design=design,
                            )
                        elif widget["widget_type"] == "kpi":
                            item["value"] = aggregate_dataframe(
                                df, config["column"], config["aggregation"]
                            )
                        elif widget["widget_type"] == "answer":
                            item["answer"] = answer_question(df, config["question"])
                            item["question"] = config["question"]
                    except ValueError as exc:
                        item["error"] = str(exc)
            rendered.append(item)
        widgets = rendered

    profile = {}
    source_columns = []
    source_types = {}
    filter_values = []
    suggestions = []
    if source_dataset:
        source_df = _read_user_dataset(source_dataset)
        profile = profile_dataframe(source_df)
        source_columns = profile["column_names"]
        source_types = profile["detected_types"]
        if filter_column in source_df.columns:
            filter_values = source_df[filter_column].dropna().astype(str).unique().tolist()[:100]
        numeric_columns = source_df.select_dtypes(include="number").columns.tolist()
        if numeric_columns:
            suggestions.extend([
                f"What is the average {numeric_columns[0]}?",
                f"What is the total {numeric_columns[0]}?",
            ])
        if source_columns:
            suggestions.append(f"How many rows are in {source_columns[0]}?")
    return render_template(
        "dashboard_builder.html", dashboards=dashboards, datasets=datasets,
        dashboard=selected_dashboard, widgets=widgets, aggregations=AGGREGATIONS,
        profile=profile, filter_column=filter_column, filter_value=filter_value,
        source_columns=source_columns, source_types=source_types,
        source_dataset_id=source_dataset_id, filter_values=filter_values,
        suggestions=suggestions, slicers=slicer_views, filter_state=filter_state,
        design=design,
        presentation=request.args.get("presentation") == "1",
        ask_question=ask_question, ask_dataset_id=ask_dataset_id, ask_result=ask_result,
    )


@builder_bp.route("/dashboard-builder/<int:dashboard_id>/reorder", methods=["POST"])
@login_required
def reorder(dashboard_id):
    db = get_db(flask.current_app)
    if not _dashboard(db, dashboard_id):
        return jsonify({"error": "Dashboard not found."}), 404
    payload = request.get_json(silent=True) or {}
    ids = payload.get("widget_ids")
    if not isinstance(ids, list) or any(not isinstance(value, int) for value in ids):
        return jsonify({"error": "Invalid widget order."}), 400
    existing = [row[0] for row in db.execute(
        "SELECT id FROM dashboard_widgets WHERE dashboard_id=?", (dashboard_id,)
    ).fetchall()]
    if sorted(ids) != sorted(existing):
        return jsonify({"error": "Widget order does not match this dashboard."}), 400
    db.executemany(
        "UPDATE dashboard_widgets SET position=? WHERE id=? AND dashboard_id=?",
        [(position, widget_id, dashboard_id) for position, widget_id in enumerate(ids)],
    )
    db.commit()
    return jsonify({"ok": True})


@builder_bp.route("/dashboard-builder/<int:dashboard_id>/export", methods=["POST"])
@login_required
def export_pdf(dashboard_id):
    db = get_db(flask.current_app)
    dashboard = _dashboard(db, dashboard_id)
    if not dashboard:
        flash("Dashboard not found.", "error")
        return redirect(url_for("builder.builder"))
    widgets = db.execute(
        "SELECT * FROM dashboard_widgets WHERE dashboard_id=? ORDER BY position,id",
        (dashboard_id,),
    ).fetchall()
    try:
        slicers = _dashboard_slicers(dashboard)
        slicer_views, filter_state = _slicer_views(db, slicers, request.form)
    except (TypeError, ValueError) as exc:
        flash(str(exc), "error")
        return redirect(url_for("builder.builder", dashboard_id=dashboard_id))
    dataset_id = request.form.get("dataset_id", "")
    legacy_filter = None
    if dataset_id.isdigit() and request.form.get("filter_column"):
        legacy_filter = (
            int(dataset_id), request.form["filter_column"],
            request.form.get("filter_value", ""),
        )
    design = _dashboard_design(dashboard)
    styles = getSampleStyleSheet()
    font_name = "Times-Roman" if design["font_family"] == "Georgia" else "Helvetica"
    if design["bold"] and design["italic"]:
        font_name = "Times-BoldItalic" if font_name.startswith("Times") else "Helvetica-BoldOblique"
    elif design["bold"]:
        font_name = "Times-Bold" if font_name.startswith("Times") else "Helvetica-Bold"
    elif design["italic"]:
        font_name = "Times-Italic" if font_name.startswith("Times") else "Helvetica-Oblique"
    body_style = styles["BodyText"].clone("DashboardBody")
    body_style.fontName = font_name
    body_style.fontSize = max(9, design["font_size"] * 0.75)
    body_style.leading = body_style.fontSize * 1.25
    body_style.textColor = colors.HexColor(design["font_color"])
    body_style.alignment = {"left": 0, "center": 1, "right": 2}[design["alignment"]]
    heading_style = styles["Heading2"].clone("DashboardHeading")
    heading_style.fontName = font_name
    heading_style.fontSize = body_style.fontSize + 3
    heading_style.textColor = colors.HexColor(design["chart_title_color"])
    output = Path(flask.current_app.config["EXPORT_FOLDER"]) / (
        f"dashboard_{dashboard_id}_{session['user_id']}.pdf"
    )
    document = SimpleDocTemplate(
        str(output), pagesize=A4,
        rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36,
    )
    story = [
        Paragraph("InsightIQ Dashboard", styles["Title"]),
        Paragraph(escape(dashboard["title"]), styles["Heading1"]),
        Paragraph(escape(dashboard["description"] or "Private analytics dashboard"), body_style),
        Spacer(1, 12),
    ]
    active_filters = []
    if legacy_filter and legacy_filter[2]:
        active_filters.append(f"{legacy_filter[1]} = {legacy_filter[2]}")
    for slicer in slicer_views:
        selected = filter_state.get(slicer["id"])
        if not selected or slicer.get("error"):
            continue
        if "values" in selected:
            value_text = ", ".join(selected["values"])
        elif "min" in selected:
            value_text = f"{selected['min']} to {selected['max']}"
        else:
            value_text = f"{selected.get('start') or 'any'} to {selected.get('end') or 'any'}"
        active_filters.append(f"{slicer['title']}: {value_text}")
    if active_filters:
        story.append(Paragraph("Applied Filters", heading_style))
        for active_filter in active_filters:
            story.append(Paragraph(escape(active_filter), body_style))
        story.append(Spacer(1, 8))

    table_style = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4f46e5")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("FONTSIZE", (0, 0), (-1, -1), max(7, body_style.fontSize - 2)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f8f9fc")),
    ])
    chart_count = 0
    try:
        for widget in widgets:
            config = json.loads(widget["config"])
            widget_type = widget["widget_type"]
            if widget_type == "chart":
                if chart_count:
                    story.append(PageBreak())
                dataset = _dataset(db, config["dataset_id"])
                if not dataset:
                    raise ValueError(f"Source dataset for '{widget['title']}' is no longer available.")
                df = _filtered_dashboard_df(dataset, slicer_views, filter_state, legacy_filter)
                chart_filter_column = config.get("filter_column", "")
                chart_filter_value = config.get("filter_value", "")
                if chart_filter_column and chart_filter_column not in df.columns:
                    raise ValueError(f"Saved filter column for '{widget['title']}' is no longer available.")
                if chart_filter_column and chart_filter_value:
                    df = df[df[chart_filter_column].astype(str) == chart_filter_value]
                chart_json = chart_config(
                    df, config["chart_type"], config["x_col"], config.get("y_col"),
                    widget["title"], operation=config.get("aggregation", "sum"),
                    x_label=config.get("x_label") or None,
                    y_label=config.get("y_label") or None,
                    design=design,
                )
                figure = plotly_io.from_json(chart_json)
                png = plotly_io.to_image(
                    figure, format="png", width=1400, height=900,
                    scale=1, engine="kaleido",
                )
                image = ReportImage(BytesIO(png))
                image._restrictSize(document.width, 450)
                image.hAlign = "CENTER"
                story.append(KeepTogether([
                    Paragraph(escape(widget["title"]), heading_style),
                    Paragraph(
                        escape(
                            f"{config['chart_type'].title()} chart · {config['x_col']}"
                            + (f" vs {config['y_col']}" if config.get("y_col") else "")
                        ),
                        body_style,
                    ),
                    image,
                ]))

                trace = figure.data[0] if figure.data else None
                table_data = []
                if trace and trace.type == "heatmap" and trace.z is not None:
                    x_values = list(trace.x)[:8] if trace.x is not None else []
                    table_data = [["Row / Column", *map(str, x_values)]]
                    y_values = list(trace.y)[:20] if trace.y is not None else []
                    for label, values in zip(y_values, list(trace.z)[:20]):
                        table_data.append([str(label), *[str(value) for value in list(values)[:8]]])
                elif trace:
                    labels = trace.x if trace.x is not None else trace.labels
                    values = trace.y if trace.y is not None else trace.values
                    if labels is not None and values is not None:
                        table_data = [["Category", "Value"]] + [
                            [str(label), str(value)]
                            for label, value in list(zip(labels, values))[:25]
                        ]
                    elif trace.x is not None:
                        table_data = [["Observed values"]] + [[str(value)] for value in list(trace.x)[:25]]
                    elif trace.y is not None:
                        table_data = [["Observed values"]] + [[str(value)] for value in list(trace.y)[:25]]
                if table_data:
                    widths = [document.width / len(table_data[0])] * len(table_data[0])
                    story.extend([
                        Spacer(1, 6),
                        Paragraph("Chart data (up to 25 values)", body_style),
                        Table(table_data, colWidths=widths, repeatRows=1, style=table_style),
                    ])
                story.append(Spacer(1, 8))
                chart_count += 1
                continue

            story.append(Paragraph(escape(widget["title"]), heading_style))
            if widget_type == "text":
                story.append(Paragraph(escape(config["text"]).replace("\n", "<br/>"), body_style))
            elif widget_type == "kpi":
                dataset = _dataset(db, config["dataset_id"])
                if not dataset:
                    raise ValueError(f"Source dataset for KPI '{widget['title']}' is no longer available.")
                df = _filtered_dashboard_df(dataset, slicer_views, filter_state, legacy_filter)
                value = aggregate_dataframe(df, config["column"], config["aggregation"])
                story.append(Table(
                    [[widget["title"], str(value)],
                     [f"{config['aggregation'].title()} of {config['column']}", "Filtered dataset value"]],
                    colWidths=[document.width * 0.62, document.width * 0.38],
                    style=TableStyle([
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(design["chart_background_color"])),
                        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor(design["font_color"])),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                        ("FONTSIZE", (0, 0), (-1, -1), body_style.fontSize),
                        ("PADDING", (0, 0), (-1, -1), 8),
                    ]),
                ))
            elif widget_type == "answer":
                dataset = _dataset(db, config["dataset_id"])
                if not dataset:
                    raise ValueError(f"Source dataset for answer '{widget['title']}' is no longer available.")
                df = _filtered_dashboard_df(dataset, slicer_views, filter_state, legacy_filter)
                result = answer_question(df, config["question"])
                story.append(Paragraph(escape(f"Question: {config['question']}"), body_style))
                story.append(Paragraph(escape(result["answer"]), body_style))
                if result.get("calculation"):
                    story.append(Paragraph(escape(f"Calculation: {result['calculation']}"), body_style))
            story.append(Spacer(1, 10))
        document.build(story)
    except (OSError, RuntimeError, ValueError) as exc:
        output.unlink(missing_ok=True)
        flask.current_app.logger.exception("Dashboard PDF export failed")
        flash(f"Dashboard PDF export failed: {str(exc)[:300]}", "error")
        return redirect(url_for("builder.builder", dashboard_id=dashboard_id))
    return send_file(output, as_attachment=True)
