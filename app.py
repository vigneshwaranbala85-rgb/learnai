import os, sqlite3, random, csv, io, re
from datetime import datetime, date, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, session, make_response, abort
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "smart_learn.db"))
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-this-secret")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "ChangeMe@12345")

def connect():
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def columns(c, table):
    return {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}

def init_db():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
          password_hash TEXT NOT NULL, class_name TEXT DEFAULT '', role TEXT NOT NULL DEFAULT 'student',
          created_at TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS subjects(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, marks INTEGER DEFAULT 100,
          difficulty INTEGER DEFAULT 3, exam_date TEXT DEFAULT '', topics TEXT DEFAULT '',
          description TEXT DEFAULT '', created_at TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS slots(
          id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, start TEXT, end TEXT,
          subject TEXT, kind TEXT, room TEXT
        );
        CREATE TABLE IF NOT EXISTS attendance(
          id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, role TEXT, class_name TEXT,
          day TEXT, status TEXT, marked TEXT, user_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS quiz_results(
          id INTEGER PRIMARY KEY AUTOINCREMENT, score INTEGER, total INTEGER, created TEXT, user_id INTEGER,
          topic TEXT DEFAULT '', percentage REAL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS viva_results(
          id INTEGER PRIMARY KEY AUTOINCREMENT, score INTEGER, total INTEGER, created TEXT, user_id INTEGER,
          percentage REAL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS subject_progress(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, subject_id INTEGER NOT NULL,
          completed INTEGER DEFAULT 0, updated TEXT NOT NULL, UNIQUE(user_id,subject_id),
          FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
          FOREIGN KEY(subject_id) REFERENCES subjects(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS notes(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, title TEXT NOT NULL,
          body TEXT NOT NULL, subject TEXT DEFAULT '', updated_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS announcements(
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,
          audience TEXT DEFAULT 'all', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS assignments(
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, subject TEXT DEFAULT '',
          description TEXT DEFAULT '', due_date TEXT DEFAULT '', created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS submissions(
          id INTEGER PRIMARY KEY AUTOINCREMENT, assignment_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
          answer TEXT DEFAULT '', submitted_at TEXT NOT NULL, UNIQUE(assignment_id,user_id),
          FOREIGN KEY(assignment_id) REFERENCES assignments(id) ON DELETE CASCADE,
          FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS goals(
          id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, title TEXT NOT NULL,
          target_date TEXT DEFAULT '', done INTEGER DEFAULT 0, created_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """)
        # Upgrade the user's older database without deleting its records.
        for table, additions in {
            "attendance": {"user_id": "INTEGER"},
            "quiz_results": {"user_id": "INTEGER", "topic": "TEXT DEFAULT ''", "percentage": "REAL DEFAULT 0"},
            "viva_results": {"user_id": "INTEGER", "percentage": "REAL DEFAULT 0"},
            "subjects": {"description": "TEXT DEFAULT ''", "created_at": "TEXT DEFAULT ''"},
        }.items():
            existing = columns(c, table)
            for col, spec in additions.items():
                if col not in existing:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {spec}")
        if c.execute("SELECT COUNT(*) FROM slots").fetchone()[0] == 0:
            c.executemany("INSERT INTO slots(day,start,end,subject,kind,room) VALUES(?,?,?,?,?,?)", [
                ("Monday","09:00","10:00","Python","Lecture","Lab 1"),
                ("Monday","10:15","11:00","Computer Networks","Study","Library"),
                ("Tuesday","09:00","10:00","Java","Practical","Lab 2"),
                ("Wednesday","11:00","12:00","Artificial Intelligence","Study","Library")
            ])
        if c.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 0:
            c.executemany("INSERT INTO subjects(name,marks,difficulty,topics,description,created_at) VALUES(?,?,?,?,?,?)", [
                ("Python Programming",100,3,"Syntax, variables, functions, OOP","Core programming foundations",now()),
                ("Artificial Intelligence",100,4,"AI, machine learning, search, ethics","Intelligent systems and applications",now()),
                ("Computer Networks",100,3,"OSI, TCP/IP, routing, security","Network fundamentals",now()),
                ("Database Management",100,3,"SQL, normalization, keys, transactions","Relational database concepts",now())
            ])
        # Preserve the old standalone attendance names as historical, unlinked records.
        # The original tables remain intact; new records use account IDs.
        c.commit()

def now():
    return datetime.now().isoformat(timespec="minutes")

def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    with connect() as c:
        return c.execute("SELECT id,name,email,class_name,role,created_at FROM users WHERE id=? AND active=1", (uid,)).fetchone()

def student_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        u = current_user()
        if not u or u["role"] != "student":
            flash("Please sign in with your student account first.", "warning")
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper

def pct(score, total):
    return round((score / total) * 100, 1) if total else 0

QUESTION_BANK = [
("Python","Which keyword defines a function?",["func","def","function","define"],"def","Python uses def to define a function."),
("Python","Which type stores key-value pairs?",["list","tuple","dictionary","set"],"dictionary","A dictionary maps keys to values."),
("Python","Which structure is immutable?",["list","dictionary","tuple","set"],"tuple","Tuples cannot be changed after creation."),
("Python","What does len() return?",["Memory size","Number of items","Data type","Index"],"Number of items","len() returns the number of items."),
("Java","Which method is the common Java entry point?",["start()","run()","main()","init()"],"main()","A standard Java application starts at main()."),
("Java","Which keyword creates an object?",["new","class","this","void"],"new","The new keyword creates an object."),
("AI","Machine learning is:",["A database","A subset of AI that learns patterns","An OS","A cable"],"A subset of AI that learns patterns","ML learns patterns from examples."),
("AI","Which is a supervised learning task?",["Clustering","Classification","Dimensionality reduction","Compression"],"Classification","Classification learns from labelled examples."),
("Networks","Which protocol secures web traffic with TLS?",["HTTP","HTTPS","FTP","SMTP"],"HTTPS","HTTPS uses TLS to protect HTTP traffic."),
("Networks","Which device forwards packets between networks?",["Hub","Router","Repeater","Monitor"],"Router","Routers forward packets between networks."),
("C","Which symbol ends most C statements?",[":",";","#","."],";","Most C statements end with a semicolon."),
("HTML","Which tag creates the largest standard heading?",["<h6>","<head>","<h1>","<title>"],"<h1>","h1 is the highest-level heading."),
("Database","Which SQL command retrieves records?",["GET","OPEN","SELECT","FETCH ALL"],"SELECT","SELECT retrieves rows from tables."),
("Database","Which key uniquely identifies a row?",["Foreign key","Primary key","Duplicate key","Sort key"],"Primary key","A primary key uniquely identifies each row."),
("Web","Which language styles web pages?",["HTML","CSS","SQL","Python"],"CSS","CSS controls visual presentation.")
]

KNOWLEDGE = {
"python": "Python is a high-level, interpreted programming language. It uses readable syntax. Example: print('Hello') displays text. Variables store values, and functions group reusable statements.",
"java": "Java is an object-oriented language. Source code compiles to bytecode that runs on the Java Virtual Machine (JVM). Classes are blueprints for objects.",
"artificial intelligence": "Artificial Intelligence builds systems that perform tasks associated with human intelligence, such as learning, reasoning, perception and language understanding.",
"machine learning": "Machine Learning is a subset of AI. It uses data to learn patterns and make predictions instead of explicitly programming every rule.",
"html": "HTML means HyperText Markup Language. It structures web pages using elements such as h1, p, a, img, form and table.",
"css": "CSS means Cascading Style Sheets. It controls layout, colours, typography, spacing and responsive presentation of web pages.",
"database": "A database is an organised collection of data. Relational databases store data in tables; SQL creates, reads, updates and deletes records.",
"computer networks": "A computer network connects devices to exchange data and share resources. Topics include IP addresses, routers, switches, DNS and TCP/IP.",
"operating system": "An operating system manages hardware and software resources, including processes, memory, files, devices and user interaction.",
"sql": "SQL is a language for working with relational databases. Common commands include SELECT, INSERT, UPDATE and DELETE."
}

VIVA_BANK = [
("What is Artificial Intelligence?", ["intelligence","machine","human"]),
("Explain the difference between AI and Machine Learning.", ["subset","data","machine learning","ai"]),
("What is a database?", ["store","data","organ","retriev"]),
("What is an algorithm?", ["step","procedure","solve","problem"]),
("What is the purpose of HTML?", ["structure","web","page","markup"]),
("What is normalization?", ["redundan","duplicate","table","data"]),
("What is an IP address?", ["address","device","network","identify"]),
("What is object-oriented programming?", ["object","class","inherit","encapsulat"])
]

@app.context_processor
def inject_globals():
    return {"nav_user": current_user(), "today_iso": date.today().isoformat()}

@app.route("/")
def home():
    u = current_user()
    with connect() as c:
        subjects = c.execute("SELECT * FROM subjects ORDER BY name LIMIT 6").fetchall()
        slots = c.execute("SELECT * FROM slots ORDER BY CASE day WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3 WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 ELSE 7 END,start LIMIT 5").fetchall()
        announcements = c.execute("SELECT * FROM announcements WHERE audience='all' ORDER BY id DESC LIMIT 3").fetchall()
        if u:
            q = c.execute("SELECT COUNT(*) n,COALESCE(AVG(percentage),0) avg FROM quiz_results WHERE user_id=?", (u["id"],)).fetchone()
            v = c.execute("SELECT COUNT(*) n FROM viva_results WHERE user_id=?", (u["id"],)).fetchone()
            a = c.execute("SELECT COUNT(*) n FROM attendance WHERE user_id=? AND day=?", (u["id"], date.today().isoformat())).fetchone()
            progress = c.execute("SELECT COUNT(*) total,SUM(CASE WHEN p.completed=1 THEN 1 ELSE 0 END) done FROM subjects s LEFT JOIN subject_progress p ON p.subject_id=s.id AND p.user_id=?",(u["id"],)).fetchone()
        else:
            q = {"n":0,"avg":0}; v={"n":0}; a={"n":0}; progress={"total":len(subjects),"done":0}
    return render_template("home.html", subjects=subjects, slots=slots, announcements=announcements,
        quiz=q, viva=v, attendance=a, progress=progress, user=u)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name=request.form.get("name","").strip()
        email=request.form.get("email","").strip().lower()
        password=request.form.get("password","")
        class_name=request.form.get("class_name","").strip()
        if not name or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email) or len(password)<8:
            flash("Enter your name, a valid email and a password with at least 8 characters.", "danger")
        else:
            try:
                with connect() as c:
                    c.execute("INSERT INTO users(name,email,password_hash,class_name,role,created_at) VALUES(?,?,?,?,?,?)",
                        (name,email,generate_password_hash(password),class_name,"student",now()))
                flash("Your student account is ready. Welcome!", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That email is already registered. Please sign in.", "warning")
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower()
        password=request.form.get("password","")
        with connect() as c:
            user=c.execute("SELECT * FROM users WHERE email=? AND active=1",(email,)).fetchone()
        if user and check_password_hash(user["password_hash"],password):
            session.clear(); session["user_id"]=user["id"]
            flash("Signed in successfully.", "success")
            return redirect(request.args.get("next") or url_for("home"))
        flash("Email or password is incorrect.", "danger")
    return render_template("auth.html", mode="login")

@app.post("/logout")
def logout():
    session.clear(); flash("You have been signed out.", "info")
    return redirect(url_for("home"))

@app.route("/teacher", methods=["GET","POST"])
def teacher():
    question=request.form.get("question","").strip()
    answer=""
    suggestions=[]
    if request.method=="POST" and question:
        low=question.lower()
        if any(g in low for g in ["hello","hi","vanakkam"]):
            answer="Vanakkam! I’m your Smart Learn study assistant. Ask me about Python, Java, AI, HTML, CSS, SQL, databases, networks or operating systems."
        else:
            hits=[(k,v) for k,v in KNOWLEDGE.items() if k in low]
            if hits:
                answer=hits[0][1]
            elif "study" in low or "plan" in low or "weak" in low:
                answer="Start with one difficult topic, study for 25 minutes, solve 5 practice questions, then review mistakes. Your quiz history can help identify topics to revise."
            else:
                answer="I couldn't find a prepared lesson for that exact question in the offline knowledge library. Try a topic such as Python, Java, AI, Machine Learning, HTML, CSS, SQL, Database, Computer Networks or Operating System. This offline assistant is not a connected generative AI model."
        suggestions=["Explain with an example","Give me 5 practice questions","Make a short revision plan"]
    return render_template("teacher.html", question=question, answer=answer, suggestions=suggestions)

@app.route("/quiz", methods=["GET","POST"])
@student_required
def quiz():
    u=current_user()
    if request.method=="POST":
        ids=request.form.getlist("qid")
        review=[]; score=0; topic=request.form.get("topic","Mixed")
        for raw in ids:
            try: i=int(raw); item=QUESTION_BANK[i]
            except (ValueError,IndexError): continue
            chosen=request.form.get("q"+raw,"")
            ok=(chosen==item[3]); score+=int(ok)
            review.append((item[1],chosen or "Not answered",item[3],item[4],ok))
        if not review:
            flash("Please answer the quiz questions.", "warning")
            return redirect(url_for("quiz"))
        percentage=pct(score,len(review))
        with connect() as c:
            c.execute("INSERT INTO quiz_results(score,total,created,user_id,topic,percentage) VALUES(?,?,?,?,?,?)",
                (score,len(review),now(),u["id"],topic,percentage))
        return render_template("result.html",score=score,total=len(review),percentage=percentage,review=review,kind="Quiz")
    topic=request.args.get("topic","Mixed")
    pool=[i for i,q in enumerate(QUESTION_BANK) if topic=="Mixed" or q[0].lower()==topic.lower()]
    if not pool: pool=list(range(len(QUESTION_BANK))); topic="Mixed"
    random.shuffle(pool); ids=pool[:min(5,len(pool))]
    return render_template("quiz.html",items=[(i,QUESTION_BANK[i]) for i in ids],topic=topic)

@app.route("/viva", methods=["GET","POST"])
@student_required
def viva():
    u=current_user()
    if request.method=="POST":
        answers=[]; score=0
        for i,(question,keys) in enumerate(VIVA_BANK):
            ans=request.form.get("a"+str(i),"").strip()
            matched=sum(1 for k in keys if k in ans.lower())
            mark=int(matched>=2); score+=mark
            answers.append((question,ans or "Not answered",mark,matched))
        percentage=pct(score,len(VIVA_BANK))
        with connect() as c:
            c.execute("INSERT INTO viva_results(score,total,created,user_id,percentage) VALUES(?,?,?,?,?)",
                (score,len(VIVA_BANK),now(),u["id"],percentage))
        return render_template("viva_result.html",score=score,total=len(VIVA_BANK),percentage=percentage,answers=answers)
    return render_template("viva.html",questions=VIVA_BANK)

@app.route("/progress", methods=["GET","POST"])
@student_required
def progress():
    u=current_user()
    if request.method=="POST":
        sid=request.form.get("subject_id",type=int)
        done=1 if request.form.get("completed")=="1" else 0
        with connect() as c:
            exists=c.execute("SELECT id FROM subjects WHERE id=?",(sid,)).fetchone()
            if exists:
                c.execute("""INSERT INTO subject_progress(user_id,subject_id,completed,updated_at) VALUES(?,?,?,?)
                    ON CONFLICT(user_id,subject_id) DO UPDATE SET completed=excluded.completed,updated_at=excluded.updated_at""",
                    (u["id"],sid,done,now()))
        flash("Learning progress updated.", "success")
        return redirect(url_for("progress"))
    with connect() as c:
        subjects=c.execute("""SELECT s.*,COALESCE(p.completed,0) completed,p.updated_at
            FROM subjects s LEFT JOIN subject_progress p ON p.subject_id=s.id AND p.user_id=? ORDER BY s.name""",(u["id"],)).fetchall()
    done=sum(x["completed"] for x in subjects)
    return render_template("progress.html",subjects=subjects,done=done,total=len(subjects))

@app.route("/planner", methods=["GET","POST"])
@student_required
def planner():
    u=current_user()
    if request.method=="POST":
        action=request.form.get("action")
        with connect() as c:
            if action=="goal":
                title=request.form.get("title","").strip()
                if title: c.execute("INSERT INTO goals(user_id,title,target_date,created_at) VALUES(?,?,?,?)",(u["id"],title,request.form.get("target_date",""),now()))
            elif action=="toggle":
                c.execute("UPDATE goals SET done=CASE done WHEN 1 THEN 0 ELSE 1 END WHERE id=? AND user_id=?",(request.form.get("goal_id",type=int),u["id"]))
            elif action=="delete":
                c.execute("DELETE FROM goals WHERE id=? AND user_id=?",(request.form.get("goal_id",type=int),u["id"]))
        return redirect(url_for("planner"))
    with connect() as c:
        goals=c.execute("SELECT * FROM goals WHERE user_id=? ORDER BY done,target_date,id DESC",(u["id"],)).fetchall()
        slots=c.execute("SELECT * FROM slots ORDER BY CASE day WHEN 'Monday' THEN 1 WHEN 'Tuesday' THEN 2 WHEN 'Wednesday' THEN 3 WHEN 'Thursday' THEN 4 WHEN 'Friday' THEN 5 WHEN 'Saturday' THEN 6 ELSE 7 END,start").fetchall()
    return render_template("planner.html",goals=goals,slots=slots)

@app.route("/attendance", methods=["GET","POST"])
@student_required
def attendance():
    u=current_user()
    if request.method=="POST":
        status=request.form.get("status","Present")
        if status not in ("Present","Absent","Late"): abort(400)
        with connect() as c:
            c.execute("INSERT INTO attendance(name,role,class_name,day,status,marked,user_id) VALUES(?,?,?,?,?,?,?)",
                (u["name"],"Student",u["class_name"],date.today().isoformat(),status,datetime.now().strftime("%H:%M:%S"),u["id"]))
        flash("Attendance saved.", "success")
        return redirect(url_for("attendance"))
    with connect() as c:
        rows=c.execute("SELECT * FROM attendance WHERE user_id=? ORDER BY day DESC,id DESC LIMIT 60",(u["id"],)).fetchall()
        totals=c.execute("SELECT COUNT(*) total,SUM(status='Present') present FROM attendance WHERE user_id=?",(u["id"],)).fetchone()
    return render_template("attendance.html",rows=rows,totals=totals)

@app.route("/notes", methods=["GET","POST"])
@student_required
def notes():
    u=current_user()
    if request.method=="POST":
        title=request.form.get("title","").strip(); body=request.form.get("body","").strip()
        if title and body:
            with connect() as c:
                c.execute("INSERT INTO notes(user_id,title,body,subject,updated_at) VALUES(?,?,?,?,?)",
                    (u["id"],title,body,request.form.get("subject",""),now()))
            flash("Note saved.", "success")
        return redirect(url_for("notes"))
    with connect() as c:
        rows=c.execute("SELECT * FROM notes WHERE user_id=? ORDER BY updated_at DESC",(u["id"],)).fetchall()
    return render_template("notes.html",rows=rows)

@app.post("/notes/<int:note_id>/delete")
@student_required
def delete_note(note_id):
    with connect() as c: c.execute("DELETE FROM notes WHERE id=? AND user_id=?",(note_id,session["user_id"]))
    flash("Note deleted.", "info")
    return redirect(url_for("notes"))

@app.route("/assignments")
def assignments():
    u=current_user()
    with connect() as c:
        rows=c.execute("""SELECT a.*,s.id submission_id,s.answer,s.submitted_at FROM assignments a
          LEFT JOIN submissions s ON s.assignment_id=a.id AND s.user_id=? ORDER BY a.due_date""",
          (u["id"] if u else -1,)).fetchall()
    return render_template("assignments.html",rows=rows)

@app.post("/assignments/<int:assignment_id>/submit")
@student_required
def submit_assignment(assignment_id):
    answer=request.form.get("answer","").strip()
    if not answer:
        flash("Write your answer before submitting.", "warning")
    else:
        with connect() as c:
            exists=c.execute("SELECT id FROM assignments WHERE id=?",(assignment_id,)).fetchone()
            if not exists: abort(404)
            c.execute("""INSERT INTO submissions(assignment_id,user_id,answer,submitted_at) VALUES(?,?,?,?)
              ON CONFLICT(assignment_id,user_id) DO UPDATE SET answer=excluded.answer,submitted_at=excluded.submitted_at""",
              (assignment_id,session["user_id"],answer,now()))
        flash("Assignment submitted.", "success")
    return redirect(url_for("assignments"))

@app.route("/reports")
@student_required
def reports():
    uid=session["user_id"]
    with connect() as c:
        qs=c.execute("SELECT * FROM quiz_results WHERE user_id=? ORDER BY id DESC LIMIT 20",(uid,)).fetchall()
        vs=c.execute("SELECT * FROM viva_results WHERE user_id=? ORDER BY id DESC LIMIT 20",(uid,)).fetchall()
        attendance=c.execute("SELECT COUNT(*) total,SUM(status='Present') present FROM attendance WHERE user_id=?",(uid,)).fetchone()
    return render_template("reports.html",qs=qs,vs=vs,attendance=attendance)

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method=="POST":
        if request.form.get("username")==ADMIN_USERNAME and request.form.get("password")==ADMIN_PASSWORD:
            session.clear(); session["is_admin"]=True; session["admin_name"]=ADMIN_USERNAME
            return redirect(url_for("admin_dashboard"))
        flash("Admin username or password is incorrect.", "danger")
    return render_template("admin_login.html")

@app.post("/admin/logout")
@admin_required
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    search=request.args.get("q","").strip()
    with connect() as c:
        metrics={
            "students":c.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0],
            "subjects":c.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
            "attendance":c.execute("SELECT COUNT(*) FROM attendance").fetchone()[0],
            "assignments":c.execute("SELECT COUNT(*) FROM assignments").fetchone()[0],
            "quiz_avg":c.execute("SELECT COALESCE(ROUND(AVG(percentage),1),0) FROM quiz_results").fetchone()[0],
            "today":c.execute("SELECT COUNT(*) FROM attendance WHERE day=? AND status='Present'",(date.today().isoformat(),)).fetchone()[0]
        }
        sql="""SELECT u.id,u.name,u.email,u.class_name,u.created_at,u.active,
          COUNT(DISTINCT a.id) attendance_count,
          COUNT(DISTINCT CASE WHEN a.status='Present' THEN a.id END) present_count,
          COUNT(DISTINCT CASE WHEN p.completed=1 THEN p.subject_id END) completed,
          (SELECT COUNT(*) FROM subjects) subject_total,
          COALESCE((SELECT ROUND(AVG(q.percentage),1) FROM quiz_results q WHERE q.user_id=u.id),0) quiz_avg,
          COALESCE((SELECT ROUND(AVG(v.percentage),1) FROM viva_results v WHERE v.user_id=u.id),0) viva_avg
          FROM users u LEFT JOIN attendance a ON a.user_id=u.id
          LEFT JOIN subject_progress p ON p.user_id=u.id
          WHERE u.role='student'"""
        args=[]
        if search:
            sql+=" AND (u.name LIKE ? OR u.email LIKE ? OR u.class_name LIKE ?)"
            args=[f"%{search}%"]*3
        sql+=" GROUP BY u.id ORDER BY u.created_at DESC LIMIT 250"
        students=c.execute(sql,args).fetchall()
        recent=c.execute("SELECT * FROM attendance ORDER BY id DESC LIMIT 10").fetchall()
        quiz_recent=c.execute("""SELECT q.*,u.name student_name FROM quiz_results q LEFT JOIN users u ON u.id=q.user_id ORDER BY q.id DESC LIMIT 8""").fetchall()
        announcements=c.execute("SELECT * FROM announcements ORDER BY id DESC LIMIT 5").fetchall()
        assignments=c.execute("SELECT * FROM assignments ORDER BY id DESC LIMIT 5").fetchall()
    return render_template("admin_dashboard.html",metrics=metrics,students=students,recent=recent,
        quiz_recent=quiz_recent,announcements=announcements,assignments=assignments,search=search)

@app.route("/admin/students/<int:user_id>")
@admin_required
def admin_student(user_id):
    with connect() as c:
        student=c.execute("SELECT * FROM users WHERE id=?",(user_id,)).fetchone()
        if not student: abort(404)
        subjects=c.execute("""SELECT s.name,COALESCE(p.completed,0) completed,p.updated_at
          FROM subjects s LEFT JOIN subject_progress p ON p.subject_id=s.id AND p.user_id=? ORDER BY s.name""",(user_id,)).fetchall()
        attendance=c.execute("SELECT * FROM attendance WHERE user_id=? ORDER BY day DESC,id DESC LIMIT 100",(user_id,)).fetchall()
        quizzes=c.execute("SELECT * FROM quiz_results WHERE user_id=? ORDER BY id DESC LIMIT 30",(user_id,)).fetchall()
        vivas=c.execute("SELECT * FROM viva_results WHERE user_id=? ORDER BY id DESC LIMIT 30",(user_id,)).fetchall()
        submissions=c.execute("""SELECT a.title,a.due_date,s.answer,s.submitted_at FROM submissions s
          JOIN assignments a ON a.id=s.assignment_id WHERE s.user_id=? ORDER BY s.submitted_at DESC""",(user_id,)).fetchall()
    return render_template("admin_student.html",student=student,subjects=subjects,attendance=attendance,quizzes=quizzes,vivas=vivas,submissions=submissions)

@app.route("/admin/subjects", methods=["GET","POST"])
@admin_required
def admin_subjects():
    if request.method=="POST":
        name=request.form.get("name","").strip()
        if name:
            with connect() as c:
                c.execute("INSERT INTO subjects(name,marks,difficulty,exam_date,topics,description,created_at) VALUES(?,?,?,?,?,?,?)",
                    (name,request.form.get("marks",100,type=int),request.form.get("difficulty",3,type=int),request.form.get("exam_date",""),request.form.get("topics",""),request.form.get("description",""),now()))
            flash("Subject added.", "success")
        return redirect(url_for("admin_subjects"))
    with connect() as c: rows=c.execute("SELECT * FROM subjects ORDER BY name").fetchall()
    return render_template("admin_subjects.html",rows=rows)

@app.post("/admin/subjects/<int:sid>/delete")
@admin_required
def admin_delete_subject(sid):
    with connect() as c: c.execute("DELETE FROM subjects WHERE id=?",(sid,))
    flash("Subject deleted.", "info")
    return redirect(url_for("admin_subjects"))

@app.route("/admin/assignments", methods=["GET","POST"])
@admin_required
def admin_assignments():
    if request.method=="POST":
        title=request.form.get("title","").strip()
        if title:
            with connect() as c:
                c.execute("INSERT INTO assignments(title,subject,description,due_date,created_at) VALUES(?,?,?,?,?)",
                    (title,request.form.get("subject",""),request.form.get("description",""),request.form.get("due_date",""),now()))
            flash("Assignment published.", "success")
        return redirect(url_for("admin_assignments"))
    with connect() as c:
        rows=c.execute("""SELECT a.*,COUNT(s.id) submissions FROM assignments a
          LEFT JOIN submissions s ON s.assignment_id=a.id GROUP BY a.id ORDER BY a.due_date""").fetchall()
    return render_template("admin_assignments.html",rows=rows)

@app.post("/admin/assignments/<int:aid>/delete")
@admin_required
def admin_delete_assignment(aid):
    with connect() as c: c.execute("DELETE FROM assignments WHERE id=?",(aid,))
    flash("Assignment deleted.", "info")
    return redirect(url_for("admin_assignments"))

@app.route("/admin/announcements", methods=["GET","POST"])
@admin_required
def admin_announcements():
    if request.method=="POST":
        title=request.form.get("title","").strip(); body=request.form.get("body","").strip()
        if title and body:
            with connect() as c:
                c.execute("INSERT INTO announcements(title,body,audience,created_at) VALUES(?,?,?,?)",
                    (title,body,request.form.get("audience","all"),now()))
            flash("Announcement published.", "success")
        return redirect(url_for("admin_announcements"))
    with connect() as c: rows=c.execute("SELECT * FROM announcements ORDER BY id DESC").fetchall()
    return render_template("admin_announcements.html",rows=rows)

@app.post("/admin/announcements/<int:aid>/delete")
@admin_required
def admin_delete_announcement(aid):
    with connect() as c: c.execute("DELETE FROM announcements WHERE id=?",(aid,))
    return redirect(url_for("admin_announcements"))

@app.route("/admin/attendance/export")
@admin_required
def admin_export_attendance():
    with connect() as c:
        rows=c.execute("SELECT id,name,role,class_name,day,status,marked,user_id FROM attendance ORDER BY day DESC,id DESC").fetchall()
    out=io.StringIO(); w=csv.writer(out)
    w.writerow(["ID","Name","Role","Class","Date","Status","Marked At","User ID"])
    for row in rows: w.writerow(list(row))
    response=make_response(out.getvalue())
    response.headers["Content-Type"]="text/csv; charset=utf-8"
    response.headers["Content-Disposition"]="attachment; filename=smartlearn-attendance.csv"
    return response

@app.route("/admin/reports")
@admin_required
def admin_reports():
    with connect() as c:
        quiz=c.execute("""SELECT COALESCE(topic,'Mixed') topic,COUNT(*) attempts,ROUND(AVG(percentage),1) avg
          FROM quiz_results GROUP BY topic ORDER BY attempts DESC""").fetchall()
        attendance=c.execute("""SELECT day,COUNT(*) total,SUM(status='Present') present
          FROM attendance GROUP BY day ORDER BY day DESC LIMIT 14""").fetchall()
        top=c.execute("""SELECT u.name,ROUND(AVG(q.percentage),1) avg FROM quiz_results q
          JOIN users u ON u.id=q.user_id GROUP BY u.id ORDER BY avg DESC LIMIT 10""").fetchall()
    return render_template("admin_reports.html",quiz=quiz,attendance=attendance,top=top)

@app.route("/health")
def health():
    return {"status":"ok","app":"Smart Learn AI Pro"}

init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT",5000)), debug=False)
