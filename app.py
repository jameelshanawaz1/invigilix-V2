import os
import sqlite3
import io
from datetime import datetime
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "examination.db")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key-in-production")

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

def db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS faculty (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        department TEXT NOT NULL,
        email TEXT,
        phone TEXT
    );

    CREATE TABLE IF NOT EXISTS examinations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        subject TEXT NOT NULL,
        department TEXT,
        semester TEXT,
        exam_date TEXT NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        student_count INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS halls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        hall_name TEXT NOT NULL,
        building TEXT,
        capacity INTEGER NOT NULL
    );

    CREATE TABLE IF NOT EXISTS timetable (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        faculty_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        semester TEXT,
        day TEXT NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        FOREIGN KEY(faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS duty_allocations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_id INTEGER NOT NULL,
        faculty_id INTEGER NOT NULL,
        hall_id INTEGER NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(exam_id) REFERENCES examinations(id) ON DELETE CASCADE,
        FOREIGN KEY(faculty_id) REFERENCES faculty(id) ON DELETE CASCADE,
        FOREIGN KEY(hall_id) REFERENCES halls(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        faculty_id INTEGER NOT NULL,
        message TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        is_read INTEGER DEFAULT 0,
        FOREIGN KEY(faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
    );
    """)
    # Seed the requested demo accounts only if they don't exist.
    if conn.execute("SELECT COUNT(*) FROM faculty WHERE username='bhavitha01'").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO faculty(name,username,password,department,email,phone) VALUES(?,?,?,?,?,?)",
            ("Bhavitha", "bhavitha01", generate_password_hash("Bhavi123"), "ECE",
             "bhavitha@example.com", "")
        )
    conn.commit()
    conn.close()

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Admin login required.", "danger")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def faculty_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get("role") != "faculty":
            flash("Faculty login required.", "danger")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def parse_dt(date_str, time_str):
    return datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")

def exam_finished(exam):
    try:
        return parse_dt(exam["exam_date"], exam["end_time"]) < datetime.now()
    except Exception:
        return False

def active_duties(conn):
    rows = conn.execute("""
        SELECT d.*, e.name AS exam_name, e.subject, e.exam_date, e.start_time, e.end_time,
               f.name AS faculty_name, f.department,
               h.hall_name, h.building
        FROM duty_allocations d
        JOIN examinations e ON e.id=d.exam_id
        JOIN faculty f ON f.id=d.faculty_id
        JOIN halls h ON h.id=d.hall_id
        ORDER BY e.exam_date, e.start_time, h.hall_name
    """).fetchall()
    return [r for r in rows if not exam_finished(r)]

def completed_duties(conn):
    rows = conn.execute("""
        SELECT d.*, e.name AS exam_name, e.subject, e.exam_date, e.start_time, e.end_time,
               f.name AS faculty_name, f.department,
               h.hall_name, h.building
        FROM duty_allocations d
        JOIN examinations e ON e.id=d.exam_id
        JOIN faculty f ON f.id=d.faculty_id
        JOIN halls h ON h.id=d.hall_id
        ORDER BY e.exam_date DESC, e.end_time DESC
    """).fetchall()
    return [r for r in rows if exam_finished(r)]

def get_no_duty_faculty(conn, exam_id):
    exam = conn.execute("SELECT * FROM examinations WHERE id=?", (exam_id,)).fetchone()
    if not exam:
        return [], None
    assigned = {
        r["faculty_id"] for r in conn.execute(
            "SELECT faculty_id FROM duty_allocations WHERE exam_id=?", (exam_id,)
        ).fetchall()
    }
    faculty = conn.execute("SELECT * FROM faculty ORDER BY name").fetchall()
    return [f for f in faculty if f["id"] not in assigned], exam

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if username == "admin" and password == os.environ.get("ADMIN_PASSWORD", "admin123"):
            session.clear()
            session["role"] = "admin"
            session["username"] = "admin"
            return redirect(url_for("admin_dashboard"))
        conn = db()
        faculty = conn.execute("SELECT * FROM faculty WHERE username=?", (username,)).fetchone()
        conn.close()
        if faculty and check_password_hash(faculty["password"], password):
            session.clear()
            session["role"] = "faculty"
            session["faculty_id"] = faculty["id"]
            session["username"] = faculty["username"]
            return redirect(url_for("faculty_dashboard"))
        flash("Invalid username or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    conn = db()
    faculty_count = conn.execute("SELECT COUNT(*) FROM faculty").fetchone()[0]
    exam_count = conn.execute("SELECT COUNT(*) FROM examinations").fetchone()[0]
    hall_count = conn.execute("SELECT COUNT(*) FROM halls").fetchone()[0]
    duties = active_duties(conn)
    completed = completed_duties(conn)
    conn.close()
    return render_template("admin_dashboard.html", faculty_count=faculty_count,
                           exam_count=exam_count, hall_count=hall_count,
                           duty_count=len(duties), completed_count=len(completed))

@app.route("/faculty")
@faculty_required
def faculty_dashboard():
    conn = db()
    faculty = conn.execute("SELECT * FROM faculty WHERE id=?", (session["faculty_id"],)).fetchone()
    duties = conn.execute("""
        SELECT d.*, e.name AS exam_name, e.subject, e.exam_date, e.start_time, e.end_time,
               h.hall_name, h.building
        FROM duty_allocations d
        JOIN examinations e ON e.id=d.exam_id
        JOIN halls h ON h.id=d.hall_id
        WHERE d.faculty_id=?
        ORDER BY e.exam_date, e.start_time
    """, (session["faculty_id"],)).fetchall()
    duties = [d for d in duties if not exam_finished(d)]
    notifications = conn.execute(
        "SELECT * FROM notifications WHERE faculty_id=? ORDER BY created_at DESC LIMIT 10",
        (session["faculty_id"],)
    ).fetchall()
    conn.close()
    return render_template("faculty_dashboard.html", faculty=faculty, duties=duties,
                           notifications=notifications)

@app.route("/faculty/no-duty")
@faculty_required
def faculty_no_duty():
    conn = db()
    exams = conn.execute("""
        SELECT * FROM examinations ORDER BY exam_date, start_time
    """).fetchall()
    selected = request.args.get("exam_id", type=int)
    no_duty, exam = get_no_duty_faculty(conn, selected) if selected else ([], None)
    conn.close()
    return render_template("faculty_no_duty.html", exams=exams, selected=selected,
                           exam=exam, no_duty=no_duty)

@app.route("/faculty/no-duty/pdf")
@faculty_required
def faculty_no_duty_pdf():
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    exam_id = request.args.get("exam_id", type=int)
    conn = db()
    no_duty, exam = get_no_duty_faculty(conn, exam_id)
    conn.close()
    if not exam:
        flash("Please select an examination.", "warning")
        return redirect(url_for("faculty_no_duty"))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("INVIGILIX – Faculty Without Duty Report", styles["Title"]),
        Spacer(1, 10),
        Paragraph(f"Examination: {exam['name']} – {exam['subject']}", styles["Normal"]),
        Paragraph(f"Date: {exam['exam_date']} &nbsp;&nbsp; Time: {exam['start_time']} – {exam['end_time']}", styles["Normal"]),
        Spacer(1, 12)
    ]
    data = [["Sl.No.", "Faculty", "Department", "Username"]]
    for i, f in enumerate(no_duty, 1):
        data.append([i, f["name"], f["department"], f["username"]])
    if len(data) == 1:
        data.append(["-", "All faculty have a duty", "-", "-"])
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#263b73")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("GRID", (0,0), (-1,-1), 0.5, colors.grey),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#f4f6fa")]),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("PADDING", (0,0), (-1,-1), 7),
    ]))
    story.append(table)
    story.append(Spacer(1, 12))
    story.append(Paragraph(f"Generated: {datetime.now().strftime('%d-%m-%Y %I:%M %p')}", styles["Normal"]))
    doc.build(story)
    buf.seek(0)
    return send_file(buf, as_attachment=True,
                     download_name=f"no_duty_{exam['exam_date']}_{exam['id']}.pdf",
                     mimetype="application/pdf")

@app.route("/faculty/profile", methods=["GET", "POST"])
@faculty_required
def faculty_profile():
    conn = db()
    faculty = conn.execute("SELECT * FROM faculty WHERE id=?", (session["faculty_id"],)).fetchone()
    if request.method == "POST":
        conn.execute("""
            UPDATE faculty SET name=?, department=?, email=?, phone=? WHERE id=?
        """, (request.form["name"], request.form["department"], request.form["email"],
              request.form["phone"], session["faculty_id"]))
        conn.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("faculty_profile"))
    conn.close()
    return render_template("faculty_profile.html", faculty=faculty)

@app.route("/faculty/timetable")
@faculty_required
def faculty_timetable():
    conn = db()
    rows = conn.execute("""
        SELECT t.*, f.name AS faculty_name
        FROM timetable t JOIN faculty f ON f.id=t.faculty_id
        WHERE t.faculty_id=? ORDER BY t.day, t.start_time
    """, (session["faculty_id"],)).fetchall()
    conn.close()
    return render_template("faculty_timetable.html", rows=rows)

@app.route("/faculty/history")
@faculty_required
def faculty_history():
    conn = db()
    rows = conn.execute("""
        SELECT d.*, e.name AS exam_name, e.subject, e.exam_date, e.start_time, e.end_time,
               h.hall_name, h.building
        FROM duty_allocations d
        JOIN examinations e ON e.id=d.exam_id
        JOIN halls h ON h.id=d.hall_id
        WHERE d.faculty_id=?
        ORDER BY e.exam_date DESC, e.end_time DESC
    """, (session["faculty_id"],)).fetchall()
    rows = [r for r in rows if exam_finished(r)]
    conn.close()
    return render_template("faculty_history.html", rows=rows)

@app.route("/admin/faculty", methods=["GET", "POST"])
@admin_required
def faculty_management():
    conn = db()
    if request.method == "POST":
        try:
            conn.execute("""
                INSERT INTO faculty(name,username,password,department,email,phone)
                VALUES(?,?,?,?,?,?)
            """, (request.form["name"], request.form["username"],
                  generate_password_hash(request.form["password"]),
                  request.form["department"], request.form["email"], request.form["phone"]))
            conn.commit()
            flash("Faculty added.", "success")
        except sqlite3.IntegrityError:
            flash("Username already exists.", "danger")
    rows = conn.execute("SELECT * FROM faculty ORDER BY name").fetchall()
    conn.close()
    return render_template("faculty_management.html", faculty=rows)

@app.route("/admin/faculty/delete/<int:fid>", methods=["POST"])
@admin_required
def delete_faculty(fid):
    conn = db()
    conn.execute("DELETE FROM faculty WHERE id=?", (fid,))
    conn.commit()
    conn.close()
    flash("Faculty deleted.", "success")
    return redirect(url_for("faculty_management"))

@app.route("/admin/exams", methods=["GET", "POST"])
@admin_required
def examination_management():
    conn = db()
    if request.method == "POST":
        conn.execute("""
            INSERT INTO examinations(name,subject,department,semester,exam_date,start_time,end_time,student_count)
            VALUES(?,?,?,?,?,?,?,?)
        """, (request.form["name"], request.form["subject"], request.form["department"],
              request.form["semester"], request.form["exam_date"], request.form["start_time"],
              request.form["end_time"], request.form.get("student_count", 0)))
        conn.commit()
        flash("Examination added.", "success")
    exams = conn.execute("SELECT * FROM examinations ORDER BY exam_date,start_time").fetchall()
    conn.close()
    return render_template("examination_management.html", exams=exams)

@app.route("/admin/exams/delete/<int:eid>", methods=["POST"])
@admin_required
def delete_exam(eid):
    conn = db()
    conn.execute("DELETE FROM examinations WHERE id=?", (eid,))
    conn.commit()
    conn.close()
    flash("Examination deleted.", "success")
    return redirect(url_for("examination_management"))

@app.route("/admin/halls", methods=["GET", "POST"])
@admin_required
def hall_management():
    conn = db()
    if request.method == "POST":
        conn.execute("INSERT INTO halls(hall_name,building,capacity) VALUES(?,?,?)",
                     (request.form["hall_name"], request.form["building"], request.form["capacity"]))
        conn.commit()
        flash("Hall added.", "success")
    halls = conn.execute("SELECT * FROM halls ORDER BY building,hall_name").fetchall()
    conn.close()
    return render_template("hall_management.html", halls=halls)

@app.route("/admin/halls/delete/<int:hid>", methods=["POST"])
@admin_required
def delete_hall(hid):
    conn = db()
    conn.execute("DELETE FROM halls WHERE id=?", (hid,))
    conn.commit()
    conn.close()
    flash("Hall deleted.", "success")
    return redirect(url_for("hall_management"))

@app.route("/admin/timetable", methods=["GET", "POST"])
@admin_required
def timetable_management():
    conn = db()
    if request.method == "POST":
        faculty_id = int(request.form["faculty_id"])
        day = request.form["day"]
        start = request.form["start_time"]
        end = request.form["end_time"]
        conflict = conn.execute("""
            SELECT 1 FROM timetable
            WHERE faculty_id=? AND day=? AND NOT (end_time<=? OR start_time>=?)
        """, (faculty_id, day, start, end)).fetchone()
        if conflict:
            flash("Timetable clash: overlapping entry already exists for this faculty.", "danger")
        else:
            conn.execute("""
                INSERT INTO timetable(faculty_id,subject,semester,day,start_time,end_time)
                VALUES(?,?,?,?,?,?)
            """, (faculty_id, request.form["subject"], request.form["semester"],
                  day, start, end))
            conn.commit()
            flash("Timetable entry added.", "success")
    faculty = conn.execute("SELECT * FROM faculty ORDER BY name").fetchall()
    rows = conn.execute("""
        SELECT t.*, f.name AS faculty_name FROM timetable t
        JOIN faculty f ON f.id=t.faculty_id
        ORDER BY t.day,t.start_time,f.name
    """).fetchall()
    conn.close()
    return render_template("timetable_management.html", faculty=faculty, rows=rows, days=DAYS)

@app.route("/admin/timetable/delete/<int:tid>", methods=["POST"])
@admin_required
def delete_timetable(tid):
    conn = db()
    conn.execute("DELETE FROM timetable WHERE id=?", (tid,))
    conn.commit()
    conn.close()
    return redirect(url_for("timetable_management"))

def allocation_conflicts(conn, exam_id, faculty_id, hall_id, ignore_duty_id=None):
    exam = conn.execute("SELECT * FROM examinations WHERE id=?", (exam_id,)).fetchone()
    errors = []
    if not exam:
        return ["Examination not found."]
    if parse_dt(exam["exam_date"], exam["end_time"]) <= parse_dt(exam["exam_date"], exam["start_time"]):
        errors.append("Exam end time must be after start time.")

    sql = """
        SELECT d.id, e.name, e.exam_date, e.start_time, e.end_time
        FROM duty_allocations d JOIN examinations e ON e.id=d.exam_id
        WHERE d.faculty_id=? AND e.exam_date=?
          AND NOT (e.end_time<=? OR e.start_time>=?)
    """
    params = [faculty_id, exam["exam_date"], exam["start_time"], exam["end_time"]]
    if ignore_duty_id:
        sql += " AND d.id<>?"
        params.append(ignore_duty_id)
    if conn.execute(sql, params).fetchone():
        errors.append("Faculty already has another duty during this time.")

    sql2 = """
        SELECT d.id, e.name FROM duty_allocations d JOIN examinations e ON e.id=d.exam_id
        WHERE d.hall_id=? AND e.exam_date=?
          AND NOT (e.end_time<=? OR e.start_time>=?)
    """
    params2 = [hall_id, exam["exam_date"], exam["start_time"], exam["end_time"]]
    if ignore_duty_id:
        sql2 += " AND d.id<>?"
        params2.append(ignore_duty_id)
    if conn.execute(sql2, params2).fetchone():
        errors.append("Hall is already booked during this time.")

    day = datetime.strptime(exam["exam_date"], "%Y-%m-%d").strftime("%A")
    tt = conn.execute("""
        SELECT 1 FROM timetable
        WHERE faculty_id=? AND day=?
          AND NOT (end_time<=? OR start_time>=?)
    """, (faculty_id, day, exam["start_time"], exam["end_time"])).fetchone()
    if tt:
        errors.append("Faculty timetable clashes with this examination.")

    hall = conn.execute("SELECT capacity FROM halls WHERE id=?", (hall_id,)).fetchone()
    if hall and int(exam["student_count"] or 0) > int(hall["capacity"]):
        errors.append("Selected hall capacity is less than the student count.")
    return errors

@app.route("/admin/duties", methods=["GET", "POST"])
@admin_required
def duty_allocation():
    conn = db()
    if request.method == "POST":
        exam_id = int(request.form["exam_id"])
        faculty_id = int(request.form["faculty_id"])
        hall_id = int(request.form["hall_id"])
        errors = allocation_conflicts(conn, exam_id, faculty_id, hall_id)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            conn.execute("INSERT INTO duty_allocations(exam_id,faculty_id,hall_id) VALUES(?,?,?)",
                         (exam_id, faculty_id, hall_id))
            exam = conn.execute("SELECT name,subject,exam_date,start_time FROM examinations WHERE id=?",
                                (exam_id,)).fetchone()
            conn.execute("""
                INSERT INTO notifications(faculty_id,message) VALUES(?,?)
            """, (faculty_id,
                  f"Duty assigned: {exam['name']} / {exam['subject']} on {exam['exam_date']} at {exam['start_time']}."))
            conn.commit()
            flash("Duty allocated successfully.", "success")

    exams = conn.execute("SELECT * FROM examinations ORDER BY exam_date,start_time").fetchall()
    faculty = conn.execute("SELECT * FROM faculty ORDER BY name").fetchall()
    halls = conn.execute("SELECT * FROM halls ORDER BY hall_name").fetchall()
    duties = active_duties(conn)
    completed = completed_duties(conn)
    conn.close()
    return render_template("duty_allocation.html", exams=exams, faculty=faculty, halls=halls,
                           duties=duties, completed=completed)

@app.route("/admin/duties/edit/<int:did>", methods=["GET", "POST"])
@admin_required
def edit_duty(did):
    conn = db()
    duty = conn.execute("SELECT * FROM duty_allocations WHERE id=?", (did,)).fetchone()
    if not duty:
        conn.close()
        flash("Duty not found.", "danger")
        return redirect(url_for("duty_allocation"))
    if request.method == "POST":
        exam_id = int(request.form["exam_id"])
        faculty_id = int(request.form["faculty_id"])
        hall_id = int(request.form["hall_id"])
        errors = allocation_conflicts(conn, exam_id, faculty_id, hall_id, ignore_duty_id=did)
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            conn.execute("""
                UPDATE duty_allocations SET exam_id=?, faculty_id=?, hall_id=? WHERE id=?
            """, (exam_id, faculty_id, hall_id, did))
            conn.commit()
            flash("Duty updated successfully.", "success")
            conn.close()
            return redirect(url_for("duty_allocation"))
    exams = conn.execute("SELECT * FROM examinations ORDER BY exam_date,start_time").fetchall()
    faculty = conn.execute("SELECT * FROM faculty ORDER BY name").fetchall()
    halls = conn.execute("SELECT * FROM halls ORDER BY hall_name").fetchall()
    conn.close()
    return render_template("duty_edit.html", duty=duty, exams=exams, faculty=faculty, halls=halls)

@app.route("/admin/duties/delete/<int:did>", methods=["POST"])
@admin_required
def delete_duty(did):
    conn = db()
    conn.execute("DELETE FROM duty_allocations WHERE id=?", (did,))
    conn.commit()
    conn.close()
    flash("Duty deleted.", "success")
    return redirect(url_for("duty_allocation"))

@app.route("/admin/availability")
@admin_required
def admin_availability():
    conn = db()
    exams = conn.execute("SELECT * FROM examinations ORDER BY exam_date,start_time").fetchall()
    selected = request.args.get("exam_id", type=int)
    no_duty, exam = get_no_duty_faculty(conn, selected) if selected else ([], None)
    conn.close()
    return render_template("availability.html", exams=exams, selected=selected,
                           exam=exam, no_duty=no_duty)

@app.route("/admin/availability/pdf")
@admin_required
def admin_availability_pdf():
    # Same PDF generator as the faculty report, but available to admin.
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    exam_id = request.args.get("exam_id", type=int)
    conn = db()
    no_duty, exam = get_no_duty_faculty(conn, exam_id)
    conn.close()
    if not exam:
        flash("Please select an examination.", "warning")
        return redirect(url_for("admin_availability"))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("INVIGILIX – Faculty Without Duty Report", styles["Title"]),
        Spacer(1, 10),
        Paragraph(f"Examination: {exam['name']} – {exam['subject']}", styles["Normal"]),
        Paragraph(f"Date: {exam['exam_date']} &nbsp;&nbsp; Time: {exam['start_time']} – {exam['end_time']}", styles["Normal"]),
        Spacer(1, 12)
    ]
    data = [["Sl.No.", "Faculty", "Department", "Username"]]
    for i, f in enumerate(no_duty, 1):
        data.append([i, f["name"], f["department"], f["username"]])
    if len(data) == 1:
        data.append(["-", "All faculty have a duty", "-", "-"])
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#263b73")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("GRID", (0,0), (-1,-1), 0.5, colors.grey),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("PADDING", (0,0), (-1,-1), 7),
    ]))
    story.append(table)
    story.append(Spacer(1, 12))
    story.append(Paragraph(f"Generated: {datetime.now().strftime('%d-%m-%Y %I:%M %p')}", styles["Normal"]))
    doc.build(story)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"no_duty_{exam['exam_date']}.pdf",
                     mimetype="application/pdf")

@app.route("/admin/reports")
@admin_required
def reports():
    conn = db()
    duties = active_duties(conn)
    completed = completed_duties(conn)
    conn.close()
    return render_template("reports.html", duties=duties, completed=completed)

@app.route("/admin/conflicts")
@admin_required
def conflicts():
    conn = db()
    rows = []
    duties = conn.execute("""
        SELECT d.*, e.name AS exam_name, e.exam_date, e.start_time, e.end_time,
               f.name AS faculty_name, h.hall_name
        FROM duty_allocations d
        JOIN examinations e ON e.id=d.exam_id
        JOIN faculty f ON f.id=d.faculty_id
        JOIN halls h ON h.id=d.hall_id
        ORDER BY e.exam_date,e.start_time
    """).fetchall()
    # Detect conflicts in the current data without modifying it.
    for i, a in enumerate(duties):
        for b in duties[i+1:]:
            if a["exam_date"] != b["exam_date"]:
                continue
            overlap = not (a["end_time"] <= b["start_time"] or a["start_time"] >= b["end_time"])
            if overlap and a["faculty_id"] == b["faculty_id"]:
                rows.append(("Faculty double booking", a, b))
            if overlap and a["hall_id"] == b["hall_id"]:
                rows.append(("Hall double booking", a, b))
    conn.close()
    return render_template("conflicts.html", conflicts=rows)

@app.route("/admin/duties/completed")
@admin_required
def completed_duties_page():
    conn = db()
    rows = completed_duties(conn)
    conn.close()
    return render_template("completed_duties.html", duties=rows)

@app.route("/admin/api/availability/<int:exam_id>")
@admin_required
def availability_api(exam_id):
    conn = db()
    no_duty, exam = get_no_duty_faculty(conn, exam_id)
    conn.close()
    return jsonify({
        "exam": dict(exam) if exam else None,
        "faculty_without_duty": [dict(f) for f in no_duty]
    })

if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
