import secrets
import sqlite3
from pathlib import Path

from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)  # new key on each restart, so users log in again
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
DB = Path(__file__).with_name("mystery.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cases(id INTEGER PRIMARY KEY, title TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
  difficulty TEXT NOT NULL, summary TEXT NOT NULL, culprit_name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS suspects(id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
  name TEXT NOT NULL, role TEXT NOT NULL, alibi TEXT NOT NULL, status TEXT NOT NULL, avatar TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS clues(id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
  title TEXT NOT NULL, category TEXT NOT NULL, description TEXT NOT NULL, icon TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS verdicts(id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
  detective_name TEXT NOT NULL, suspect_choice TEXT NOT NULL, motive TEXT NOT NULL,
  is_correct INTEGER NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""

# (title, code, difficulty, summary, culprit, suspects, clues)
SEED = [
    ("The Quantum Heist", "QH-101", "Hard",
     "A prototype quantum chip vanished from a sealed lab during a 9-minute power dip.", "Dr. Lena Voss",
     [("Dr. Lena Voss", "Lead physicist", "I was in the cafeteria from 9 pm until the lights came back.", "👩‍🔬"),
      ("Marcus Hale", "Night guard", "I was resetting the breaker in the basement.", "💂"),
      ("Priya Nair", "Lab intern", "I left at 7 pm and took the last shuttle.", "🧑‍💻")],
     [("Cafeteria shutter log", "Records", "The cafeteria was locked at 8 pm and stayed shut all night.", "🔒"),
      ("Cryo-glove print", "Forensic", "Frost-resistant fibres on the vault handle match gloves issued only to physicists.", "🧤"),
      ("Scheduled power dip", "Digital", "The outage was queued hours earlier from a senior research account.", "⚡")]),
    ("Midnight at the Museum", "MM-202", "Medium",
     "The Star of Kollam sapphire was swapped for glass between two guard rounds.", "Felix Orman",
     [("Felix Orman", "Restoration expert", "I was at home all evening with a migraine.", "🧑‍🎨"),
      ("Ada Quill", "Curator", "I was hosting donors in the east wing until 1 am.", "👩‍💼"),
      ("Tom Reyes", "Guard", "I walked my rounds at 11 and 1, as always.", "👮")],
     [("Badge reader", "Digital", "A restoration pass opened the workshop door at 11:40 pm.", "🪪"),
      ("Fresh resin", "Forensic", "The glass replica is set with conservation resin that is still tacky.", "🧪"),
      ("Donor photos", "Photo", "Time-stamped pictures show Ada with guests from 10:30 pm to 1 am.", "📷")]),
    ("The Ghost Signal", "GS-303", "Hard",
     "A dead lighthouse frequency began broadcasting false coordinates, stranding a cargo ship.", "Ines Duarte",
     [("Ines Duarte", "Radio engineer", "I was asleep. I sold my transmitter last year.", "👩‍🔧"),
      ("Captain Rook", "Ship master", "I followed the coordinates I was given.", "🧔"),
      ("Owen Pike", "Harbour clerk", "I was at the quiz night at the Anchor.", "🧑‍💼")],
     [("Signature hum", "Audio", "The broadcast carries a 62 Hz hum typical of one hand-built transmitter.", "📻"),
      ("No sale record", "Records", "No buyer or payment exists for the transmitter said to be sold.", "🧾"),
      ("Quiz scoresheet", "Witness", "Owen's team signed in at 8 pm and left after midnight.", "📝")]),
    ("Venom in the Penthouse", "VP-404", "Medium",
     "A tech heiress was found poisoned after a private dinner for three guests.", "Julian Cross",
     [("Julian Cross", "Business partner", "I never went near the kitchen.", "🤵"),
      ("Mei Tan", "Private chef", "I plated dessert and left at 9:30 pm.", "👩‍🍳"),
      ("Sofia Berg", "Sister", "I was on the balcony taking a long call.", "👩")],
     [("Saffron on a cuff", "Forensic", "Julian's shirt cuff carries saffron, used only in the kitchen that night.", "🧵"),
      ("Phone records", "Digital", "Sofia's call lasted 40 unbroken minutes.", "📱"),
      ("Buyout draft", "Document", "A contract removing Julian from the company was due to be signed next day.", "📄")]),
    ("Vanishing Ledger", "VL-505", "Easy",
     "The only paper ledger proving a charity fraud disappeared from a locked office.", "Gordon Blake",
     [("Gordon Blake", "Treasurer", "I lost my office key weeks ago.", "👨‍💼"),
      ("Nadia Ferro", "Auditor", "I was on a train to the city.", "🕵️‍♀️"),
      ("Sam Okoro", "Volunteer", "I locked the front door and went home.", "🙋")],
     [("Key in use", "Records", "Gordon's key fob opened the office on the night of the theft.", "🔑"),
      ("Train ticket", "Document", "Nadia's ticket was scanned on board 60 km away.", "🎫"),
      ("Shredder strips", "Forensic", "Ledger-ruled paper strips were found in the treasurer's home recycling.", "🗑️")]),
]
STATUSES = ["Person of interest", "Under review", "Questioned"]


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error):
    if "db" in g:
        g.pop("db").close()


def insert_case(con, case, suspects, clues):
    case_id = con.execute(
        "INSERT INTO cases(title,code,difficulty,summary,culprit_name) VALUES(?,?,?,?,?)", case
    ).lastrowid
    con.executemany("INSERT INTO suspects(case_id,name,role,alibi,status,avatar) VALUES(?,?,?,?,?,?)",
                    [(case_id, *s) for s in suspects])
    con.executemany("INSERT INTO clues(case_id,title,category,description,icon) VALUES(?,?,?,?,?)",
                    [(case_id, *c) for c in clues])
    return case_id


def init_db():
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    with con:
        if not con.execute("SELECT 1 FROM cases LIMIT 1").fetchone():
            for *case, suspects, clues in SEED:
                rows = [(n, r, a, STATUSES[i], av) for i, (n, r, a, av) in enumerate(suspects)]
                insert_case(con, case, rows, clues)
    con.close()


@app.before_request
def require_login():
    if request.endpoint in ("login", "static"):
        return None
    if db().execute("SELECT 1 FROM users WHERE username=?", (session.get("user"),)).fetchone():
        return None
    session.clear()
    if request.path.startswith("/api/"):
        return jsonify(error="Please log in first."), 401
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = db().execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if request.form.get("action") == "register":
            if not username or len(password) < 6:
                error = "Enter a username and a password of at least 6 characters."
            elif user:
                error = "That username is taken."
            else:
                with db() as con:
                    con.execute("INSERT INTO users(username,password_hash) VALUES(?,?)",
                                (username, generate_password_hash(password)))
                session["user"] = username
                return redirect(url_for("index"))
        elif user and check_password_hash(user["password_hash"], password):
            session["user"] = username
            return redirect(url_for("index"))
        else:
            error = "Wrong username or password."
    return render_template("login.html", error=error)


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.context_processor
def nav_context():
    return {"nav_id": request.args.get("case_id", type=int)}


def case_page(template, table):
    cases = db().execute("SELECT id,title,code,difficulty,summary FROM cases ORDER BY id").fetchall()
    wanted = request.args.get("case_id", type=int)
    case = next((c for c in cases if wanted is None or c["id"] == wanted), None)
    if case is None:
        abort(404)
    query = {"suspects": "SELECT * FROM suspects WHERE case_id=? ORDER BY id",
             "clues": "SELECT * FROM clues WHERE case_id=? ORDER BY id"}
    data = {name: db().execute(query[name], (case["id"],)).fetchall() for name in {table, "suspects"}}
    return render_template(template, cases=cases, case=case, nav_id=case["id"], **data)


@app.get("/")
def index():
    return case_page("index.html", "clues")


@app.get("/suspects")
def suspects():
    return case_page("suspects.html", "suspects")


@app.get("/solved-cases")
def solved_cases():
    rows = db().execute("SELECT v.*, c.title FROM verdicts v JOIN cases c ON c.id=v.case_id "
                        "ORDER BY v.id DESC").fetchall()
    return render_template("verdicts.html", verdicts=rows)


@app.post("/solved-cases/<int:verdict_id>/delete")
def delete_verdict(verdict_id):
    if verdict_id >= 2**63:
        abort(404)
    with db() as con:
        if not con.execute("DELETE FROM verdicts WHERE id=?", (verdict_id,)).rowcount:
            abort(404)
    return redirect(url_for("solved_cases", case_id=request.args.get("case_id", type=int)))


@app.route("/add-case", methods=["GET", "POST"])
def add_case():
    errors = []
    if request.method == "POST":
        def val(key):
            return request.form.get(key, "").strip()

        case = [val(k) for k in ("title", "code", "difficulty", "summary", "culprit_name")]
        if not all(case):
            errors.append("Fill in every case detail, including the culprit.")
        if case[2] and case[2] not in ("Easy", "Medium", "Hard"):
            errors.append("Difficulty must be Easy, Medium or Hard.")

        def rows(prefix, fields, label):
            found = []
            for i in range(1, 4):
                row = [val(f"{prefix}{i}_{f}") for f in fields]
                if all(row[:-1]):
                    found.append(row)
                elif any(row[:-1]):
                    errors.append(f"{label} {i} is incomplete. Fill every field or clear the row.")
            return found

        people = rows("s", ("name", "role", "alibi", "avatar"), "Suspect")
        clues = rows("c", ("title", "category", "description", "icon"), "Clue")
        names = [p[0] for p in people]
        if len(people) < 2:
            errors.append("Add at least 2 suspects.")
        if len(set(n.lower() for n in names)) != len(names):
            errors.append("Suspect names must be different.")
        if not clues:
            errors.append("Add at least 1 clue.")
        # Ignore capitals and extra spaces, then save the suspect's own spelling
        def simple(text):
            return " ".join(text.split()).lower()

        case[4] = next((n for n in names if simple(n) == simple(case[4])), case[4])
        if case[4] and case[4] not in names:
            errors.append("The culprit must be one of the suspect names.")
        if db().execute("SELECT 1 FROM cases WHERE code=?", (case[1],)).fetchone():
            errors.append("That case code is already in use.")

        if not errors:
            try:
                with db() as con:
                    new_id = insert_case(
                        con, case,
                        [(n, r, a, STATUSES[i % 3], av or "🕵️") for i, (n, r, a, av) in enumerate(people)],
                        [(t, cat, d, icon or "🔎") for t, cat, d, icon in clues])
                return redirect(url_for("index", case_id=new_id))
            except sqlite3.IntegrityError:
                errors.append("That case code is already in use.")
    return render_template("add_case.html", errors=errors, form=request.form), 400 if errors else 200


@app.post("/api/deduce")
def deduce():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Send a JSON object."), 400
    case_id = data.get("case_id")
    fields = [data.get(k) for k in ("detective_name", "suspect_choice", "motive")]
    if type(case_id) is not int or not 0 < case_id < 2**63 or not all(
            isinstance(f, str) and f.strip() for f in fields):
        return jsonify(error="Enter your name, choose a suspect and explain the motive."), 400
    name, choice, motive = (f.strip() for f in fields)
    if len(name) > 60 or len(motive) > 1000:
        return jsonify(error="Name is limited to 60 characters and motive to 1000."), 400
    case = db().execute("SELECT culprit_name FROM cases WHERE id=?", (case_id,)).fetchone()
    if not case:
        return jsonify(error="Case not found."), 404
    if not db().execute("SELECT 1 FROM suspects WHERE case_id=? AND name=?", (case_id, choice)).fetchone():
        return jsonify(error="That suspect is not part of this case."), 400
    correct = choice == case["culprit_name"]
    with db() as con:
        con.execute("INSERT INTO verdicts(case_id,detective_name,suspect_choice,motive,is_correct) "
                    "VALUES(?,?,?,?,?)", (case_id, name, choice, motive, int(correct)))
    return jsonify(correct=correct, result="CASE SOLVED 🏆" if correct else "INCORRECT THEORY ❌")


init_db()

if __name__ == "__main__":
    app.run(port=5000, debug=True)
