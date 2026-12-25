# InsightIQ

InsightIQ is a Flask, SQLite, Pandas and Plotly application for dataset upload, profiling, cleaning, analysis, rule-based insights, natural-language queries and PDF reporting. It includes Admin, HR Manager and Student dashboards, private drag-and-reorder dashboards, an integrated Ask Your Data panel, presentation mode and administrator history management.

Administrators can configure the maximum dataset upload size (5–100 MB) from **Application Settings**.

Dashboard PDF chart images use the free Plotly/Kaleido renderer and require Google Chrome or Chromium on the machine.

## Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`.

## One-click Windows startup

After installing the dependencies once, double-click `run_insightiq.bat` in the project folder. It prefers the existing `.venv`, checks that the required packages are available, and opens InsightIQ in your default browser. The launcher does not install or upgrade packages automatically. If dependencies are missing, use the setup commands above, then run the batch file again. Keep its terminal window open while the server is running.

Set the `SECRET_KEY` environment variable to a stable random secret before deploying. The generated local-development secret changes when the application restarts.

## Demo Accounts

- Admin: `admin` / `Admin@123`
- HR Manager: `hrmanager` / `Hr@123`
- Student: `student` / `Student@123`

These are local demonstration accounts created on first startup. Change their passwords before sharing or deploying the app.