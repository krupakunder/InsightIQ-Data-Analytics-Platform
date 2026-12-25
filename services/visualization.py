import plotly.graph_objects as go
import pandas as pd


def chart_config(
    df,
    chart_type,
    x_col,
    y_col=None,
    title="InsightIQ Chart",
    operation="sum",
    x_label=None,
    y_label=None,
    design=None,
):
    if x_col not in df:
        raise ValueError("Invalid X-axis column.")
    if y_col and y_col not in df:
        raise ValueError("Invalid Y-axis column.")
    allowed = {"sum", "mean", "count", "nunique", "min", "max", "median", "std", "var"}
    if operation not in allowed:
        raise ValueError("Unsupported aggregation.")
    if y_col and operation not in {"count", "nunique"} and not pd.api.types.is_numeric_dtype(df[y_col]):
        raise ValueError("This aggregation requires a numeric Y-axis column.")

    def grouped_values():
        if y_col:
            series = df.groupby(x_col, dropna=False)[y_col].agg(operation)
        else:
            series = df.groupby(x_col, dropna=False).size()
        series = series.dropna()
        if chart_type not in {"line", "area"}:
            series = series.sort_values(ascending=False).head(50)
        return series

    fig = go.Figure()
    if chart_type == "pie":
        series = grouped_values().head(15)
        fig.add_trace(go.Pie(labels=series.index.astype(str), values=series.values,
                             hovertemplate="%{label}<br>%{value}<extra></extra>"))
    elif chart_type == "histogram":
        fig.add_trace(go.Histogram(x=df[x_col].dropna(), name=x_col))
    elif chart_type == "bar":
        grouped = grouped_values()
        fig.add_trace(go.Bar(x=[str(v) for v in grouped.index], y=grouped.values,
                             hovertemplate="%{x}<br>%{y}<extra></extra>"))
    elif chart_type == "line":
        series = grouped_values().sort_index()
        fig.add_trace(go.Scatter(x=[str(v) for v in series.index], y=series.values,
                                 mode="lines+markers", hovertemplate="%{x}<br>%{y}<extra></extra>"))
    elif chart_type == "area":
        series = grouped_values().sort_index()
        fig.add_trace(go.Scatter(x=[str(v) for v in series.index], y=series.values,
                                 fill="tozeroy", hovertemplate="%{x}<br>%{y}<extra></extra>"))
    elif chart_type == "box":
        value_col = y_col or x_col
        if not pd.api.types.is_numeric_dtype(df[value_col]):
            raise ValueError("Box plots require a numeric value column.")
        fig.add_trace(go.Box(y=df[value_col].dropna(), name=value_col))
    elif chart_type == "scatter":
        if not y_col or y_col not in df:
            raise ValueError("Scatter plots require an X and Y column.")
        if not pd.api.types.is_numeric_dtype(df[x_col]) or not pd.api.types.is_numeric_dtype(df[y_col]):
            raise ValueError("Scatter plots require numeric X and Y columns.")
        fig.add_trace(go.Scatter(x=df[x_col], y=df[y_col], mode="markers",
                                 hovertemplate="%{x}<br>%{y}<extra></extra>"))
    elif chart_type == "heatmap":
        corr = df.select_dtypes(include="number").corr().fillna(0)
        if corr.shape[1] < 2:
            raise ValueError("A heatmap requires at least two numeric columns.")
        fig.add_trace(go.Heatmap(z=corr.values, x=corr.columns, y=corr.index, colorscale="Viridis"))
    else:
        raise ValueError("Unsupported chart type.")
    fig.update_layout(title=title, xaxis_title=x_label or x_col,
                      yaxis_title=y_label or (f"{operation.title()} of {y_col}" if y_col else "Record count"),
                      template="plotly_white", height=430,
                      margin=dict(l=40,r=20,t=60,b=40),
                      paper_bgcolor="rgba(0,0,0,0)")
    if design:
        chart_text_color = design.get("chart_text_color", "#263254")
        chart_background = design.get("chart_background_color", "#ffffff")
        fig.update_layout(
            font={
                "family": design.get("font_family", "Arial"),
                "size": int(design.get("font_size", 14)),
                "color": chart_text_color,
            },
            title_font_color=design.get("chart_title_color", "#263254"),
            paper_bgcolor=chart_background,
            plot_bgcolor=chart_background,
        )
        fig.update_xaxes(color=chart_text_color)
        fig.update_yaxes(color=chart_text_color)
    return fig.to_json()


def recommend_charts(df):
    numeric = df.select_dtypes(include="number").columns.tolist()
    categorical = [
        column for column in df.columns
        if not pd.api.types.is_numeric_dtype(df[column])
    ]
    recommendations = []
    if categorical and numeric:
        recommendations.append({"type": "bar", "x": str(categorical[0]), "y": str(numeric[0])})
    if numeric:
        recommendations.append({"type": "histogram", "x": str(numeric[0]), "y": ""})
    if len(numeric) >= 2:
        recommendations.append({"type": "scatter", "x": str(numeric[0]), "y": str(numeric[1])})
        recommendations.append({"type": "heatmap", "x": str(numeric[0]), "y": ""})
    if categorical:
        recommendations.append({"type": "pie", "x": str(categorical[0]), "y": ""})
    return recommendations