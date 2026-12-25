from pathlib import Path
from flask import Flask
from werkzeug.security import generate_password_hash

from config import Config
from database.db import init_db, get_db, close_db
from routes.auth import auth_bp
from routes.admin import admin_bp
from routes.dashboard import dashboard_bp
from routes.upload import upload_bp
from routes.analysis import analysis_bp
from routes.insights import insights_bp
from routes.reports import reports_bp
from routes.dashboard_builder import builder_bp


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    app.teardown_appcontext(close_db)
    for key in ("UPLOAD_FOLDER", "EXPORT_FOLDER", "SAMPLE_FOLDER"):
        Path(app.config[key]).mkdir(parents=True, exist_ok=True)

    init_db(app)
    with app.app_context():
        db = get_db(app)
        if not db.execute("SELECT 1 FROM users WHERE username='admin'").fetchone():
            db.executemany(
                "INSERT INTO users(username,password_hash,full_name,email,role) VALUES(?,?,?,?,?)",
                [
                    ("admin", generate_password_hash("Admin@123"), "System Administrator", "admin@insightiq.local", "admin"),
                    ("hrmanager", generate_password_hash("Hr@123"), "HR Manager", "hr@insightiq.local", "hr"),
                    ("student", generate_password_hash("Student@123"), "Student", "student@insightiq.local", "student"),
                ],
            )
            db.commit()
        setting = db.execute(
            "SELECT setting_value FROM app_settings WHERE setting_key='max_upload_mb'"
        ).fetchone()
        if setting:
            app.config["MAX_CONTENT_LENGTH"] = int(setting["setting_value"]) * 1024 * 1024

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(analysis_bp)
    app.register_blueprint(insights_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(builder_bp)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)