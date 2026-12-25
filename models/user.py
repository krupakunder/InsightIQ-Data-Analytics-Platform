from database.db import get_db
from werkzeug.security import generate_password_hash

def find_user(app, username):
    return get_db(app).execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()

def create_user(app, username, password, full_name, email, role="student"):
    db = get_db(app)
    db.execute(
        "INSERT INTO users (username,password_hash,full_name,email,role) VALUES (?,?,?,?,?)",
        (username, generate_password_hash(password), full_name, email, role),
    )
    db.commit()