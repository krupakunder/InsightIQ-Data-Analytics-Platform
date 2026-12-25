import pandas as pd


AGGREGATIONS = {
    "sum": "Sum",
    "mean": "Average (Mean)",
    "count": "Count",
    "nunique": "Unique Count",
    "min": "Minimum",
    "max": "Maximum",
    "median": "Median",
    "std": "Standard Deviation",
    "var": "Variance",
}


def descriptive_stats(df, columns=None):
    selected = df if not columns else df[columns]
    numeric = selected.select_dtypes(include="number")
    return numeric.describe().transpose().reset_index().rename(
        columns={"index": "column"}
    ).to_dict(orient="records")

def correlation_matrix(df):
    numeric = df.select_dtypes(include="number")
    if numeric.shape[1] < 2:
        return None
    return numeric.corr().round(4).fillna(0)

def group_analysis(df, group_col, value_col, operation="sum"):
    if group_col not in df or value_col not in df:
        raise ValueError("Selected columns are not available.")
    if operation not in AGGREGATIONS:
        raise ValueError("Unsupported aggregation.")
    series = df[value_col]
    if operation not in {"count", "nunique"} and not pd.api.types.is_numeric_dtype(series):
        raise ValueError(f"{AGGREGATIONS[operation]} requires a numeric column.")
    result = getattr(df.groupby(group_col)[value_col], operation)().sort_values(
        ascending=operation == "min"
    ).head(20)
    return result.reset_index().to_dict(orient="records")


def aggregate_dataframe(df, column, operation):
    if column not in df.columns:
        raise ValueError("Select an available column.")
    if operation not in AGGREGATIONS:
        raise ValueError("Unsupported aggregation.")
    series = df[column]
    if operation not in {"count", "nunique"} and not pd.api.types.is_numeric_dtype(series):
        raise ValueError(f"{AGGREGATIONS[operation]} is only available for numeric columns.")
    result = getattr(series, operation)()
    if pd.isna(result):
        raise ValueError(f"No valid values are available for {column}.")
    return result.item() if hasattr(result, "item") else result


def date_group_analysis(df, date_column, value_column, operation, frequency):
    if date_column not in df.columns or value_column not in df.columns:
        raise ValueError("Select available date and value columns.")
    if operation not in AGGREGATIONS:
        raise ValueError("Unsupported aggregation.")
    if operation not in {"count", "nunique"} and not pd.api.types.is_numeric_dtype(df[value_column]):
        raise ValueError(f"{AGGREGATIONS[operation]} requires a numeric column.")
    periods = {"day": "D", "month": "M", "quarter": "Q", "year": "Y"}
    if frequency not in periods:
        raise ValueError("Choose day, month, quarter, or year.")
    dates = pd.to_datetime(df[date_column], errors="coerce", format="mixed")
    values = df[value_column]
    valid = dates.notna()
    frame = pd.DataFrame({"period": dates[valid].dt.to_period(periods[frequency]).astype(str),
                          "value": values[valid]})
    result = frame.groupby("period")["value"].agg(operation)
    if result.empty:
        raise ValueError("No valid dates are available for the selected column.")
    return [{"period": str(index), "value": value.item() if hasattr(value, "item") else value}
            for index, value in result.items()]