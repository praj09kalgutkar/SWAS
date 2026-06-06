# main.py (UPDATED)
from asyncio import tasks
import sys
import os
from calendar import monthrange
import random
import smtplib
from email.mime.text import MIMEText
import json
from datetime import datetime, timezone, timedelta
import imaplib
import email
from email.header import decode_header
import re

import requests
otp_store = {}

from resume_parser.resume_parser import parse_resume

from flask import Flask, render_template, request, redirect, url_for, jsonify, session, flash, send_from_directory
from werkzeug.utils import secure_filename
from jinja2 import Environment
from db import (
    employees_collection,
    tasks_collection,
    attendance_collection,
    resume_collection,
    activity_collection
)
from bson import ObjectId

# ========================================
# ✅ OFFICE NETWORK CHECK (ADD HERE)
# ========================================
OFFICE_IP_PREFIXES = ["192.168.", "10.0.", "127.0.0.1"]

def is_office_network(ip):
    return any(ip.startswith(prefix) for prefix in OFFICE_IP_PREFIXES)



# Attempt to import resume_parser and sklearn components, handle gracefully if not present
try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False
    print("Warning: scikit-learn not installed. AI matching disabled.")
    SKLEARN_AVAILABLE = False
    class TfidfVectorizer: # Mock class
        def fit_transform(self, *args, **kwargs): return [], "" 
        def transform(self, *args, **kwargs): return []
    def cosine_similarity(*args, **kwargs): return []
    def extract_name_from_resume(*args, **kwargs): return "N/A"
    def extract_skills_from_resume(*args, **kwargs): return []


# --- App Initialization ---
app = Flask(
    __name__,
    template_folder="templates",
    static_folder="static" 
)
app.secret_key = os.environ.get("SECRET_KEY", "dev_secret")
UPLOAD_FOLDER = os.path.join("static", "uploads")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# --- Custom Jinja2 Filters ---
def datetimeformat(value, format='%Y-%m-%d %H:%M'):
    if isinstance(value, str):
        try:
            dt_object = datetime.fromisoformat(value)
        except ValueError:
            try:
                dt_object = datetime.strptime(value, '%Y-%m-%d %H:%M:%S.%f%z')
            except ValueError:
                try:
                    dt_object = datetime.strptime(value, '%Y-%m-%d %H:%M:%S%z')
                except ValueError:
                    try:
                        dt_object = datetime.strptime(value, '%Y-%m-%d')
                    except ValueError:
                        return value
    elif isinstance(value, datetime):
        dt_object = value
    else:
        return value

    return dt_object.strftime(format)

app.jinja_env.filters['datetimeformat'] = datetimeformat


# --- Email Configuration ---
ADMIN_EMAIL = "prajaktakalgutkar828@gmail.com"
ADMIN_EMAIL_PASSWORD = "cdeuyilduerbdohf"

EMPLOYEES_FILE = 'employees.json'
TASKS_FILE = 'tasks.json'
ACTIVITY_FILE = 'recent_activity.json'
MESSAGES_FILE = 'messages.json'
UPLOAD_FOLDER = 'uploads'
SKILLS_FILE = 'skills.txt'
ATTENDANCE_FILE = 'attendance.json'


ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'pdf', 'doc', 'docx'}

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def generate_otp():
    return str(random.randint(100000, 999999))

# --- File Initialization ---
def init_json_file(file_path, default_data):
    if not os.path.exists(file_path):
        with open(file_path, 'w') as f:
            json.dump(default_data, f, indent=4)
# ✅ NOW PLACE IT HERE
WFH_FILE = "wfh_requests.json"
init_json_file(WFH_FILE, [])

init_json_file(EMPLOYEES_FILE, {"employees": []})
init_json_file(TASKS_FILE, [])
init_json_file(ACTIVITY_FILE, [])
init_json_file(MESSAGES_FILE, {'projects': [], 'reviews': [], 'announcements': []})
init_json_file(ATTENDANCE_FILE, {})

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

admins = {
    "admin@example.com": "password"
}

# --- Robust Helper Functions ---
def load_json_file(file_path, default_data):
    try:
        with open(file_path, 'r') as f:
            data = json.load(f)
            if not isinstance(data, type(default_data)):
                return default_data
            if isinstance(default_data, dict) and isinstance(data, dict):
                for key in default_data:
                    if key not in data:
                        data[key] = default_data[key]
                return data
            return data
    except (FileNotFoundError, json.JSONDecodeError):
        return default_data
    
import smtplib
from email.mime.text import MIMEText

def send_otp_email(to_email, otp):
    try:
        sender = ADMIN_EMAIL
        password = ADMIN_EMAIL_PASSWORD

        msg = MIMEText(f"Your login OTP is: {otp}")
        msg['Subject'] = "SWAS Login OTP"
        msg['From'] = sender
        msg['To'] = to_email

        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(sender, password)
        server.send_message(msg)
        server.quit()

        return True
    except Exception as e:
        print("Email error:", e)
        return False

def save_json_file(file_path, data):
    with open(file_path, 'w') as f:
        json.dump(data, f, indent=4)
        
def get_employee_name(emp_id):
    try:
        emp = employees_collection.find_one({"_id": ObjectId(emp_id)})
        return emp.get("name", "Unknown") if emp else "Unknown"
    except:
        return "Unknown"
        

def load_skills(file_path):
    try:
        with open(file_path, 'r') as f:
            return [line.strip().lower() for line in f if line.strip()]
    except FileNotFoundError:
        return []

def record_activity(activity_type, **kwargs):
    activities = load_json_file(ACTIVITY_FILE, [])
    activity = {
        "type": activity_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **kwargs
    }
    activities.insert(0, activity)
    save_json_file(ACTIVITY_FILE, activities)

def record_message(name, email, message):
    data = load_json_file(MESSAGES_FILE, {'projects': [], 'reviews': [], 'announcements': []})
    project_ids = [p.get('id', 0) for p in data.get('projects', [])]
    new_id = max(project_ids + [0]) + 1
    new_project = {
        "id": new_id,
        "name": name,
        "email": email,
        "description": message,
        "technology": "",
        "deadline": "",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    data.setdefault('projects', []).insert(0, new_project)
    save_json_file(MESSAGES_FILE, data)
    
def calculate_task_progress(task):
    slots = task.get("upload_slots", [])
    total_slots = len(slots)

    if total_slots == 0:
        return 0

    # slot weight (100%, 50%, 33.3%, 25%)
    weight = 100 / total_slots  

    progress = 0
    for s in slots:
        if s.get("review_status") == "correct":
            progress += weight

    return round(progress)


def create_review_notification(task, slot_index, review_status, comment):
    """Append a review notification to messages.json under 'reviews' to notify employee."""
    messages = load_json_file(MESSAGES_FILE, {'projects': [], 'reviews': [], 'announcements': []})
    review_notice = {
        "task_id": task.get('id'),
        "task_name": task.get('name'),
        "assigned_to": task.get('assigned_to'),
        "slot_index": slot_index,
        "review_status": review_status,
        "comment": comment or "",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    messages.setdefault('reviews', []).insert(0, review_notice)
    save_json_file(MESSAGES_FILE, messages)
    
def extract_text_from_file(filepath):

    text = ""

    if not filepath or not os.path.exists(filepath):
        return ""

    filepath_lower = filepath.lower()

    try:

        # PDF FILES
        if filepath_lower.endswith(".pdf"):

            import pdfplumber

            with pdfplumber.open(filepath) as pdf:

                for page in pdf.pages:

                    page_text = page.extract_text()

                    if page_text:
                        text += page_text + "\n"

        # DOCX FILES
        elif filepath_lower.endswith(".docx"):

            import docx

            doc = docx.Document(filepath)

            for para in doc.paragraphs:
                text += para.text + "\n"

    except Exception as e:
        print("File read error:", e)

    return text.lower()


def is_employee_available(emp_id, tasks):
    """
    Returns True if employee has NO incomplete tasks.
    """
    for t in tasks:
        if str(t.get("assigned_to_id")) == str(emp_id):
            if t.get("progress", 0) < 100:
                return False  # Employee still working
    return True  # All tasks completed → Available

def extract_text_from_docx(filepath):
    text = ""
    try:
        import docx
        doc = docx.Document(filepath)
        for para in doc.paragraphs:
            text += para.text + "\n"
    except Exception as e:
        print("DOCX read error:", e)
    return text.lower()


def extract_skills(text):
    skills_db = [
        "python", "java", "html", "css",
        "flask", "mongodb", "sql"
    ]

    found = []
    text = text.lower()

    for skill in skills_db:
        if skill in text:
            found.append(skill)

    return found

# --- Flask Routes ---

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/get-started")
def get_started():
    return render_template("get_started.html")

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/settings")
def settings():
    return render_template("settings.html") 

@app.route("/debug/task-ids")
def debug_task_ids():
    tasks = load_json_file(TASKS_FILE, [])
    return jsonify([t.get("id") for t in tasks])


@app.route("/contact", methods=['GET', 'POST'])
def contact():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        message = request.form['message']
        record_message(name, email, message)
        flash('Your message has been sent successfully!', 'success')
        return redirect(url_for('contact'))
    return render_template("contact.html")


@app.route("/admin/login", methods=["GET","POST"])
def admin_login():

    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"] 

        if username == "admin@example.com" and password == "admin123":
            session["user_type"] = "admin"
            return redirect(url_for("admin_dashboard"))
        else:
            return render_template("admin_login.html", error="Invalid credentials")

    return render_template("admin_login.html")

@app.route("/admin/messages", methods=["GET", "POST"])
def messages():

    if session.get('user_type') != 'admin':
        return redirect(url_for('admin_login'))

    messages_data = load_json_file(
        MESSAGES_FILE,
        {
            "projects": [],
            "reviews": [],
            "announcements": []
        }
    )

    if request.method == "POST":

        print("POST RECEIVED")
        print(request.form)

        review = request.form.get("review")
        announcement = request.form.get("announcement")

        if review:
            messages_data["reviews"].append(review)

        if announcement:
            messages_data["announcements"].append(announcement)

        save_json_file(MESSAGES_FILE, messages_data)

        return redirect(url_for("messages"))

    return render_template(
        "messages.html",
        messages=messages_data
    )

@app.route("/add_project", methods=["POST"])
def add_project():

    if session.get('user_type') != 'admin':
        return redirect(url_for('admin_login'))

    project = request.form.get("project")

    messages_data = load_json_file(
        MESSAGES_FILE,
        {'projects': [], 'reviews': [], 'announcements': []}
    )

    messages_data["projects"].append(project)

    save_json_file(MESSAGES_FILE, messages_data)

    return redirect(url_for('messages'))


@app.route("/add_review", methods=["POST"])
def add_review():

    if session.get('user_type') != 'admin':
        return redirect(url_for('admin_login'))

    review = request.form.get("review")

    messages_data = load_json_file(
        MESSAGES_FILE,
        {'projects': [], 'reviews': [], 'announcements': []}
    )

    messages_data["reviews"].append(review)

    save_json_file(MESSAGES_FILE, messages_data)

    return redirect(url_for('messages'))

@app.route("/admin/add-announcement", methods=["POST"])
def add_announcement():

    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    announcements = load_json_file("announcements.json", [])

    new_announcement = {
        "message": request.form.get("message"),
        "date": datetime.now().strftime("%Y-%m-%d %H:%M")
    }

    announcements.append(new_announcement)

    save_json_file("announcements.json", announcements)

    flash("Announcement Added Successfully!", "success")

    return redirect(url_for("messages"))

@app.route("/admin/assign-task", methods=["GET", "POST"])
def assign_task():
    if session.get('user_type') != 'admin':
        return redirect(url_for('admin_login'))

    # ---------------------------------------------
    # PREFILL DATA
    # ---------------------------------------------
    prefill = {
        "name": request.args.get("name", "").strip(),
        "deadline": request.args.get("deadline", "").strip(),
        "description": request.args.get("desc", "").strip(),
        "skills": request.args.get("skills", "").strip()
    }

    if prefill["skills"]:
        prefill["skills_list"] = [
            s.strip().lower() for s in prefill["skills"].split(",") if s.strip()
        ]
    else:
        prefill["skills_list"] = []

    # ---------------------------------------------
    # POST → SAVE TASK
    # ---------------------------------------------
    if request.method == "POST":

        task_name = request.form.get("task_name", "").strip()
        deadline = request.form.get("deadline_str", "").strip()
        task_description = request.form.get("task_description", "").strip()

        raw_skills = request.form.get("required_skills_str", "").strip()
        required_skills = [s.strip().lower() for s in raw_skills.split(",") if s.strip()]

        assigned_to_id = request.form.get("assigned_to_employee_id", "").strip()

        # ✅ FIX: get real employee data
        employee_email = ""
        employee_id_str = ""

        if assigned_to_id:
            try:
                emp = employees_collection.find_one({"_id": ObjectId(assigned_to_id)})
                if emp:
                    employee_email = emp.get("email", "").lower()
                    employee_id_str = str(emp["_id"])
            except:
                pass

        # ---------------------------------------------
        # SAVE TASK
        # ---------------------------------------------
        tasks = load_json_file(TASKS_FILE, [])
        new_id = max([t.get("id", 0) for t in tasks], default=0) + 1

        new_task = {
            "id": new_id,
            "name": task_name,
            "description": task_description,
            "deadline": deadline,
            "skills": required_skills,

            # ✅ CORRECT
            "assigned_to": employee_email,
            "assigned_to_id": employee_id_str,

            "status": "Pending",
            "created_at": datetime.now(timezone.utc).isoformat()
        }

        tasks.append(new_task)
        save_json_file(TASKS_FILE, tasks)

        flash("Task assigned successfully!", "success")
        return redirect(url_for("assign_task"))

    # ---------------------------------------------
    # LOAD DATA
    # ---------------------------------------------
    available_skills = load_skills(SKILLS_FILE)
    employees = list(employees_collection.find())  # 🔥 REQUIRED

    return render_template(
        "assign_task.html",
        task_details=prefill,
        available_skills=available_skills,
        employees=employees   # 🔥 IMPORTANT
    )

@app.route("/logout")
def logout():

    if session.get("user_type") == "employee":

        emp_id = session.get("employee_id")
        today = datetime.now().strftime("%Y-%m-%d")
        current_time = datetime.now().strftime("%H:%M:%S")

        all_attendance = load_json_file(ATTENDANCE_FILE, {})

        if today in all_attendance:

            if emp_id in all_attendance[today]:

                all_attendance[today][emp_id]["check_out"] = current_time

                save_json_file(ATTENDANCE_FILE, all_attendance)

    session.clear()

    return redirect(url_for("employee_login"))


@app.route("/admin/dashboard")
def admin_dashboard():

    # =========================
    # ADMIN LOGIN CHECK
    # =========================
    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    # =========================
    # TOTAL EMPLOYEES
    # =========================
    total_employees = employees_collection.count_documents({})

    # =========================
    # TOTAL RESUMES PROCESSED
    # =========================
    total_resumes = employees_collection.count_documents({
        "resume_filename": {
            "$exists": True,
            "$ne": ""
        }
    })

    # =========================
    # ATTENDANCE %
    # =========================
    total_attendance = attendance_collection.count_documents({})

    if total_employees > 0:
        attendance_rate = int(
            (total_attendance / total_employees) * 100
        )
    else:
        attendance_rate = 0

    # =========================
    # TASK COUNTS
    # =========================
    total_tasks = tasks_collection.count_documents({})

    completed_tasks = tasks_collection.count_documents({
        "status": "Completed"
    })

    pending_tasks = tasks_collection.count_documents({
        "status": "Pending"
    })

    # =========================
    # PRODUCTIVITY RATE
    # =========================
    if total_tasks > 0:
        productivity_rate = int(
            (completed_tasks / total_tasks) * 100
        )
    else:
        productivity_rate = 0

    # =========================
    # RECENT ACTIVITY
    # =========================
    recent_activity = list(
        activity_collection.find()
        .sort("timestamp", -1)
        .limit(5)
    )

    # =========================
    # CHART DATA
    # =========================
    chart_labels = [
        "Completed",
        "Pending",
        "Employees"
    ]

    chart_data = [
        completed_tasks,
        pending_tasks,
        total_employees
    ]

    # =========================
    # RENDER DASHBOARD
    # =========================
    return render_template(
        "admin_dashboard.html",

        total_employees=total_employees,
        total_resumes=total_resumes,
        attendance_rate=attendance_rate,
        productivity_rate=productivity_rate,

        recent_activity=recent_activity,

        chart_labels=chart_labels,
        chart_data=chart_data
    )
# ✅ TEMPORARY ROUTE (place it below)
@app.route("/test-data")
def insert_test_data():

    activity_collection.insert_one({
        "type": "System",
        "message": "Dashboard started",
        "time": "2026-05-04 23:15"
    })

    resume_collection.insert_one({
        "employee_id": "emp001",
        "file": "resume.pdf"
    })

    return "Test data inserted!"

@app.route("/check-data")
def check_data():
    return {
        "employees": employees_collection.count_documents({}),
        "resumes": resume_collection.count_documents({}),
        "activities": activity_collection.count_documents({})
    }

@app.route("/add-test")
def add_test():

    employees_collection.insert_one({
        "name": "Test User",
        "email": "test@gmail.com"
    })

    activity_collection.insert_one({
        "type": "Login",
        "message": "Admin logged in",
        "time": "2026-05-05 00:10"
    })

    resume_collection.insert_one({
        "employee_id": "emp001",
        "file": "resume.pdf"
    })

    return "Data added!"

@app.route("/admin/processed-resumes")
def processed_resumes():

    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    # Get employees who uploaded resumes
    resumes = list(
        employees_collection.find({
            "resume_filename": {"$exists": True}
        })
    )

    total_resumes = len(resumes)

    return render_template(
        "processed_resumes.html",
        resumes=resumes,
        total_resumes=total_resumes
    )
@app.route("/admin/add-employee", methods=["GET","POST"])
def add_employee():

    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    if request.method == "POST":

        # -----------------------------
        # GET FORM DATA (SAFE)
        # -----------------------------
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        role = request.form.get("role", "").strip()
        phone = request.form.get("phone", "").strip()

        # -----------------------------
        # VALIDATION
        # -----------------------------
        if not name or not email or not phone:
            flash("Name, Email and Phone are required!", "danger")
            return redirect(url_for("add_employee"))

        # -----------------------------
        # DUPLICATE CHECK
        # -----------------------------
        existing = employees_collection.find_one({
            "$or": [
                {"email": email},
                {"phone": phone}
            ]
        })

        if existing:
            flash("Employee with this Email or Phone already exists!", "danger")
            return redirect(url_for("add_employee"))

        # -----------------------------
        # ✅ RESUME UPLOAD (NEW PART)
        # -----------------------------
        file = request.files.get("resume")

        resume_filename = None
        resume_path = None

        if file and file.filename != "":
            if allowed_file(file.filename):

                filename = secure_filename(file.filename)

                os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
                filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)

                file.save(filepath)

                resume_filename = filename
                resume_path = f"uploads/{filename}"

            else:
                flash("Invalid file type!", "danger")
                return redirect(url_for("add_employee"))

        # -----------------------------
        # CREATE EMPLOYEE (UPDATED)
        # -----------------------------
        new_employee = {
            "name": name,
            "email": email,
            "phone": phone,
            "role": role,
            "resume_filename": resume_filename,   # ✅ added
            "resume_path": resume_path,           # ✅ added
            "created_at": datetime.utcnow(),
            "status": "active"
        }

        employees_collection.insert_one(new_employee)

        flash("✅ Employee added successfully!", "success")
        return redirect(url_for("employee_list"))

    return render_template("add_employee.html")

@app.route("/admin/analytics")
def admin_analytics():

    tasks = load_json_file(TASKS_FILE, [])

    completed = sum(
        1 for t in tasks
        if t["status"] == "Completed"
    )

    pending = sum(
        1 for t in tasks
        if t["status"] == "Pending"
    )

    progress = sum(
        1 for t in tasks
        if t["status"] == "In Progress"
    )

    total_tasks = len(tasks)

    # ✅ Completion Rate
    if total_tasks > 0:
        completion_rate = (
            completed / total_tasks
        ) * 100
    else:
        completion_rate = 0

    # ✅ Priority Count
    high_priority = sum(
        1 for t in tasks
        if t.get("priority") == "High"
    )

    medium_priority = sum(
        1 for t in tasks
        if t.get("priority") == "Medium"
    )

    low_priority = sum(
        1 for t in tasks
        if t.get("priority") == "Low"
    )

    return render_template(
        "admin_analytics.html",

        completed=completed,
        pending=pending,
        progress=progress,

        completion_rate=completion_rate,

        high_priority=high_priority,
        medium_priority=medium_priority,
        low_priority=low_priority
    )


@app.route("/api/recent-activity")
def api_recent_activity():
    activities = load_json_file(ACTIVITY_FILE, [])
    return jsonify(activities)

@app.route("/api/employee-count")
def api_employee_count():
    employee_data = load_json_file(EMPLOYEES_FILE, {"employees": []})
    employees = employee_data.get("employees", [])
    return jsonify({"employee_count": len(employees)})



@app.route("/api/employees")
def api_employees():

    employees = list(
        employees_collection.find({}, {
            "name": 1,
            "skills": 1,
            "resume_path": 1
        })
    )

    result = []

    for emp in employees:
        result.append({
            "id": str(emp["_id"]),
            "name": emp.get("name", "N/A"),
            "skills": emp.get("skills", []),
            "resume_path": emp.get("resume_path", "")
        })

    return jsonify(result) 

from bson.objectid import ObjectId

from bson.objectid import ObjectId

@app.route("/delete-employee/<id>", methods=["POST"])
def delete_employee(id):

    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    employees_collection.delete_one({"_id": ObjectId(id)})

    flash("Employee deleted successfully!", "success")
    return redirect(url_for("employee_list"))

from flask import render_template, session, redirect, url_for
from db import employees_collection

@app.route("/admin/employees")
def employee_list():

    # Check admin login
    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    # Fetch employees from MongoDB
    employees = list(employees_collection.find())

    # Convert ObjectId to string
    for emp in employees:
        emp["_id"] = str(emp["_id"])

    return render_template(
        "employee_list.html",
        employees=employees
    )

##########################################################################################3

from bson import ObjectId
from db import employees_collection

@app.route("/api/employees_mongo")
def api_employees_mongo():

    employees = list(employees_collection.find())

    for emp in employees:
        emp["_id"] = str(emp["_id"])

    return jsonify(employees)
@app.route("/api/delete-employee-mongo/<emp_id>", methods=["DELETE"])
def delete_employee_mongo(emp_id):
    try:
        employee = employees_collection.find_one({"_id": ObjectId(emp_id)})
        if not employee:
            return jsonify({"error": "Employee not found"}), 404

        # ✅ FIXED FILE DELETE
        filepath = employee.get("resume_path")

        if filepath:
            full_path = os.path.join("static", filepath)
            if os.path.exists(full_path):
                os.remove(full_path)

        # delete from DB
        employees_collection.delete_one({"_id": ObjectId(emp_id)})

        return jsonify({"success": True})

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/admin/upload-resume", methods=["GET","POST"])
def upload_resume():

    if session.get('user_type') != 'admin':
        return redirect(url_for('admin_login'))

    employee_id = request.form.get("employee_id")

    if not employee_id:
        flash("Please select employee!", "danger")
        return redirect(url_for("employee_list"))

    file = request.files.get("resume")

    if not file or file.filename.strip() == "":
        flash("Please select a file!", "danger")
        return redirect(url_for("employee_list"))

    # ✅ Secure filename
    filename = secure_filename(file.filename)

    # ✅ Check allowed file types
    if not allowed_file(filename):
        flash("Invalid file type! Only PDF/DOCX allowed.", "danger")
        return redirect(url_for("employee_list"))

    # ✅ Save file
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)

    file.save(filepath)

    # ----------------------------------
    # ✅ PARSE RESUME USING AI PARSER
    # ----------------------------------

    skills_list = [
        "python",
        "java",
        "html",
        "css",
        "javascript",
        "flask",
        "mongodb",
        "sql",
        "machine learning",
        "communication",
        "leadership",
        "react",
        "nodejs",
        "django",
        "bootstrap",
        "c",
        "c++",
        "php",
        "teamwork",
        "problem solving"
    ]

    try:
        # ----------------------------------
        # AI Resume Parser
        # ----------------------------------
        parsed_data = parse_resume(filepath, skills_list)

        # ----------------------------------
        # EXTRACT TEXT FROM RESUME
        # ----------------------------------
        # ----------------------------------
        resume_text = extract_text_from_file(filepath)
        print("RESUME TEXT:")
        print(resume_text)
        # ----------------------------------
        # FIND EXTRA SKILLS
        # ----------------------------------
        extra_skills = extract_skills(resume_text)

        # ----------------------------------
        # MERGE ALL SKILLS
        # ----------------------------------
        all_skills = list(set(
            parsed_data.get("skills", []) + extra_skills
        ))

        parsed_data["skills"] = all_skills

        print("Detected Skills:", all_skills)    
 


    except Exception as e:
        print("Resume parsing error:", e)
        flash("Resume parsing failed!", "danger")
        return redirect(url_for("employee_list"))

    # ----------------------------------
    # ✅ Save to MongoDB
    # ----------------------------------

    try:
        employees_collection.update_one(
            {"_id": ObjectId(employee_id)},
            {
                "$set": {
                    "resume_filename": filename,
                    "resume_path": f"uploads/{filename}",

                    "name": parsed_data.get("name"),
                    "email": parsed_data.get("email"),
                    "phone": parsed_data.get("mobile"),

                    "skills": parsed_data.get("skills"),

                    "experience_years": parsed_data.get("experience_years"),
                    "experience_label": parsed_data.get("experience_label")
                }
            }
        )

    except Exception as e:
        print("DB error:", e)
        flash("Database error!", "danger")
        return redirect(url_for("employee_list"))

    flash("Resume uploaded successfully!", "success")
    return redirect(url_for("employee_list"))

# ================================
# DELETE RESUME ROUTE
# ================================

@app.route("/delete-resume/<id>", methods=["POST"])
def delete_resume(id):

    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    employee = employees_collection.find_one({"_id": ObjectId(id)})

    if employee and employee.get("resume_path"):
        full_path = os.path.join("static", employee["resume_path"])

        if os.path.exists(full_path):
            os.remove(full_path)

        # Remove resume from DB
        employees_collection.update_one(
            {"_id": ObjectId(id)},
            {"$unset": {"resume_path": "", "resume_filename": ""}}
        )

    flash("Resume deleted successfully!", "success")
    return redirect(url_for("employee_list"))

# New route to serve uploaded files
@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)
# -----------------------------------------------------------------------------------------
@app.route("/admin/delete-task/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    if session.get('user_type') != 'admin':
        return jsonify({"error": "Unauthorized"}), 401

    tasks = load_json_file(TASKS_FILE, [])

    exists = any(t.get("id") == task_id for t in tasks)
    if not exists:
        return jsonify({"error": "Task not found"}), 404

    tasks = [t for t in tasks if t.get("id") != task_id]
    save_json_file(TASKS_FILE, tasks)

    return jsonify({"success": True})





@app.route("/api/find-best-employee", methods=["POST"])
def find_best_employee_api():

    if session.get('user_type') != 'admin':
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json()

    required_skills = data.get("skills", [])

    print("Required Skills:", required_skills)

    if not required_skills:
        return jsonify({"error": "Skills are required"}), 400

    employees = list(employees_collection.find({}))
    tasks = load_json_file(TASKS_FILE, [])

    results = []

    for emp in employees:

        emp_id = str(emp.get("_id"))

        emp_skills = [
            s.lower() for s in emp.get("skills", [])
        ]

        employee_name = emp.get("name", "Unknown")

        # -----------------------------
        # MATCH SKILLS
        # -----------------------------
        matched = sum(
            1 for s in required_skills
            if s.lower() in emp_skills
        )

        if matched == 0:
            continue

        # -----------------------------
        # SKILL SCORE
        # -----------------------------
        skill_score = (
            matched / len(required_skills)
        ) * 70

        # -----------------------------
        # EMPLOYEE TASKS
        # -----------------------------
        emp_tasks = [
            t for t in tasks
            if str(t.get("assigned_to_id")) == emp_id
        ]

        has_incomplete = any(
            t.get("progress", 0) < 100
            for t in emp_tasks
        )

        availability = (
            "unavailable"
            if has_incomplete
            else "available"
        )

        # -----------------------------
        # EXPERIENCE SCORE
        # -----------------------------
        experience_years = emp.get(
            "experience_years",
            0
        )

        experience_score = min(
            experience_years * 2,
            20
        )

        # -----------------------------
        # AVAILABILITY SCORE
        # -----------------------------
        availability_score = 10

        if has_incomplete:
            availability_score = 0

        # -----------------------------
        # FINAL SCORE
        # -----------------------------
        match_percentage = int(
            skill_score +
            experience_score +
            availability_score
        )

        if match_percentage > 100:
            match_percentage = 100

        # -----------------------------
        # SAVE RESULT
        # -----------------------------
        results.append({
            "employee": {
                "id": emp_id,
                "name": employee_name,
                "skills": emp_skills
            },
            "match_percentage": match_percentage,
            "status": availability,
            "active_tasks": len(emp_tasks)
        })

    # -----------------------------
    # SORT RESULTS
    # -----------------------------
    results = sorted(
        results,
        key=lambda x: x["match_percentage"],
        reverse=True
    )

    print("FINAL RESULTS:", results)

    return jsonify(results)
def find_best_employee_api():
    if session.get('user_type') != 'admin':
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json()
    required_skills = data.get("skills", [])

    if not required_skills:
        return jsonify({"error": "Skills are required"}), 400

    # -----------------------------------------------------
    # FETCH EMPLOYEES FROM MONGODB
    # -----------------------------------------------------
    employees = list(employees_collection.find({}))

    # Load tasks.json once
    tasks = load_json_file(TASKS_FILE, [])


@app.route("/admin/reports")
def reports():
    if session.get('user_type') != 'admin':
        return redirect(url_for('admin_login'))

    top_performers_data = [
        {"name": "Alice", "completion_rate": 95},
        {"name": "Bob", "completion_rate": 88},
        {"name": "Charlie", "completion_rate": 92},
        {"name": "Diana", "completion_rate": 78}
    ]
    avg_completion_time_data = [
        {"name": "Alice", "avg_time": 8},
        {"name": "Bob", "avg_time": 10},
        {"name": "Charlie", "avg_time": 7},
        {"name": "Diana", "avg_time": 12}
    ]
    attendance_summary_data = [
        {"name": "Alice", "percentage": 98},
        {"name": "Bob", "percentage": 90},
        {"name": "Charlie", "percentage": 95},
        {"name": "Diana", "percentage": 85}
    ]
    employee_growth_data = {
        "Alice": [80, 85, 90, 95, 92, 98],
        "Bob": [70, 75, 80, 88, 85, 90],
        "Charlie": [85, 88, 90, 92, 95, 93],
        "Diana": [60, 65, 70, 78, 75, 80]
    }
    tasks_assigned_completed_data = {"assigned": 150, "completed": 120}
    pending_completed_tasks_data = [
        {"status": "Pending", "count": 30},
        {"status": "Completed", "count": 120}
    ]
    department_productivity_data = [
        {"department": "AI", "score": 85},
        {"department": "Web Dev", "score": 90},
        {"department": "Marketing", "score": 75},
        {"department": "HR", "score": 80}
    ]
    overdue_tasks_trend_data = [
        {"week": 1, "count": 5},
        {"week": 2, "count": 8},
        {"week": 3, "count": 3},
        {"week": 4, "count": 6}
    ]
    task_category_breakdown_data = [
        {"category": "AI", "count": 45},
        {"category": "Web Dev", "count": 60},
        {"category": "Marketing", "count": 25},
        {"category": "Admin", "count": 20}
    ]

    project_growth_data = [
        {"month": "Jan", "count": 10},
        {"month": "Feb", "count": 12},
        {"month": "Mar", "count": 15},
        {"month": "Apr", "count": 13}
    ]
    client_satisfaction_data = [
        {"rating": 5, "count": 50},
        {"rating": 4, "count": 30},
        {"rating": 3, "count": 15},
        {"rating": 2, "count": 5},
        {"rating": 1, "count": 2}
    ]
    revenue_cost_data = {
        "month": ["Jan", "Feb", "Mar", "Apr"],
        "revenue": [10000, 12000, 11000, 13000],
        "cost": [5000, 6000, 5500, 6500]
    }
    project_success_rate = 85

    return render_template(
        "reports.html",
        top_performers_data=top_performers_data,
        avg_completion_time_data=avg_completion_time_data,
        attendance_summary_data=attendance_summary_data,
        employee_growth_data=employee_growth_data,
        tasks_assigned_completed_data=tasks_assigned_completed_data,
        pending_completed_tasks_data=pending_completed_tasks_data,
        department_productivity_data=department_productivity_data,
        overdue_tasks_trend_data=overdue_tasks_trend_data,
        task_category_breakdown_data=task_category_breakdown_data,
        project_growth_data=project_growth_data,
        client_satisfaction_data=client_satisfaction_data,
        revenue_cost_data=revenue_cost_data,
        project_success_rate=project_success_rate
    )

@app.route("/admin/attendance")
def attendance():

    if session.get('user_type') != 'admin':
        return redirect(url_for('admin_login'))

    selected_date_str = request.args.get(
        'date',
        datetime.now().strftime('%Y-%m-%d')
    )

    # Fetch employees
    employees = list(employees_collection.find())

    for emp in employees:
        emp["id"] = str(emp["_id"])

    # Load attendance
    all_attendance = load_json_file(ATTENDANCE_FILE, {})
    attendance_data_for_date = all_attendance.get(selected_date_str, {})

    # Default Absent
    for emp in employees:
        if emp["id"] not in attendance_data_for_date:
            attendance_data_for_date[emp["id"]] = {
                "status": "Absent",
                "mode": "-",
                "check_in": "-",
                "check_out": "-"
            }

    # Ensure all fields exist
    for emp_id, data in attendance_data_for_date.items():
        data.setdefault("mode", "-")
        data.setdefault("check_in", "-")
        data.setdefault("check_out", "-")

    # ✅ ONLY THIS RETURN
    return render_template(
        "attendance.html",
        employees=employees,
        attendance_data=attendance_data_for_date,
        selected_date=selected_date_str
    )
@app.route("/api/attendance", methods=["GET"])
def api_get_attendance():
    if session.get('user_type') != 'admin':
        return jsonify({"error": "Unauthorized"}), 401

    date_str = request.args.get('date')
    if not date_str:
        return jsonify({"error": "Date parameter is required"}), 400

    all_attendance = load_json_file(ATTENDANCE_FILE, {})
    date_attendance = all_attendance.get(date_str, {})
    employee_data = load_json_file(EMPLOYEES_FILE, {"employees": []})
    employees = employee_data.get("employees", [])

    full_attendance_for_date = {}
    for emp in employees:
        emp_id_str = str(emp['id'])
        if emp_id_str in date_attendance:
            full_attendance_for_date[emp_id_str] = date_attendance[emp_id_str]
        else:
            full_attendance_for_date[emp_id_str] = {"status": "Absent", "timestamp": None}

    return jsonify(full_attendance_for_date)

@app.route("/api/attendance/update-new", methods=["POST"])
def api_update_attendance_new():

    # 🔓 Allow BOTH admin + employee
    if session.get('user_type') not in ['admin', 'employee']:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.get_json()

    employee_id = str(data.get('employee_id'))
    date_str = data.get('date')
    status = data.get('status')

    if not all([employee_id, date_str, status]):
        return jsonify({"error": "Missing data"}), 400

    # ===============================
    # ✅ WFH + LOCATION CHECK
    # ===============================
    wfh_requests = load_json_file(WFH_FILE, [])

    allowed_wfh = any(
        str(req.get("employee_id")) == employee_id and
        req.get("from_date") <= date_str <= req.get("to_date") and
        req.get("status") == "approved"
        for req in wfh_requests
    )    
    
    user_ip = request.remote_addr

    if session.get("user_type") == "employee":

        if allowed_wfh:
            mode = "wfh"

        elif is_office_network(user_ip):
            mode = "office"

        else:
            return jsonify({"error": "❌ Not allowed"}), 403
    
    # ===============================
    # ✅ SAVE ATTENDANCE
    # ===============================
    all_attendance = load_json_file(ATTENDANCE_FILE, {})

    if date_str not in all_attendance:
        all_attendance[date_str] = {}

    all_attendance[date_str][employee_id] = {
    "status": "Present",
    "mode": mode,
    "check_in": datetime.now().strftime("%H:%M:%S"),
    "check_out": "-"
    }

    save_json_file(ATTENDANCE_FILE, all_attendance)

    return jsonify({"message": "✅ Attendance updated successfully"}),200

@app.route("/admin/attendance-calendar")
def attendance_calendar():

    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    attendance_records = list(attendance_collection.find())

    events = []

    for att in attendance_records:
        color = "green"

        if att.get("status") == "Absent":
            color = "red"
        elif att.get("status") == "Leave":
            color = "orange"

        events.append({
            "title": att.get("employee_id"),
            "start": att.get("date"),
            "color": color
        })

    return render_template("attendance_calendar.html", events=events)

@app.route("/api/attendance/auto", methods=["POST"])
def auto_attendance():

    if session.get('user_type') != 'employee':
        return jsonify({"error": "Unauthorized"}), 401

    user_id = str(session.get("employee_id"))
    date_str = datetime.now().strftime('%Y-%m-%d')
    user_ip = request.remote_addr

    all_attendance = load_json_file(ATTENDANCE_FILE, {})

    # Already marked
    if date_str in all_attendance and user_id in all_attendance[date_str]:
        return jsonify({"message": "Already marked"})

    # ✅ Check approved WFH
    wfh_requests = load_json_file(WFH_FILE, [])

    allowed_wfh = any(
        str(req.get("employee_id")) == user_id and
        req.get("from_date") <= date_str <= req.get("to_date") and
        req.get("status") == "approved"
        for req in wfh_requests
    )

    # ✅ Decide mode
    if allowed_wfh:
        mode = "wfh"

    elif is_office_network(user_ip):
        mode = "office"

    else:
        return jsonify({"error": "Not allowed"}), 403

    # ✅ Save attendance
    if date_str not in all_attendance:
        all_attendance[date_str] = {}

    all_attendance[date_str][user_id] = {
        "status": "Present",
        "mode": mode,
        "check_in": datetime.now().strftime("%H:%M:%S"),
        "check_out": "-"
    }

    save_json_file(ATTENDANCE_FILE, all_attendance)

    return jsonify({
        "message": f"Attendance marked ({mode})"
    })

@app.route("/employee/login", methods=["GET", "POST"])
def employee_login():

    if request.method == "POST":
        email = request.form.get("email").lower()

        # ✅ Check if employee exists
        employee = employees_collection.find_one({"email": email})

        if not employee:
            return render_template("employee_login.html", error="Email not registered")

        # ✅ Generate OTP
        otp = generate_otp()

        # ✅ Store in session
        session["otp"] = otp
        session["otp_email"] = email
        session["otp_expiry"] = (datetime.utcnow() + timedelta(seconds=60)).isoformat()

        # ✅ Send OTP
        sent = send_otp_email(email, otp)

        if not sent:
            return render_template("employee_login.html", error="Failed to send OTP")

        return redirect(url_for("otp_page"))

    return render_template("employee_login.html")


from calendar import monthrange

@app.route("/employee/attendance")
def employee_attendance():

    if session.get("user_type") != "employee":
        return redirect(url_for("employee_login"))

    emp_id = session.get("employee_id")

    # 🟢 Get today's date
    today = datetime.now()
    year = today.year
    month = today.month

    # 🟢 Calendar data
    first_day, total_days = monthrange(year, month)

    # 🟢 MongoDB attendance
    records = list(attendance_collection.find({
        "employee_id": emp_id
    }))

    attendance = {}
    for r in records:
        attendance[r.get("date")] = r.get("status", "Absent")

    today_str = today.strftime("%Y-%m-%d")

    attendance_today = attendance_collection.find_one({
        "employee_id": emp_id,
        "date": today_str
    })

    return render_template(
        "employee_attendance.html",
        attendance=attendance,
        attendance_today=attendance_today,
        first_day=first_day,
        total_days=total_days,
        year=year,
        month=month
    )

@app.route("/verify-otp", methods=["POST"])
def verify_otp():

    user_otp = request.form.get("otp")

    stored_otp = session.get("otp")
    expiry = session.get("otp_expiry")

    if not stored_otp or not expiry:
        return render_template("otp.html", error="Session expired")

    if datetime.utcnow() > datetime.fromisoformat(expiry):
        return render_template("otp.html", error="OTP expired")

    if user_otp == stored_otp:

        session["user_type"] = "employee"

        email = session.get("otp_email")

        employee = employees_collection.find_one({"email": email})

        if employee:
            session["employee_id"] = str(employee["_id"])
            session["employee_email"] = employee["email"]
            session["employee_name"] = employee["name"]
        return redirect(url_for("employee_dashboard"))

    return render_template("otp.html", error="Invalid OTP")

@app.route("/otp")
def otp_page():
    return render_template("otp.html")

@app.route("/resend-otp")
def resend_otp():

    email = session.get("otp_email")

    if not email:
        return redirect(url_for("employee_login"))

    otp = generate_otp()

    session["otp"] = otp
    session["otp_expiry"] = (datetime.utcnow() + timedelta(seconds=60)).isoformat()

    send_otp_email(email, otp)

    flash("New OTP sent!", "success")

    return redirect(url_for("otp_page"))

@app.route("/employee/dashboard")
def employee_dashboard():

    # 🔐 Check login
    if session.get("user_type") != "employee":
        return redirect(url_for("employee_login"))

    # 👤 Get logged-in employee
    employee_email = session.get("employee_email", "").lower()
    employee_id = session.get("employee_id", "")

    # 📂 Load all tasks
    tasks = load_json_file(TASKS_FILE, [])

    # 🎯 Filter only this employee's tasks
    employee_tasks = []
    for t in tasks:
        assigned_email = t.get("assigned_to_email", "").lower()
        assigned_id = str(t.get("assigned_to_id", ""))

        if assigned_email == employee_email or assigned_id == employee_id:
            employee_tasks.append(t)

    # 📊 Calculate task stats
    pending = 0
    ongoing = 0
    completed = 0

    for t in employee_tasks:
        status = t.get("status", "")

        if status == "Pending":
            pending += 1
        elif status == "In Progress":
            ongoing += 1
        elif status == "Completed":
            completed += 1

    # 📈 Calculate completion %
    total = len(employee_tasks)

    if total > 0:
        completion = int((completed / total) * 100)
    else:
        completion = 0

    # 📤 Send data to HTML
    return render_template(
        "employee_dashboard.html",
        tasks=employee_tasks,
        pending=pending,
        ongoing=ongoing,
        completed=completed,
        completion=completion
    )



@app.route("/api/dashboard-stats")
def dashboard_stats():
    # -----------------------------
    # 1. EMPLOYEES → from MongoDB
    # -----------------------------
    employees = list(employees_collection.find({}))
    num_employees = len(employees)

    # -----------------------------
    # 2. TASKS → from tasks.json
    # -----------------------------
    tasks = load_json_file(TASKS_FILE, [])

    # -----------------------------
    # 3. ACTIVITY LOG → optional json
    # -----------------------------
    activities = load_json_file(ACTIVITY_FILE, [])
    
    resumes_processed = sum(
        1 for a in activities 
        if a.get("type") == "resume_upload"
    )

    return jsonify({
        "num_employees": num_employees,
        "num_resumes_processed": resumes_processed,
        "num_tasks_assigned": len(tasks)
    })

@app.route("/admin/fetch_emails")
def fetch_emails():
    if session.get('user_type') != 'admin':
        return jsonify({"error": "Unauthorized"}), 401

    if not ADMIN_EMAIL or not ADMIN_EMAIL_PASSWORD:
        return jsonify({"error": "Admin email credentials are not configured. Please set ADMIN_EMAIL and ADMIN_EMAIL_PASSWORD environment variables."}), 500

    fetched_emails = []
    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com")
        mail.login(ADMIN_EMAIL, ADMIN_EMAIL_PASSWORD)
        mail.select("inbox")

        status, email_ids = mail.search(None, "UNSEEN")
        email_id_list = email_ids[0].split()

        for email_id in email_id_list:
            status, msg_data = mail.fetch(email_id, "(RFC822)")
            for response_part in msg_data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1])
                    
                    from_header = decode_header(msg["From"])
                    sender = ""
                    for part, encoding in from_header:
                        if isinstance(part, bytes):
                            sender += part.decode(encoding if encoding else "utf-8")
                        else:
                            sender += part
                    
                    subject_header = decode_header(msg["Subject"])
                    subject = ""
                    for part, encoding in subject_header:
                        if isinstance(part, bytes):
                            subject += part.decode(encoding if encoding else "utf-8")
                        else:
                            subject += part

                    body = ""
                    if msg.is_multipart():
                        for part in msg.walk():
                            ctype = part.get_content_type()
                            cdisposition = str(part.get("Content-Disposition"))

                            if ctype == "text/plain" and "attachment" not in cdisposition:
                                body = part.get_payload(decode=True).decode()
                                break
                    else:
                        body = msg.get_payload(decode=True).decode()
                    
                    task_name = subject
                    description = body[:500] + "..." if len(body) > 500 else body
                    technology_needed = "Not specified"
                    deadline = "Not specified"

                    tech_match = re.search(r"Technology Needed:\s*(.*?)(?:[\n]|$)", body, re.IGNORECASE)
                    if tech_match:
                        technology_needed = tech_match.group(1).strip()
                    
                    deadline_match = re.search(r"Deadline:\s*(.*?)(?:[\n]|$)", body, re.IGNORECASE)
                    if deadline_match:
                        deadline = deadline_match.group(1).strip()
                    elif re.search(r"due by|on or before", body, re.IGNORECASE):
                         deadline_match_flexible = re.search(r"(due by|on or before)\s*(.*?)(?:[\n]|$)", body, re.IGNORECASE)
                         if deadline_match_flexible:
                             deadline = deadline_match_flexible.group(2).strip()

                    fetched_emails.append({
                        "from": sender,
                        "subject": subject,
                        "body_snippet": description,
                        "task_name": task_name,
                        "description": description,
                        "technology_needed": technology_needed,
                        "deadline": deadline,
                        "timestamp": datetime.now(timezone.utc).isoformat()
                    })
                    
            mail.store(email_id, '+FLAGS', '\\Seen')

        mail.logout()
        return jsonify({"message": f"Successfully fetched {len(fetched_emails)} new emails.", "emails": fetched_emails}), 200

    except imaplib.IMAP4.error as e:
        return jsonify({"error": f"IMAP connection or login error: {str(e)}. Please ensure your email credentials are correct and IMAP is enabled for your account."}), 500
    except Exception as e:
        return jsonify({"error": f"An unexpected error occurred: {str(e)}", "type": str(type(e))}), 500
    
   #######################################################################33 
@app.route("/admin/employee_tasks")
def admin_employee_tasks():
    if session.get('user_type') != 'admin':
        return redirect(url_for('admin_login'))

    # Load all tasks from JSON
    all_tasks = load_json_file(TASKS_FILE, [])

    # Load all employees from MongoDB
    employees = list(employees_collection.find({}))

    # Build mapping: id → name, email → name
    employee_map = {}
    for emp in employees:
        emp_id_str = str(emp["_id"])
        emp_name = emp.get("name", "Unknown")
        emp_email = emp.get("email", "").lower()

        employee_map[emp_id_str] = emp_name
        employee_map[emp_email] = emp_name

    # Attach proper assigned_to_name for each task
    for task in all_tasks:

        # If already correctly saved in JSON, use it
        if "assigned_to_name" in task and task["assigned_to_name"] != "Not Assigned":
            continue

        assigned_to_raw = str(task.get("assigned_to_id", "")).strip()

        # Convert ObjectId("xyz") → xyz
        if assigned_to_raw.startswith("ObjectId("):
            assigned_to_raw = (
                assigned_to_raw.replace("ObjectId(", "")
                .replace(")", "")
                .replace("'", "")
                .strip()
            )

        # Try lookup by ID
        task["assigned_to_name"] = employee_map.get(assigned_to_raw, "Unknown")

    return render_template("admin_employee_tasks.html", all_tasks=all_tasks)

@app.route("/employee/check-out")
def check_out():

    emp_id = session.get("employee_id")
    today = datetime.now().strftime("%Y-%m-%d")

    attendance_collection.update_one(
        {"employee_id": emp_id, "date": today},
        {
            "$set": {
                "check_out": datetime.now().strftime("%H:%M:%S")
            }
        }
    )

    return redirect(url_for("employee_attendance"))

@app.route("/employee/profile", methods=["GET", "POST"])
def employee_profile():

    # 🔐 सुरक्षा check
    if session.get('user_type') != 'employee' or "employee_id" not in session:
        return redirect(url_for('employee_login'))

    employee_id = session.get("employee_id")

    # 👤 Get employee from DB
    employee = employees_collection.find_one({"_id": ObjectId(employee_id)})

    if not employee:
        flash("Employee not found", "danger")
        session.clear()
        return redirect(url_for("employee_login"))

    # Convert ObjectId → string
    employee["_id"] = str(employee["_id"])

    # ✅ DEFAULT VALUES (VERY IMPORTANT)
    employee.setdefault("mobile_number", "")
    employee.setdefault("address", "")
    employee.setdefault("profile_photo_filename", "")
    employee.setdefault("role", "")
    employee.setdefault("qualification", "")
    employee.setdefault("gender", "")
    employee.setdefault("age", "")
    employee.setdefault("skills", [])

    # =====================================================
    # 🟢 POST → SAVE PROFILE DATA
    # =====================================================
    if request.method == "POST":

        update_data = {
            "name": request.form.get("name"),
            "email": request.form.get("email"),
            "mobile_number": request.form.get("mobile_number"),
            "address": request.form.get("address"),
            "role": request.form.get("role"),
            "qualification": request.form.get("qualification"),
            "gender": request.form.get("gender"),
            "age": int(request.form.get("age")) if request.form.get("age") else None,
            "skills": [s.strip() for s in request.form.get("skills", "").split(",") if s.strip()]
        }

        # 📸 Profile photo upload
        if "profile_photo" in request.files:
            file = request.files["profile_photo"]

            if file and file.filename != "" and allowed_file(file.filename):
                filename = secure_filename(file.filename)

                os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
                filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)

                file.save(filepath)

                update_data["profile_photo_filename"] = filename

        # 🗄️ Save to MongoDB
        employees_collection.update_one(
            {"_id": ObjectId(employee_id)},
            {"$set": update_data}
        )

        # 🔄 Update session email (important)
        session["employee_email"] = update_data["email"]
        session["email"] = update_data["email"]

        flash("✅ Profile updated successfully!", "success")

        return redirect(url_for("employee_profile"))

    # =====================================================
    # 🔵 GET → SHOW PROFILE
    # =====================================================
    return render_template("employee_profile.html", employee=employee)
    
@app.route("/employee/messages")
def employee_messages():
    if session.get('user_type') != 'employee':
        return redirect(url_for('employee_login'))

    messages_data = load_json_file(MESSAGES_FILE, {
        'projects': [],
        'reviews': [],
        'announcements': []
    })

    all_messages = []

    if 'announcements' in messages_data:
        for ann in messages_data['announcements']:
            ann['type'] = 'Announcement'
            all_messages.append(ann)

    if 'projects' in messages_data:
        for proj in messages_data['projects']:
            proj['type'] = 'Project Update'
            all_messages.append(proj)

    if 'reviews' in messages_data:
        for rev in messages_data['reviews']:
            rev['type'] = 'Review'
            all_messages.append(rev)

    all_messages.sort(key=lambda x: x.get('timestamp', '0'), reverse=True)

    employee_email = session.get('employee_email', "").lower()

    filtered_messages = []
    for m in all_messages:
        if m.get('type') == 'Review':
            if m.get('assigned_to', "").lower() == employee_email:
                filtered_messages.append(m)
        else:
            filtered_messages.append(m)

    return render_template("employee_messages.html", messages=filtered_messages)

# ================================
# WFH REQUEST SYSTEM
# ================================

WFH_FILE = "wfh_requests.json"
init_json_file(WFH_FILE, [])

@app.route("/employee/request-wfh", methods=["GET", "POST"])
def request_wfh():

    if session.get("user_type") != "employee":
        return redirect(url_for("employee_login"))

    if request.method == "POST":

        requests = load_json_file(WFH_FILE, [])

        employee = employees_collection.find_one({
            "_id": ObjectId(session.get("employee_id"))
        })

        new_request = {
            "employee_id": session.get("employee_id"),
            "employee_name": employee.get("name"),
            "employee_email": employee.get("email"),

            "from_date": request.form["from_date"],
            "to_date": request.form["to_date"],
            "reason": request.form["reason"],

            "request_date": datetime.now().strftime("%Y-%m-%d"),
            "status": "pending"
        }

        print("WFH REQUEST =", new_request)

        requests.append(new_request)

        save_json_file(WFH_FILE, requests)

        flash("WFH request sent to admin!", "success")

        return redirect(url_for("employee_dashboard"))

    return render_template("employee_wfh_request.html")
@app.route("/admin/wfh-requests")
def admin_wfh_requests():

    if session.get("user_type") != "admin":
        return redirect(url_for("admin_login"))

    requests = load_json_file(WFH_FILE, [])
    return render_template("admin_wfh.html", requests=requests)


@app.route("/admin/wfh-approve/<int:index>")
def approve_wfh(index):

    requests = load_json_file(WFH_FILE, [])

    if index < len(requests):
        requests[index]["status"] = "approved"
        save_json_file(WFH_FILE, requests)

    return redirect(url_for("admin_wfh_requests"))


@app.route("/admin/wfh-reject/<int:index>")
def reject_wfh(index):

    requests = load_json_file(WFH_FILE, [])

    if index < len(requests):
        requests[index]["status"] = "rejected"
        save_json_file(WFH_FILE, requests)

    return redirect(url_for("admin_wfh_requests"))

@app.route("/employee/wfh-history")
def employee_wfh_history():

    if session.get("user_type") != "employee":
        return redirect(url_for("employee_login"))

    requests = load_json_file(WFH_FILE, [])

    emp_id = session.get("employee_id")

    my_requests = []

    for req in requests:
        if req.get("employee_id") == emp_id:
            my_requests.append(req)

    return render_template(
        "employee_wfh_history.html",
        requests=my_requests
    )

@app.route("/employee/assigned-projects", methods=["GET", "POST"])
def employee_assigned_projects():

    if session.get('user_type') != 'employee':
        return redirect(url_for('employee_login'))

    emp_id = session.get("employee_id", "").strip()
    tasks = load_json_file(TASKS_FILE, [])
    


    if request.method == "POST":

        print("BUTTON CLICKED")

        action = request.form.get("action")
        task_id = request.form.get("task_id")

        print("ACTION =", action)
        print("TASK ID =", task_id)

        if action == "add_slot":

            for task in tasks:

                if str(task.get("id")) == str(task_id):

                    if "upload_slots" not in task:
                        task["upload_slots"] = []

                    task["upload_slots"].append({
                        "status": "pending",
                        "review_status": "pending"
                    })

                    break

            save_json_file(TASKS_FILE, tasks)

            return redirect(url_for("employee_assigned_projects"))

    employee_tasks = []

    for t in tasks:
        if str(t.get("assigned_to_id", "")).strip() == str(emp_id).strip():

            slots = t.get("upload_slots", [])
            total = len(slots)
            accepted = sum(1 for s in slots if s.get("review_status") == "correct")

            if total == 0:
                progress = 0
            elif total == 1:
                progress = 100 if accepted == 1 else 0
            elif total == 2:
                progress = accepted * 50
            elif total == 3:
                progress = round(accepted * (100/3), 2)
            elif total == 4:
                progress = accepted * 25
            else:
                progress = 0

            t["progress"] = progress
            employee_tasks.append(t)

    return render_template("employee_assigned_projects.html", tasks=employee_tasks)

from bson import ObjectId



# -------------------------------------------------------
# SAFE PLACEHOLDER FUNCTIONS (PREVENT CRASHES)
# -------------------------------------------------------





@app.route("/admin/review_slot_form", methods=["POST"])
def admin_review_slot_form():
    if session.get("user_type") != "admin":
        flash("Unauthorized", "danger")
        return redirect(url_for("admin_login"))

    task_id = request.form.get("task_id")
    slot_index = request.form.get("slot_index")
    review = request.form.get("review")
    comment = request.form.get("comment", "").strip()

    # ---------------------------
    # Validate Request
    # ---------------------------
    if not task_id or slot_index is None or review not in ("correct", "wrong", "pending"):
        flash("Invalid review request", "danger")
        return redirect(url_for("admin_employee_tasks"))

    # ---------------------------
    # Load tasks.json
    # ---------------------------
    tasks = load_json_file(TASKS_FILE, [])
    task = next((t for t in tasks if str(t.get("id")) == str(task_id)), None)


    if not task:
        flash("Task not found", "danger")
        return redirect(url_for("admin_employee_tasks"))

    slot_index = int(slot_index)
    slots = task.get("upload_slots", [])

    if slot_index < 0 or slot_index >= len(slots):
        flash("Invalid slot index", "danger")
        return redirect(url_for("admin_employee_tasks"))

    # ---------------------------
    # Update Slot Review
    # ---------------------------
    now = datetime.now(timezone.utc).isoformat()

    slots[slot_index]["review_status"] = review
    slots[slot_index]["review_comment"] = comment
    slots[slot_index]["reviewed_at"] = now if review in ("correct", "wrong") else ""

    # ---------------------------
    # Recalculate Progress
    # ---------------------------
    total_slots = len(slots)
    approved_slots = sum(1 for s in slots if s.get("review_status") == "correct")

    if total_slots == 0:
        progress = 0
    else:
        weight = 100 / total_slots  # 1 slot→100%, 2→50%, 3→33.3%, 4→25%
        progress = round(approved_slots * weight)

    task["progress"] = progress

    # ---------------------------
    # Auto-update Task Status
    # ---------------------------
    if progress == 100:
        task["status"] = "Completed"
    elif approved_slots > 0:
        task["status"] = "In Progress"
    else:
        task["status"] = "Pending"

    # ---------------------------
    # Save File
    # ---------------------------
    save_json_file(TASKS_FILE, tasks)

    flash("Review updated successfully!", "success")
    return redirect(url_for("admin_employee_tasks"))






if __name__ == "__main__":
    app.run(debug=True, port=8080)
