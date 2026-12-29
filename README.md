# University Portal (Student Management System)

A university portal built with Flask and SQLite, with a single-page web interface.

## Features
- Sign in for admin, teacher, student, accounts and exam roles
- Add, edit and delete students with unique roll numbers
- Online admission form, document upload and application tracking
- Fees, exams and teacher records
- Admin database backup, student CSV export and audit log
- Server-side validation and logging

## Technologies
Python, Flask, SQLite, HTML, CSS, JavaScript

## Installation
```
git clone <your-repository-url>
cd <repository-folder>
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
```

## Run
```
python app.py
```
Open http://127.0.0.1:5000. On Windows you can also double-click `start-server.bat`.

Demo logins (password `Pass@1234`): `admin`, `teacher1`, `student1`, `accounts`, `exam`.
The database and secret key are created automatically on first run.

## Tests
```
python -m unittest -v
```

## Project structure
```
app.py             Flask backend and database
index.html         Web interface
test_app.py        Unit tests
requirements.txt   Python dependencies
start-server.bat   Windows start script
CHANGES.md         Improvements made
```

## Limitations
This is a student project for local use, not for real student data.
- All demo accounts share one default password.
- Any signed-in staff role can save over the portal data.
- Uploading a document does not require sign in.

Author: Mehak Nawaz
