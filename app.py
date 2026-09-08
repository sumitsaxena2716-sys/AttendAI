from flask import Flask
from modules.database import get_db_connection

app = Flask(__name__)


@app.route("/")
def home():
    return "AttendAI - Smart Attendance System"


@app.route("/db-test")
def db_test():
    db = get_db_connection()

    if db:
        db.close()
        return "Database connection successful!"

    return "Database connection failed!", 500


if __name__ == "__main__":
    app.run(debug=True)