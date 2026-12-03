# Smart Learn AI Pro

A polished Flask + SQLite learning-management platform for students and administrators. This version upgrades the uploaded starter project and includes a database migration path that keeps the older SQLite tables and their records.

## Features

### Student workspace
- Student registration and login with Werkzeug password hashing
- Personal dashboard with quiz, viva, attendance and subject-progress snapshots
- Offline AI Teacher demo with curated explanations for Python, Java, AI, ML, HTML, CSS, SQL, databases, networks and operating systems
- Topic-filtered MCQ practice with instant scoring, answer review and saved history
- Viva practice with a basic keyword checklist and saved history
- Subject completion tracker
- Personal study goals and weekly timetable
- Student attendance history
- Private revision notes (create and delete)
- Assignment list and student submissions
- Personal reports

### Admin console
- Separate admin sign-in at `/admin/login`
- Dashboard with student, subject, attendance and quiz metrics
- Searchable student directory
- Individual student profile: attendance, subject completion, quiz/viva history and assignment submissions
- Subject/course management
- Assignment publishing and submission counts
- Announcements
- Attendance CSV export
- Topic and attendance analytics

### Database
- SQLite database auto-created as `smart_learn.db`
- Existing tables from the uploaded project are retained and upgraded with missing columns
- New tables for users, subject progress, notes, announcements, assignments, submissions and goals
- Passwords are stored as hashes, not plaintext
- New student activity is linked to the signed-in student account

## Run on Windows

1. Install **Python 3.11 or 3.12** from https://www.python.org/downloads/ and enable **Add Python to PATH**.
2. Extract the ZIP.
3. Open PowerShell inside the `Smart_Learn_AI_Pro` folder.
4. Run:

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
$env:SECRET_KEY = "replace-with-a-long-random-secret"
$env:ADMIN_USERNAME = "admin"
$env:ADMIN_PASSWORD = "Create-A-Strong-Unique-Password"
python app.py
```

If `py -3.12` is unavailable, use `py -m venv .venv` with an installed supported Python version.

Open:
- Website: http://127.0.0.1:5000
- Student registration: http://127.0.0.1:5000/register
- Admin login: http://127.0.0.1:5000/admin/login
- Admin dashboard: http://127.0.0.1:5000/admin
- Health check: http://127.0.0.1:5000/health

Default local admin login if environment variables are not set:
- Username: `admin`
- Password: `ChangeMe@12345`

**Change this immediately before sharing or deploying.** Never commit secrets or a production database to a public GitHub repository.

## Render deployment

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`
- Add environment variables: `SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`
- For a real deployment with ongoing student records, connect a managed PostgreSQL database and configure a production database adapter, or use a persistent disk with a suitable SQLite deployment. Render's free web service filesystem is ephemeral; local SQLite data can be lost on restart/redeploy.

## AI feature status — read this

This project contains useful **AI-style learning features**, but it is not yet a fully generative AI platform:
- AI Teacher: offline curated knowledge base + topic matching (not an LLM)
- Smart quiz: curated MCQ bank + topic filter + scoring
- Viva Examiner: basic keyword checklist (not semantic assessment)
- Learning insights: based on saved quiz and progress records; it does not train a machine-learning model

To make the AI Teacher truly generative, add a secure server-side connection to an AI provider and store its API key only in environment variables. To add semantic viva scoring, use an LLM or a separately validated NLP model. Do not put private API keys in browser JavaScript.

## Existing database and older records

Put your existing `smart_learn.db` file in this project folder before the first run, or set `DATABASE_PATH` to its location. The app adds missing columns and new tables without dropping the older tables. Existing historical attendance/quiz/viva records that do not contain a student account ID remain unlinked; they are not guessed or assigned to new accounts. New records created after student sign-in are linked to the correct student.

**Back up your original `.db` file before upgrading.** This project ZIP intentionally does not overwrite your uploaded database file.

## Important production checklist

- Set a long random `SECRET_KEY`.
- Change the admin username/password.
- Use HTTPS.
- Use PostgreSQL or persistent storage for production student records.
- Add CSRF protection, rate limiting, password reset, email verification and audit logs before opening this to a large public audience.
- Attendance is manually recorded, not biometric or GPS-verified.
- This starter is an academic project foundation, not a certified institutional SIS.
