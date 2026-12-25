import pandas as pd

def clean_dataframe(df, operations):
    cleaned = df.copy()
    if "drop_duplicates" in operations:
        cleaned = cleaned.drop_duplicates()
    if "fill_numeric" in operations:
        for col in cleaned.select_dtypes(include="number").columns:
            cleaned[col] = cleaned[col].fillna(cleaned[col].median())
    if "fill_categorical" in operations:
        for col in cleaned.select_dtypes(exclude="number").columns:
            if cleaned[col].isna().any():
                cleaned[col] = cleaned[col].fillna("Unknown")
    if "convert_numeric" in operations:
        for col in cleaned.columns:
            if cleaned[col].dtype == "object":
                converted = pd.to_numeric(
                    cleaned[col].astype(str).str.replace(",", "", regex=False),
                    errors="ignore",
                )
                if converted.dtype != "object":
                    cleaned[col] = converted
    return cleaned.dropna(how="all")