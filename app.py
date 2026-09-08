from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import check_password_hash
from modules.database import get_db_connection

app = Flask(__name__)

app.config["SECRET_KEY"] = "attendai-development-key"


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


@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Email and password are required.")
            return redirect(url_for("login"))

        db = get_db_connection()

        if not db:
            flash("Database connection failed.")
            return redirect(url_for("login"))

        cursor = db.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT user_id, email, password_hash, role, is_active
                FROM users
                WHERE email = %s
                """,
                (email,)
            )

            user = cursor.fetchone()

            if user is None:
                flash("Invalid email or password.")
                return redirect(url_for("login"))

            if not user["is_active"]:
                flash("Your account is inactive.")
                return redirect(url_for("login"))

            if not check_password_hash(user["password_hash"], password):
                flash("Invalid email or password.")
                return redirect(url_for("login"))

            session["user_id"] = user["user_id"]
            session["email"] = user["email"]
            session["role"] = user["role"]

            return redirect(url_for("dashboard"))

        finally:
            cursor.close()
            db.close()

    return render_template("login.html")


@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    return f"""
        <h1>Welcome to AttendAI</h1>
        <p>Email: {session['email']}</p>
        <p>Role: {session['role']}</p>
        <a href="/logout">Logout</a>
    """


@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)