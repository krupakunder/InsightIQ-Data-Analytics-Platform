import pandas as pd


def _column_type(series):
    dtype = series.dtype
    if pd.api.types.is_bool_dtype(dtype):
        return "Boolean"
    if pd.api.types.is_integer_dtype(dtype):
        return "Integer"
    if pd.api.types.is_float_dtype(dtype):
        return "Float"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "DateTime"
    if pd.api.types.is_numeric_dtype(dtype):
        return "Numeric"

    values = series.dropna()
    if not values.empty:
        sample = values.astype(str).head(100)
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
        if parsed.notna().mean() >= 0.9:
            return "DateTime"
        unique_ratio = values.nunique() / len(values)
        if unique_ratio <= 0.2 or values.nunique() <= 20:
            return "Categorical"
    return "String / Text"


def profile_dataframe(df):
    numeric = df.select_dtypes(include="number")
    summaries = []
    for col in numeric.columns:
        series = df[col].dropna()
        summaries.append({
            "column": col,
            "min": round(float(series.min()), 4) if not series.empty else None,
            "max": round(float(series.max()), 4) if not series.empty else None,
            "mean": round(float(series.mean()), 4) if not series.empty else None,
            "median": round(float(series.median()), 4) if not series.empty else None,
            "std": round(float(series.std()), 4) if not series.empty else None,
        })
    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "column_names": list(map(str, df.columns)),
        "dtypes": {str(k): str(v) for k, v in df.dtypes.items()},
        "detected_types": {str(k): _column_type(df[k]) for k in df.columns},
        "missing": {str(k): int(v) for k, v in df.isna().sum().items()},
        "duplicates": int(df.duplicated().sum()),
        "unique": {str(k): int(df[k].nunique(dropna=True)) for k in df.columns},
        "numeric_summaries": summaries,
    }