#!/usr/bin/env python3
"""National University portal: Flask backend + SQLite database.

    pip install flask
    python app.py            ->  http://127.0.0.1:5000

portal.db is created on first run. Data the portal edits (students, fees, marks,
attendance, admissions...) is saved in the `state` table, every save is recorded in
the `audit` table, and logins use hashed passwords with signed (JWT-style) tokens.
"""
import base64, contextlib, csv, hashlib, hmac, io, json, logging, re, secrets, sqlite3, sys, threading, time, webbrowser
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory

ROOT = Path(__file__).resolve().parent
DB = ROOT / "portal.db"
UPLOADS = ROOT / "uploads"
KEYFILE = ROOT / "secret.key"
DEFAULT_PW = "Pass@1234"
ROLE_USERS = [("admin", "Admin Office", "admin"), ("teacher1", "Sara Khan", "teacher"), ("student1", "Ali Hassan", "student"),
              ("accounts", "Accounts Officer", "accounts"), ("exam", "Exam Controller", "exam")]

logger = logging.getLogger("portal")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 14 * 1024 * 1024


# ------------------------------------------------------------ database
def rows(sql, *a):
    with contextlib.closing(sqlite3.connect(DB, timeout=10)) as c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(sql, a)]


def one(sql, *a):
    r = rows(sql, *a)
    return r[0] if r else None


def run(sql, *a):
    with contextlib.closing(sqlite3.connect(DB, timeout=10)) as c:
        cur = c.execute(sql, a)
        c.commit()
        return cur.lastrowid


def hpw(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 20000).hex()


def init_db():
    UPLOADS.mkdir(exist_ok=True)
    with contextlib.closing(sqlite3.connect(DB)) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, pw TEXT, role TEXT, name TEXT);
        CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY CHECK(id=1), version INT, json TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS pub_apps(id TEXT PRIMARY KEY, json TEXT);
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v INT);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts TEXT, user TEXT, role TEXT, action TEXT);""")
        c.commit()
    for u, n, r in ROLE_USERS:
        run("INSERT OR IGNORE INTO users(username,pw,role,name) VALUES(?,?,?,?)", u, hpw(DEFAULT_PW), r, n)


if not KEYFILE.exists():
    KEYFILE.write_text(secrets.token_hex(32))
SECRET = KEYFILE.read_bytes().strip()


# ------------------------------------------------------------ tokens
def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def sign(data):
    head, body = b64(b'{"alg":"HS256","typ":"JWT"}'), b64(json.dumps(data).encode())
    return f"{head}.{body}." + b64(hmac.new(SECRET, f"{head}.{body}".encode(), "sha256").digest())


def verify(tok):
    try:
        head, body, sig = tok.split(".")
        if not hmac.compare_digest(sig, b64(hmac.new(SECRET, f"{head}.{body}".encode(), "sha256").digest())):
            return None
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return data if data["exp"] > time.time() else None
    except Exception:
        return None


def auth(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **k):
            user = verify(request.headers.get("Authorization", "")[7:])
            if not user:
                return jsonify(error="Please sign in."), 401
            if roles and user["role"] not in roles:
                return jsonify(error="You do not have access to this."), 403
            request.user = user
            return fn(*a, **k)
        return wrapper
    return deco


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(user, role, action):
    run("INSERT INTO audit(ts,user,role,action) VALUES(?,?,?,?)", now(), user, role, action)


# ------------------------------------------------------------ state storage
def get_state():
    r = one("SELECT version,json FROM state WHERE id=1")
    return (r["version"], json.loads(r["json"])) if r else (0, None)


def write_state(version, st):
    assert version >= 1, "state version must be positive"
    assert isinstance(st, dict), "state must be a dictionary"
    with contextlib.closing(sqlite3.connect(DB, timeout=10)) as c:
        c.execute("INSERT INTO state(id,version,json,updated) VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                  "version=excluded.version, json=excluded.json, updated=excluded.updated", (version, json.dumps(st), now()))
        c.commit()


def validate_students(students):
    """Return an error message for the first bad student record, or None if all are valid.

    Each record looks like {"a": [roll, name, program, attendance, ...], "u": username}.
    """
    seen = set()
    for number, student in enumerate(students, start=1):
        record = student.get("a") if isinstance(student, dict) else None
        if not isinstance(record, list) or len(record) < 4:
            return f"Student #{number} is incomplete."
        roll, name = str(record[0]).strip(), str(record[1]).strip()
        if not roll or not name:
            return f"Student #{number} needs a roll number and a name."
        if roll.lower() in seen:
            return f"Duplicate roll number: {roll}"
        seen.add(roll.lower())
    return None


def changed_keys(old, new):
    """List the parts of the state that differ, e.g. ["students", "DB.fees"]."""
    assert isinstance(new, dict), "new state must be a dictionary"
    old = old or {}

    def differs(a, b):
        return json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True)

    changed = []
    for key, value in new.items():
        if key == "DB":
            old_db = old.get("DB") or {}
            changed += ["DB." + k for k in value if differs(value[k], old_db.get(k))]
        elif differs(value, old.get(key)):
            changed.append(key)
    return changed


def sync_users(st):
    """Every student and teacher in the saved data gets a login (default password)."""
    want = {}
    for s in st.get("students", []):
        if s.get("u"):
            want[s["u"].lower()] = (s["a"][1], "student")
    for t in (st.get("DB") or {}).get("teachers", []):
        if t.get("id"):
            want[t["id"].lower()] = (t.get("name", t["id"]), "teacher")
    for u, (name, role) in want.items():
        run("INSERT OR IGNORE INTO users(username,pw,role,name) VALUES(?,?,?,?)", u, hpw(DEFAULT_PW), role, name)
        run("UPDATE users SET name=? WHERE username=?", name, u)
    keep = {u for u, _, _ in ROLE_USERS if u != "student1"} | set(want)
    for r in rows("SELECT username,role FROM users WHERE role IN ('student','teacher')"):
        if r["username"] not in keep and r["username"] not in {u for u, _, _ in ROLE_USERS}:
            run("DELETE FROM users WHERE username=?", r["username"])


def bump_counter(st):
    n = int(((st or {}).get("DB") or {}).get("n") or 0)
    cur = one("SELECT v FROM kv WHERE k='app_n'")
    run("INSERT OR REPLACE INTO kv(k,v) VALUES('app_n',?)", max(n, cur["v"] if cur else 0))


# ------------------------------------------------------------ routes: pages and auth
@app.get("/")
def index():
    for name in ("index.html", "University_portal_advanced.html"):
        if (ROOT / name).exists():
            return send_file(ROOT / name)
    return "Put index.html next to app.py", 404


@app.after_request
def cors(resp):   # lets the page work even when opened straight from disk
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, OPTIONS"
    return resp


@app.get("/api/health")
def health():
    return jsonify(ok=True)


@app.post("/api/login")
def login():
    b = request.get_json(silent=True) or {}
    name, pw, role = str(b.get("username", "")).strip().lower(), str(b.get("password", "")), b.get("role")
    user = one("SELECT * FROM users WHERE username=?", name)
    if not user:   # students may sign in with their roll number
        _, st = get_state()
        for s in (st or {}).get("students", []):
            if s["a"][0].lower() == name and s.get("u"):
                user = one("SELECT * FROM users WHERE username=?", s["u"].lower())
    ok = user and hmac.compare_digest(hpw(pw, user["pw"].split("$")[0]), user["pw"]) and (not role or user["role"] == role)
    if not ok:
        logger.warning("Failed login for username %r", name)
        return jsonify(error="Wrong username, password or role."), 401
    log(user["username"], user["role"], "Signed in")
    tok = sign({"uid": user["id"], "user": user["username"], "role": user["role"], "name": user["name"], "exp": time.time() + 8 * 3600})
    return jsonify(token=tok, user={"name": user["name"], "role": user["role"]}, username=user["username"])


# ------------------------------------------------------------ routes: portal data
def own_student(st, username):
    for s in (st or {}).get("students", []):
        if str(s.get("u", "")).lower() == username:
            return s
    return None


def student_view(st, username):
    """A student only receives their own record, fees and re-check requests."""
    me = own_student(st, username)
    roll = me["a"][0] if me else None
    v = json.loads(json.dumps(st))
    v["students"], v["applicants"], v["att"] = ([me] if me else []), [], {}
    d = v.setdefault("DB", {})
    d["fees"] = {k: x for k, x in (d.get("fees") or {}).items() if k == roll}
    d["mails"], d["sal"] = [], {}
    v["rech"] = [r for r in v.get("rech", []) if r and r[0] == roll]
    return v


@app.get("/api/state")
@auth()
def state_get():
    v, st = get_state()
    pubs = [json.loads(p["json"]) for p in rows("SELECT json FROM pub_apps")]
    if st is None:
        return jsonify(version=v, state=None, pending=pubs)
    if pubs:   # applications submitted from the login page join the merit list
        have = {a[5] for a in st.get("applicants", [])}
        st.setdefault("applicants", []).extend(a for a in pubs if a[5] not in have)
        run("DELETE FROM pub_apps")
        v += 1
        write_state(v, st)
    if request.user["role"] == "student":
        st = student_view(st, request.user["user"])
    return jsonify(version=v, state=st)


@app.put("/api/state")
@auth()
def state_put():
    b = request.get_json(silent=True) or {}
    new = b.get("state")
    if not isinstance(new, dict) or not isinstance(new.get("students"), list):
        return jsonify(error="Invalid data."), 400
    v, old = get_state()
    if b.get("version") != v:
        logger.warning("Save rejected for %s: old version", request.user["user"])
        return jsonify(error="Data changed elsewhere.", version=v), 409
    if request.user["role"] == "student":   # students may only add their own re-check requests
        me = own_student(old, request.user["user"])
        if not old or not me:
            return jsonify(error="You do not have access to this."), 403
        roll = me["a"][0]
        mine = [r for r in new.get("rech", []) if isinstance(r, list) and r and r[0] == roll]
        new = json.loads(json.dumps(old))
        new["rech"] = [r for r in old.get("rech", []) if r[0] != roll] + mine
    else:
        error = validate_students(new["students"])
        if error:
            logger.warning("Save rejected for %s: %s", request.user["user"], error)
            return jsonify(error=error), 400
    changed = changed_keys(old, new)
    write_state(v + 1, new)
    sync_users(new)
    bump_counter(new)
    ids = [a[5] for a in new.get("applicants", [])]
    for i in ids:
        run("DELETE FROM pub_apps WHERE id=?", i)
    logger.info("State saved: version %s, %d students", v + 1, len(new["students"]))
    if changed:
        log(request.user["user"], request.user["role"], "Saved: " + ", ".join(changed)[:300])
    return jsonify(version=v + 1)


# ------------------------------------------------------------ routes: public admission pages
@app.get("/api/next-id")
def next_id():
    _, st = get_state()
    cur = one("SELECT v FROM kv WHERE k='app_n'")
    n = max(int(((st or {}).get("DB") or {}).get("n") or 0), cur["v"] if cur else 1045)
    run("INSERT OR REPLACE INTO kv(k,v) VALUES('app_n',?)", n + 1)
    return jsonify(id=f"RU-APP-{n}")


@app.post("/api/apply")
def apply():
    row = (request.get_json(silent=True) or {}).get("row")
    ok = (isinstance(row, list) and len(row) >= 10 and isinstance(row[0], str) and row[0].strip()
          and isinstance(row[1], (int, float)) and 0 <= row[1] <= 100 and re.fullmatch(r"RU-APP-\d+", str(row[5])))
    if not ok or len(json.dumps(row)) > 20000:
        return jsonify(error="Invalid application."), 400
    _, st = get_state()
    if one("SELECT 1 x FROM pub_apps WHERE id=?", row[5]) or any(a[5] == row[5] for a in (st or {}).get("applicants", [])):
        return jsonify(error="This application ID already exists."), 409
    row[7] = "Under review"
    run("INSERT INTO pub_apps(id,json) VALUES(?,?)", row[5], json.dumps(row))
    log("applicant", "public", f"New application {row[5]}")
    return jsonify(ok=True)


@app.get("/api/track/<aid>")
def track(aid):
    aid = aid.strip().lower()
    _, st = get_state()
    pool = list((st or {}).get("applicants", [])) + [json.loads(p["json"]) for p in rows("SELECT json FROM pub_apps")]
    for a in pool:
        if str(a[5]).lower() == aid:
            return jsonify(a[:10])
    return jsonify(error="Not found."), 404


@app.post("/api/upload")
def upload():
    f = request.files.get("file")
    ext = Path(f.filename or "").suffix.lower() if f else ""
    if not f or ext not in (".jpg", ".jpeg", ".png", ".pdf"):
        return jsonify(error="Only JPG, PNG or PDF files."), 400
    name = secrets.token_hex(10) + ext
    f.save(UPLOADS / name)
    if (UPLOADS / name).stat().st_size > 5 * 1024 * 1024:
        (UPLOADS / name).unlink()
        return jsonify(error="File is over 5 MB."), 400
    return jsonify(url="/uploads/" + name, name=f.filename)


@app.get("/uploads/<path:name>")
def uploaded(name):
    return send_from_directory(UPLOADS, name)


# ------------------------------------------------------------ routes: admin tools
@app.get("/api/backup")
@auth("admin")
def backup():
    return send_file(DB, as_attachment=True, download_name="portal-backup.db")


@app.get("/api/export/students.csv")
@auth("admin")
def export_students():
    _, st = get_state()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Roll no", "Name", "Program", "Email", "Department", "Attendance %"])
    for s in (st or {}).get("students", []):
        a = s["a"]
        w.writerow([a[0], a[1], a[2], a[4] if len(a) > 4 else "", (s.get("pf") or {}).get("dept", ""), a[3]])
    log(request.user["user"], "admin", "Exported students CSV")
    return app.response_class(out.getvalue(), mimetype="text/csv")


@app.get("/api/audit")
@auth("admin")
def audit():
    return jsonify(rows("SELECT ts,user,role,action FROM audit ORDER BY id DESC LIMIT 80"))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    init_db()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
