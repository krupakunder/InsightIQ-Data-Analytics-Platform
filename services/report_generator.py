from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from .data_profiling import profile_dataframe
from .ai_insights import generate_insights

def generate_report(df, dataset_name, output_path):
    profile = profile_dataframe(df)
    insights = generate_insights(df)
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(output_path), pagesize=A4,
                            rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    story = [
        Paragraph("<b><font color='#2216b8'>InsightIQ</font></b>", styles["Title"]),
        Paragraph("Intelligent Data Analytics Report", styles["Heading2"]),
        Spacer(1, 12),
        Paragraph(f"<b>Dataset:</b> {dataset_name}", styles["BodyText"]),
        Paragraph(f"<b>Generated:</b> {datetime.now().strftime('%Y-%m-%d %H:%M')}", styles["BodyText"]),
        Spacer(1, 16),
        Paragraph("Dataset Overview", styles["Heading2"]),
        Table([
            ["Rows", str(profile["rows"])],
            ["Columns", str(profile["columns"])],
            ["Duplicate records", str(profile["duplicates"])],
            ["Missing values", str(sum(profile["missing"].values()))],
        ], colWidths=[150, 250], style=TableStyle([
            ("BACKGROUND",(0,0),(0,-1),colors.HexColor("#eef2ff")),
            ("GRID",(0,0),(-1,-1),0.5,colors.HexColor("#cbd5e1")),
            ("PADDING",(0,0),(-1,-1),6),
        ])),
        Spacer(1,16),
        Paragraph("Data Quality", styles["Heading2"]),
    ]
    quality_rows = [["Column","Type","Missing","Unique"]]
    for col in profile["column_names"]:
        quality_rows.append([
            str(col), profile["dtypes"].get(col,""),
            str(profile["missing"].get(col,0)),
            str(profile["unique"].get(col,0)),
        ])
    story.append(Table(quality_rows[:31], repeatRows=1, colWidths=[180,100,80,80],
                       style=TableStyle([
                           ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#4f46e5")),
                           ("TEXTCOLOR",(0,0),(-1,0),colors.white),
                           ("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#cbd5e1")),
                           ("FONTSIZE",(0,0),(-1,-1),8),
                       ])))
    story.extend([Spacer(1,16), Paragraph("Key Insights",styles["Heading2"])])
    for item in insights:
        story.append(Paragraph(f"<b>{item['title']}:</b> {item['finding']}", styles["BodyText"]))
        story.append(Paragraph(f"<font size='8' color='#64748b'>Derived by: {item['derivation']}</font>", styles["BodyText"]))
        story.append(Spacer(1,6))
    doc.build(story)
    return str(output_path)