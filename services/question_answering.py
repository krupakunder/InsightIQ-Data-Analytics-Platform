import re

import pandas as pd

from services.data_analysis import aggregate_dataframe, group_analysis
from services.visualization import chart_config

_OPERATIONS = [
    (r"\b(unique\s+count|distinct\s+count|number of unique|how many different)\b", "nunique"),
    (r"\b(average|mean)\b", "mean"),
    (r"\b(sum|total)\b", "sum"),
    (r"\b(count|how many)\b", "count"),
    (r"\b(minimum|lowest|smallest|min)\b", "min"),
    (r"\b(maximum|highest|largest|max|top)\b", "max"),
    (r"\b(median)\b", "median"),
    (r"\b(standard deviation|std)\b", "std"),
    (r"\b(variance|var)\b", "var"),
]


def _column_matches(df, question):
    normalized = re.sub(r"[^a-z0-9]+", " ", question.lower()).strip()
    matches = []
    for column in df.columns:
        name = re.sub(r"[^a-z0-9]+", " ", str(column).lower()).strip()
        if name and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", normalized):
            matches.append((len(name), column))
    return [column for _, column in sorted(matches, key=lambda item: item[0], reverse=True)]


def answer_question(df, question):
    q = question.strip()
    matches = _column_matches(df, q)
    operation = next(
        (op for pattern, op in _OPERATIONS if re.search(pattern, q.lower())),
        None,
    )
    if not operation and re.search(r"\b(how many|count)\b", q.lower()):
        operation = "count"

    if not matches:
        if re.search(r"\b(rows|records|observations)\b", q.lower()):
            return {
                "answer": f"The dataset contains {len(df):,} records.",
                "calculation": "Counted dataset rows.",
                "chart": None,
            }
        return {
            "answer": "I couldn't match a column in that question. Include a dataset column name and a supported calculation.",
            "calculation": None,
            "chart": None,
        }

    value_column = matches[0]
    group_column = None
    if len(matches) > 1:
        after_by = re.split(r"\b(?:by|per|for each)\b", q, maxsplit=1, flags=re.IGNORECASE)
        group_match = None
        if len(after_by) == 2:
            group_match = next(
                (column for column in matches
                 if re.sub(r"[^a-z0-9]+", " ", str(column).lower()).strip()
                 in re.sub(r"[^a-z0-9]+", " ", after_by[1].lower())),
                None,
            )
        numeric_matches = [
            column for column in matches
            if pd.api.types.is_numeric_dtype(df[column])
        ]
        if group_match is not None:
            group_column = group_match
            value_column = next((column for column in matches if column != group_column), matches[0])
        elif len(numeric_matches) == 1:
            value_column = numeric_matches[0]
            group_column = next(column for column in matches if column != value_column)
        elif operation in {"max", "count", None}:
            group_column, value_column = matches[0], matches[1]
    if operation is None:
        return {
            "answer": "Choose a supported calculation such as sum, average, count, unique count, minimum, maximum, median, standard deviation, or variance.",
            "calculation": None,
            "chart": None,
        }

    try:
        if group_column and operation in {"sum", "mean", "count", "nunique", "min", "max", "median"}:
            data = df
            display_operation = operation
            if operation == "max" and not pd.api.types.is_numeric_dtype(df[value_column]):
                normalized = df[value_column].astype(str).str.strip().str.lower()
                positives = {"yes", "true", "left", "terminated", "1"}
                filtered = df[normalized.isin(positives)]
                if not filtered.empty and "attrition" in str(value_column).lower():
                    data = filtered
                    display_operation = "count"
            if operation == "max" and re.search(r"\btop\s+(five|5|ten|10)\b", q.lower()) and pd.api.types.is_numeric_dtype(df[value_column]):
                display_operation = "sum"
            if not pd.api.types.is_numeric_dtype(data[value_column]) and display_operation == "max":
                result = data.groupby(group_column)[value_column].size().sort_values(ascending=False).head(20).rename("count").reset_index().to_dict(orient="records")
                result_key = "count"
            else:
                result = group_analysis(data, group_column, value_column, display_operation)
                result_key = value_column
            if not result:
                raise ValueError("There are no valid rows to calculate.")
            top_count = 10 if re.search(r"\b(top\s+(ten|10))\b", q.lower()) else 5 if re.search(r"\btop\s+(five|5)\b", q.lower()) else 1
            direction = "highest" if re.search(r"\b(highest|largest|top|max)\b", q.lower()) else "highest"
            top_rows = result[:top_count]
            value = top_rows[0][result_key]
            if top_count > 1:
                answer_text = "Top results: " + ", ".join(
                    f"{row[group_column]} ({row[result_key]})" for row in top_rows
                )
            else:
                answer_text = f"{top_rows[0][group_column]} has the {direction} {value_column} result: {value}."
            chart_data = data
            if result_key == "count":
                chart_data = data[data[value_column].astype(str).str.strip().str.lower().isin(
                    {"yes", "true", "left", "terminated", "1"}
                )] if "attrition" in str(value_column).lower() else data
                y_axis = None
                chart_aggregation = "count"
            else:
                y_axis = value_column
                chart_aggregation = display_operation
            supporting_chart = chart_config(
                chart_data, "bar", group_column, y_axis,
                f"{chart_aggregation.title()} of {value_column} by {group_column}",
                operation=chart_aggregation,
            )
            return {
                "answer": answer_text,
                "calculation": f"Grouped by {group_column}; {display_operation}({value_column}); sorted by result.",
                "chart": supporting_chart,
                "chart_spec": {"chart_type": "bar", "x_col": group_column,
                               "y_col": y_axis, "aggregation": chart_aggregation,
                               "title": f"{chart_aggregation.title()} of {value_column} by {group_column}"},
            }

        value = aggregate_dataframe(df, value_column, operation)
        labels = {
            "sum": "Sum", "mean": "Average", "count": "Count",
            "nunique": "Unique count", "min": "Minimum", "max": "Maximum",
            "median": "Median", "std": "Standard deviation", "var": "Variance",
        }
        return {
            "answer": f"{labels[operation]} of {value_column}: {value:,.4g}" if isinstance(value, (int, float)) else f"{labels[operation]} of {value_column}: {value}",
            "calculation": f"{operation}({value_column}) using non-missing dataset values.",
            "chart": None,
        }
    except ValueError as exc:
        return {"answer": str(exc), "calculation": None, "chart": None}
