def generate_insights(df):
    insights = []
    numeric = df.select_dtypes(include="number")
    for col in numeric.columns:
        series = df[col].dropna()
        if len(series) >= 2:
            highest = series.max()
            lowest = series.min()
            insights.append({
                "title": f"{col}: range of values",
                "finding": f"The highest observed {col} is {highest:g} and the lowest is {lowest:g}.",
                "derivation": f"Calculated from {len(series)} non-missing numeric values in column '{col}'.",
                "type": "range",
            })
    corr = numeric.corr().fillna(0) if numeric.shape[1] >= 2 else None
    if corr is not None:
        pairs = []
        for i, left in enumerate(corr.columns):
            for right in corr.columns[i+1:]:
                pairs.append((abs(float(corr.loc[left, right])), float(corr.loc[left, right]), left, right))
        if pairs:
            _, value, left, right = max(pairs)
            strength = "strong positive" if value > 0.7 else "strong negative" if value < -0.7 else "moderate"
            insights.append({
                "title": "Notable correlation",
                "finding": f"{left} and {right} show a {strength} relationship (correlation {value:.2f}).",
                "derivation": "Computed using Pearson correlation over available numeric values.",
                "type": "correlation",
            })
    for col in df.select_dtypes(exclude="number").columns:
        counts = df[col].dropna().value_counts()
        if len(counts):
            insights.append({
                "title": f"Most common {col}",
                "finding": f"{counts.index[0]} appears most often with {int(counts.iloc[0])} records.",
                "derivation": f"Calculated from the frequency count of non-missing values in '{col}'.",
                "type": "category",
            })
            if len(insights) >= 8:
                break
    return insights[:10]