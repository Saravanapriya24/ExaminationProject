"""Simple Online Examination System using Flask and SQLite.

Features:
- Admin and student authentication
- Admin: manage exams, questions, options, and view results
- Student: register/login, take exams with timer, auto-evaluated MCQs, view results

Run this app with:  python app.py
"""

import os
import sqlite3
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    g,
)
from werkzeug.security import generate_password_hash, check_password_hash


# ---------------------------
# Flask app configuration
# ---------------------------

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key-to-something-secure-in-production"  # Use a strong random value in production
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = False  # Set to True in production with HTTPS
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "exam_system.db")


# ---------------------------
# Database helpers
# ---------------------------

def get_db():
    """Get a database connection for the current request context."""
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row  # Access columns by name
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(exception):  # type: ignore[override]
    """Close the database connection at the end of the request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create tables if they do not exist and seed an admin user."""
    db = get_db()
    cursor = db.cursor()

    # Users table: stores both admin and students
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','student'))
        )
        """
    )

    # Exams table
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS exams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            time_limit_minutes INTEGER NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        )
        """
    )

    # Questions table
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            exam_id INTEGER NOT NULL,
            question_text TEXT NOT NULL,
            FOREIGN KEY(exam_id) REFERENCES exams(id) ON DELETE CASCADE
        )
        """
    )

    # Options table (MCQ options)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS options (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id INTEGER NOT NULL,
            option_text TEXT NOT NULL,
            is_correct INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(question_id) REFERENCES questions(id) ON DELETE CASCADE
        )
        """
    )

    # Results table (per exam attempt)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            exam_id INTEGER NOT NULL,
            score INTEGER NOT NULL,
            total_questions INTEGER NOT NULL,
            submitted_at TEXT NOT NULL,
            FOREIGN KEY(student_id) REFERENCES users(id),
            FOREIGN KEY(exam_id) REFERENCES exams(id)
        )
        """
    )

    # Answers table (optional: store each selected answer)
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            result_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            selected_option_id INTEGER,
            is_correct INTEGER NOT NULL,
            FOREIGN KEY(result_id) REFERENCES results(id),
            FOREIGN KEY(question_id) REFERENCES questions(id),
            FOREIGN KEY(selected_option_id) REFERENCES options(id)
        )
        """
    )

    # Seed a default admin account if none exists
    cursor.execute("SELECT id FROM users WHERE role='admin' LIMIT 1")
    existing_admin = cursor.fetchone()
    if existing_admin is None:
        cursor.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            ("admin", generate_password_hash("admin123"), "admin"),
        )
        print("Created default admin user: username='admin', password='admin123'")

    db.commit()


# ---------------------------
# Authentication helpers
# ---------------------------


def login_required(role=None):
    """Decorator to protect routes.

    If role is provided ("admin" or "student"), the user must have that role.
    """

    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("login"))

            if role is not None and session.get("role") != role:
                flash("You are not authorized to access this page.", "danger")
                # Redirect based on role
                if session.get("role") == "admin":
                    return redirect(url_for("admin_dashboard"))
                else:
                    return redirect(url_for("student_dashboard"))

            return view_func(*args, **kwargs)

        return wrapped_view

    return decorator


@app.before_request
def load_logged_in_user():
    """Load the current user into the `g` object if logged in."""
    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
    else:
        try:
            db = get_db()
            g.user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        except:
            g.user = None


# ---------------------------
# Public routes: home, login, registration
# ---------------------------


@app.route("/")
def index():
    """Homepage: redirect user to the correct dashboard if logged in."""
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    elif session.get("role") == "student":
        return redirect(url_for("student_dashboard"))
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Handle login for both admin and student users."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            # Successful login: store minimal info in session
            session.clear()
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            flash("Logged in successfully.", "success")
            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))
            else:
                return redirect(url_for("student_dashboard"))
        else:
            flash("Invalid username or password.", "danger")

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    """Student registration route.

    Admin users are seeded automatically in the database.
    """
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not username or not password:
            flash("Username and password are required.", "warning")
            return render_template("register.html")
        if password != confirm_password:
            flash("Passwords do not match.", "warning")
            return render_template("register.html")

        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'student')",
                (username, generate_password_hash(password)),
            )
            db.commit()
            flash("Registration successful. You can now log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            # Username already exists
            flash("Username already taken. Please choose another.", "danger")

    return render_template("register.html")


@app.route("/logout")
def logout():
    """Log out the current user and clear the session."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


# ---------------------------
# Admin routes
# ---------------------------


@app.route("/admin/dashboard")
@login_required(role="admin")
def admin_dashboard():
    """Admin dashboard showing quick stats."""
    db = get_db()
    total_exams = db.execute("SELECT COUNT(*) FROM exams").fetchone()[0]
    total_students = db.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0]
    total_results = db.execute("SELECT COUNT(*) FROM results").fetchone()[0]
    return render_template(
        "admin_dashboard.html",
        total_exams=total_exams,
        total_students=total_students,
        total_results=total_results,
    )


@app.route("/admin/exams")
@login_required(role="admin")
def admin_exams():
    """List all exams for admin management."""
    db = get_db()
    exams = db.execute("SELECT * FROM exams ORDER BY id DESC").fetchall()
    return render_template("admin_exams.html", exams=exams)


@app.route("/admin/exams/create", methods=["GET", "POST"])
@login_required(role="admin")
def create_exam():
    """Create a new exam."""
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        time_limit = request.form.get("time_limit_minutes", "").strip()

        if not title or not time_limit.isdigit():
            flash("Title and valid time limit are required.", "warning")
            return render_template("admin_exam_form.html", exam=None)

        db = get_db()
        db.execute(
            "INSERT INTO exams (title, description, time_limit_minutes, is_active) VALUES (?, ?, ?, 1)",
            (title, description, int(time_limit)),
        )
        db.commit()
        flash("Exam created successfully.", "success")
        return redirect(url_for("admin_exams"))

    return render_template("admin_exam_form.html", exam=None)


@app.route("/admin/exams/<int:exam_id>/edit", methods=["GET", "POST"])
@login_required(role="admin")
def edit_exam(exam_id):
    """Edit an existing exam."""
    db = get_db()
    exam = db.execute("SELECT * FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if exam is None:
        flash("Exam not found.", "danger")
        return redirect(url_for("admin_exams"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        time_limit = request.form.get("time_limit_minutes", "").strip()
        is_active = 1 if request.form.get("is_active") == "on" else 0

        if not title or not time_limit.isdigit():
            flash("Title and valid time limit are required.", "warning")
            return render_template("admin_exam_form.html", exam=exam)

        db.execute(
            "UPDATE exams SET title=?, description=?, time_limit_minutes=?, is_active=? WHERE id=?",
            (title, description, int(time_limit), is_active, exam_id),
        )
        db.commit()
        flash("Exam updated successfully.", "success")
        return redirect(url_for("admin_exams"))

    return render_template("admin_exam_form.html", exam=exam)


@app.route("/admin/exams/<int:exam_id>/delete", methods=["POST"])
@login_required(role="admin")
def delete_exam(exam_id):
    """Delete an exam and its related questions/options."""
    db = get_db()
    db.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
    db.commit()
    flash("Exam deleted.", "info")
    return redirect(url_for("admin_exams"))


@app.route("/admin/exams/<int:exam_id>/questions", methods=["GET", "POST"])
@login_required(role="admin")
def manage_questions(exam_id):
    """Add and list questions for a given exam.

    For simplicity, each question is created together with its options in one form.
    """
    db = get_db()
    exam = db.execute("SELECT * FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if exam is None:
        flash("Exam not found.", "danger")
        return redirect(url_for("admin_exams"))

    if request.method == "POST":
        question_text = request.form.get("question_text", "").strip()
        options = [
            request.form.get("option1", "").strip(),
            request.form.get("option2", "").strip(),
            request.form.get("option3", "").strip(),
            request.form.get("option4", "").strip(),
        ]
        correct_option = request.form.get("correct_option")  # value 1-4

        if not question_text or not all(options) or correct_option not in {"1", "2", "3", "4"}:
            flash("Please provide question text, all options, and select the correct option.", "warning")
        else:
            cursor = db.cursor()
            cursor.execute(
                "INSERT INTO questions (exam_id, question_text) VALUES (?, ?)",
                (exam_id, question_text),
            )
            question_id = cursor.lastrowid

            for idx, option_text in enumerate(options, start=1):
                is_correct = 1 if str(idx) == correct_option else 0
                cursor.execute(
                    "INSERT INTO options (question_id, option_text, is_correct) VALUES (?, ?, ?)",
                    (question_id, option_text, is_correct),
                )

            db.commit()
            flash("Question added successfully.", "success")
            return redirect(url_for("manage_questions", exam_id=exam_id))

    questions = db.execute(
        "SELECT * FROM questions WHERE exam_id = ? ORDER BY id", (exam_id,)
    ).fetchall()

    # For display, also fetch options per question
    question_options = {}
    for q in questions:
        opts = db.execute(
            "SELECT * FROM options WHERE question_id = ? ORDER BY id", (q["id"],)
        ).fetchall()
        question_options[q["id"]] = opts

    return render_template(
        "admin_questions.html",
        exam=exam,
        questions=questions,
        question_options=question_options,
    )


@app.route("/admin/questions/<int:question_id>/delete", methods=["POST"])
@login_required(role="admin")
def delete_question(question_id):
    """Delete a question and its options."""
    db = get_db()
    exam = db.execute(
        "SELECT exam_id FROM questions WHERE id = ?", (question_id,)
    ).fetchone()
    if exam is None:
        flash("Question not found.", "danger")
        return redirect(url_for("admin_exams"))

    exam_id = exam["exam_id"]
    db.execute("DELETE FROM questions WHERE id = ?", (question_id,))
    db.commit()
    flash("Question deleted.", "info")
    return redirect(url_for("manage_questions", exam_id=exam_id))


@app.route("/admin/results")
@login_required(role="admin")
def admin_results():
    """View all student results and scores."""
    db = get_db()
    results = db.execute(
        """
        SELECT r.id, u.username AS student_name, e.title AS exam_title,
               r.score, r.total_questions, r.submitted_at
        FROM results r
        JOIN users u ON r.student_id = u.id
        JOIN exams e ON r.exam_id = e.id
        ORDER BY r.submitted_at DESC
        """
    ).fetchall()
    return render_template("admin_results.html", results=results)


# ---------------------------
# Student routes
# ---------------------------


@app.route("/student/dashboard")
@login_required(role="student")
def student_dashboard():
    """Student dashboard with a quick summary and navigation."""
    db = get_db()
    exams_count = db.execute(
        "SELECT COUNT(*) FROM exams WHERE is_active = 1"
    ).fetchone()[0]
    attempts_count = db.execute(
        "SELECT COUNT(*) FROM results WHERE student_id = ?",
        (session["user_id"],),
    ).fetchone()[0]
    return render_template(
        "student_dashboard.html",
        exams_count=exams_count,
        attempts_count=attempts_count,
    )


@app.route("/student/exams")
@login_required(role="student")
def student_exams():
    """List available active exams for the student."""
    db = get_db()
    exams = db.execute(
        "SELECT * FROM exams WHERE is_active = 1 ORDER BY id DESC"
    ).fetchall()
    return render_template("student_exams.html", exams=exams)


@app.route("/student/exams/<int:exam_id>/attempt")
@login_required(role="student")
def attempt_exam(exam_id):
    """Display the exam questions and start the timer.

    The start time is stored in the session to prevent students from restarting the timer.
    """
    db = get_db()
    exam = db.execute("SELECT * FROM exams WHERE id = ? AND is_active = 1", (exam_id,)).fetchone()
    if exam is None:
        flash("Exam not found or not available.", "danger")
        return redirect(url_for("student_exams"))

    # Get or set exam start time in session (UTC)
    start_time_key = f"exam_{exam_id}_start_time"
    now = datetime.utcnow()
    start_time_str = session.get(start_time_key)

    if start_time_str is None:
        # First time starting this exam: store the start time
        session[start_time_key] = now.isoformat()
        start_time = now
    else:
        start_time = datetime.fromisoformat(start_time_str)

    # Compute remaining time in seconds based on server time
    elapsed = (now - start_time).total_seconds()
    total_seconds = exam["time_limit_minutes"] * 60
    remaining_seconds = max(0, int(total_seconds - elapsed))

    if remaining_seconds <= 0:
        flash("Time for this exam has already expired.", "warning")
        return redirect(url_for("student_exams"))

    # Fetch questions and their options
    questions = db.execute(
        "SELECT * FROM questions WHERE exam_id = ? ORDER BY id",
        (exam_id,),
    ).fetchall()

    if not questions:
        flash("This exam does not have any questions yet.", "info")
        return redirect(url_for("student_exams"))

    question_options = {}
    for q in questions:
        opts = db.execute(
            "SELECT * FROM options WHERE question_id = ? ORDER BY id",
            (q["id"],),
        ).fetchall()
        question_options[q["id"]] = opts

    return render_template(
        "student_exam_attempt.html",
        exam=exam,
        questions=questions,
        question_options=question_options,
        remaining_seconds=remaining_seconds,
    )


@app.route("/student/exams/<int:exam_id>/submit", methods=["POST"])
@login_required(role="student")
def submit_exam(exam_id):
    """Handle exam submission, auto-evaluate and store results."""
    db = get_db()
    exam = db.execute("SELECT * FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if exam is None:
        flash("Exam not found.", "danger")
        return redirect(url_for("student_exams"))

    questions = db.execute(
        "SELECT * FROM questions WHERE exam_id = ? ORDER BY id",
        (exam_id,),
    ).fetchall()

    if not questions:
        flash("This exam has no questions.", "warning")
        return redirect(url_for("student_exams"))

    # Optional: check time limit again on the server
    start_time_key = f"exam_{exam_id}_start_time"
    start_time_str = session.pop(start_time_key, None)
    if start_time_str:
        start_time = datetime.fromisoformat(start_time_str)
        elapsed = (datetime.utcnow() - start_time).total_seconds()
        if elapsed > exam["time_limit_minutes"] * 60:
            flash("Your exam was submitted after the time limit.", "warning")

    # Evaluate answers
    total_questions = len(questions)
    score = 0
    question_results = []  # (question_id, selected_option_id or None, is_correct)

    for q in questions:
        q_id = q["id"]
        selected_option_id = request.form.get(f"question_{q_id}")

        # Fetch the correct option for this question
        correct_option = db.execute(
            "SELECT id FROM options WHERE question_id = ? AND is_correct = 1",
            (q_id,),
        ).fetchone()

        is_correct = 0
        selected_option_id_int = None

        if selected_option_id:
            try:
                selected_option_id_int = int(selected_option_id)
            except ValueError:
                selected_option_id_int = None

        if correct_option is not None and selected_option_id_int is not None:
            if selected_option_id_int == correct_option["id"]:
                is_correct = 1
                score += 1

        question_results.append((q_id, selected_option_id_int, is_correct))

    # Store result and answers
    cursor = db.cursor()
    submitted_at = datetime.utcnow().isoformat()
    cursor.execute(
        "INSERT INTO results (student_id, exam_id, score, total_questions, submitted_at) VALUES (?, ?, ?, ?, ?)",
        (session["user_id"], exam_id, score, total_questions, submitted_at),
    )
    result_id = cursor.lastrowid

    for q_id, opt_id, is_correct in question_results:
        cursor.execute(
            "INSERT INTO answers (result_id, question_id, selected_option_id, is_correct) VALUES (?, ?, ?, ?)",
            (result_id, q_id, opt_id, is_correct),
        )

    db.commit()

    flash("Exam submitted successfully.", "success")
    return redirect(url_for("view_result", result_id=result_id))


@app.route("/student/results")
@login_required(role="student")
def student_results():
    """List results for the logged-in student."""
    db = get_db()
    results = db.execute(
        """
        SELECT r.id, e.title AS exam_title, r.score, r.total_questions, r.submitted_at
        FROM results r
        JOIN exams e ON r.exam_id = e.id
        WHERE r.student_id = ?
        ORDER BY r.submitted_at DESC
        """,
        (session["user_id"],),
    ).fetchall()
    return render_template("student_results.html", results=results)


@app.route("/student/results/<int:result_id>")
@login_required(role="student")
def view_result(result_id):
    """View details for a specific exam result (student perspective)."""
    db = get_db()
    result = db.execute(
        """
        SELECT r.*, e.title AS exam_title
        FROM results r
        JOIN exams e ON r.exam_id = e.id
        WHERE r.id = ? AND r.student_id = ?
        """,
        (result_id, session["user_id"]),
    ).fetchone()

    if result is None:
        flash("Result not found.", "danger")
        return redirect(url_for("student_results"))

    answers = db.execute(
        """
        SELECT q.question_text, o.option_text AS selected_option_text, a.is_correct
        FROM answers a
        JOIN questions q ON a.question_id = q.id
        LEFT JOIN options o ON a.selected_option_id = o.id
        WHERE a.result_id = ?
        ORDER BY q.id
        """,
        (result_id,),
    ).fetchall()

    return render_template("student_result.html", result=result, answers=answers)


# ---------------------------
# App entry point
# ---------------------------


if __name__ == "__main__":
    with app.app_context():
        # Initialize database and tables on first run
        init_db()
    # Start development server
    app.run(debug=True)
