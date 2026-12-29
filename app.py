#!/usr/bin/env python3
"""Local fitness log editor: SQLite + lesson-by-lesson correction UI."""

import json
import sqlite3
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB_PATH = DATA / "fitness.sqlite"
JSON_PATH = DATA / "cycle-1.json"
HOST = "0.0.0.0"
PORT = 5050

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS notebooks (
  id INTEGER PRIMARY KEY,
  folder TEXT NOT NULL UNIQUE,
  title TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY,
  cycle INTEGER NOT NULL DEFAULT 1,
  lesson INTEGER NOT NULL,
  date TEXT,
  theme TEXT,
  theme_note TEXT,
  session_note TEXT,
  source_file TEXT,
  UNIQUE(cycle, lesson)
);

CREATE TABLE IF NOT EXISTS exercises (
  id INTEGER PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  target TEXT,
  weight_kg REAL,
  weight_lb REAL,
  reps TEXT,
  reps_scheme TEXT,
  sets INTEGER,
  band TEXT,
  work TEXT,
  rest TEXT,
  grip TEXT,
  phase TEXT,
  superset TEXT,
  note TEXT,
  skipped INTEGER NOT NULL DEFAULT 0,
  uncertain INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS attendance (
  id INTEGER PRIMARY KEY,
  cycle INTEGER NOT NULL DEFAULT 1,
  date TEXT NOT NULL,
  time TEXT
);

CREATE INDEX IF NOT EXISTS idx_exercises_session ON exercises(session_id, seq);
"""


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    migrate(conn)
    return conn


def migrate(conn):
    cols = {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
    if "notebook_id" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN notebook_id INTEGER")
    if "source_page" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN source_page INTEGER")
    if "reviewed_at" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN reviewed_at TEXT")
    if "created_at" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN created_at TEXT")
    if "updated_at" not in cols:
        conn.execute("ALTER TABLE sessions ADD COLUMN updated_at TEXT")
    conn.execute("UPDATE sessions SET created_at = datetime('now', 'localtime') WHERE created_at IS NULL")
    conn.execute("UPDATE sessions SET updated_at = created_at WHERE updated_at IS NULL")
    conn.execute(
        "INSERT OR IGNORE INTO notebooks (id, folder, title) VALUES (1, '1', '笔记 1')"
    )
    conn.execute("UPDATE sessions SET notebook_id = 1 WHERE notebook_id IS NULL")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sessions_notebook ON sessions(notebook_id, lesson)"
    )
    conn.commit()


def insert_exercise(conn, session_id, seq, ex):
    scheme = ex.get("reps_scheme")
    reps = ex.get("reps")
    if reps is None and scheme:
        reps = "+".join(str(x) for x in scheme)
    elif reps is None:
        reps = ""
    else:
        reps = str(reps)
    conn.execute(
        """
        INSERT INTO exercises (
          session_id, seq, name, target, weight_kg, weight_lb, reps, reps_scheme,
          sets, band, work, rest, grip, phase, superset, note, skipped, uncertain
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            seq,
            ex.get("name") or "",
            ex.get("target"),
            ex.get("weight_kg"),
            ex.get("weight_lb"),
            reps,
            json.dumps(scheme, ensure_ascii=False) if scheme else None,
            ex.get("sets"),
            ex.get("band"),
            ex.get("work"),
            ex.get("rest"),
            ex.get("grip"),
            ex.get("phase"),
            ex.get("superset"),
            ex.get("note"),
            1 if ex.get("skipped") else 0,
            1 if ex.get("uncertain") else 0,
        ),
    )


def upsert_notebook(folder, title, attendance, sessions, replace=True):
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO notebooks (folder, title) VALUES (?, ?) ON CONFLICT(folder) DO UPDATE SET title = excluded.title",
            (str(folder), title),
        )
        notebook_id = conn.execute(
            "SELECT id FROM notebooks WHERE folder = ?", (str(folder),)
        ).fetchone()[0]
        if replace:
            ids = [
                row[0]
                for row in conn.execute(
                    "SELECT id FROM sessions WHERE notebook_id = ?", (notebook_id,)
                )
            ]
            for sid in ids:
                conn.execute("DELETE FROM exercises WHERE session_id = ?", (sid,))
            conn.execute("DELETE FROM sessions WHERE notebook_id = ?", (notebook_id,))
            conn.execute("DELETE FROM attendance WHERE cycle = ?", (notebook_id,))
        for row in attendance or []:
            conn.execute(
                "INSERT INTO attendance (cycle, date, time) VALUES (?, ?, ?)",
                (notebook_id, row.get("date"), row.get("time")),
            )
        for session in sessions or []:
            cur = conn.execute(
                """
                INSERT INTO sessions (
                  cycle, notebook_id, lesson, date, theme, theme_note, session_note, source_file, source_page,
                  created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', 'localtime'), datetime('now', 'localtime'))
                """,
                (
                    notebook_id,
                    notebook_id,
                    session["lesson"],
                    session.get("date"),
                    session.get("theme"),
                    session.get("theme_note"),
                    session.get("session_note"),
                    session.get("source") or session.get("source_file"),
                    session.get("source_page") or session.get("page"),
                ),
            )
            session_id = cur.lastrowid
            for seq, ex in enumerate(session.get("exercises") or [], start=1):
                insert_exercise(conn, session_id, seq, ex)
        conn.commit()
        n = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE notebook_id = ?", (notebook_id,)
        ).fetchone()[0]
        print(f"notebook {folder}: {n} sessions")
        return notebook_id
    finally:
        conn.close()


def import_json():
    payload = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    upsert_notebook(
        folder="1",
        title="笔记 1",
        attendance=payload.get("attendance") or [],
        sessions=payload.get("sessions") or [],
        replace=True,
    )


def import_notebook_file(path):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    upsert_notebook(
        folder=str(payload.get("folder")),
        title=payload.get("title") or f"笔记 {payload.get('folder')}",
        attendance=payload.get("attendance") or [],
        sessions=payload.get("sessions") or [],
        replace=True,
    )


def session_to_dict(row):
    folder = None
    if "folder" in row.keys():
        folder = row["folder"]
    return {
        "id": row["id"],
        "notebook_id": row["notebook_id"] if "notebook_id" in row.keys() else row["cycle"],
        "folder": folder,
        "lesson": row["lesson"],
        "date": row["date"],
        "theme": row["theme"],
        "theme_note": row["theme_note"],
        "session_note": row["session_note"],
        "source_file": row["source_file"],
        "source_page": row["source_page"] if "source_page" in row.keys() else None,
        "reviewed": bool(row["reviewed_at"]) if "reviewed_at" in row.keys() else False,
        "reviewed_at": row["reviewed_at"] if "reviewed_at" in row.keys() else None,
        "created_at": row["created_at"] if "created_at" in row.keys() else None,
        "updated_at": row["updated_at"] if "updated_at" in row.keys() else None,
    }


def exercise_to_dict(row):
    scheme = None
    if row["reps_scheme"]:
        try:
            scheme = json.loads(row["reps_scheme"])
        except json.JSONDecodeError:
            scheme = None
    return {
        "id": row["id"],
        "seq": row["seq"],
        "name": row["name"],
        "target": row["target"],
        "weight_kg": row["weight_kg"],
        "weight_lb": row["weight_lb"],
        "reps": row["reps"],
        "reps_scheme": scheme,
        "sets": row["sets"],
        "band": row["band"],
        "work": row["work"],
        "rest": row["rest"],
        "grip": row["grip"],
        "phase": row["phase"],
        "superset": row["superset"],
        "note": row["note"],
        "skipped": bool(row["skipped"]),
        "uncertain": bool(row["uncertain"]),
    }


def list_notebooks():
    conn = connect()
    try:
        rows = conn.execute(
            """
            SELECT n.id, n.folder, n.title,
                   COUNT(s.id) AS session_count,
                   SUM(CASE WHEN s.reviewed_at IS NOT NULL THEN 1 ELSE 0 END) AS reviewed_count
            FROM notebooks n
            LEFT JOIN sessions s ON s.notebook_id = n.id
            GROUP BY n.id
            ORDER BY CAST(n.folder AS INTEGER), n.id
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def list_sessions(notebook_id=None):
    conn = connect()
    try:
        sql = """
            SELECT s.*, n.folder,
                   (SELECT COUNT(*) FROM exercises e WHERE e.session_id = s.id) AS exercise_count,
                   (SELECT COUNT(*) FROM exercises e WHERE e.session_id = s.id AND e.uncertain = 1) AS uncertain_count
            FROM sessions s
            LEFT JOIN notebooks n ON n.id = s.notebook_id
        """
        params = []
        if notebook_id is not None:
            sql += " WHERE s.notebook_id = ?"
            params.append(notebook_id)
        sql += " ORDER BY s.date, s.lesson"
        rows = conn.execute(sql, params).fetchall()
        out = []
        for row in rows:
            item = session_to_dict(row)
            item["exercise_count"] = row["exercise_count"]
            item["uncertain_count"] = row["uncertain_count"]
            out.append(item)
        return out
    finally:
        conn.close()


def get_session(lesson):
    conn = connect()
    try:
        row = conn.execute(
            """
            SELECT s.*, n.folder
            FROM sessions s
            LEFT JOIN notebooks n ON n.id = s.notebook_id
            WHERE s.lesson = ?
            """,
            (lesson,),
        ).fetchone()
        if not row:
            return None
        session = session_to_dict(row)
        exercises = conn.execute(
            "SELECT * FROM exercises WHERE session_id = ? ORDER BY seq, id",
            (row["id"],),
        ).fetchall()
        session["exercises"] = [exercise_to_dict(ex) for ex in exercises]
        return session
    finally:
        conn.close()


def save_session(lesson, payload):
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id FROM sessions WHERE lesson = ?", (lesson,)
        ).fetchone()
        if not row:
            raise KeyError(f"lesson {lesson} not found")
        session_id = row["id"]
        conn.execute(
            """
            UPDATE sessions
            SET date = ?, theme = ?, theme_note = ?, session_note = ?, source_file = ?,
                reviewed_at = datetime('now', 'localtime'),
                updated_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (
                payload.get("date"),
                payload.get("theme"),
                payload.get("theme_note"),
                payload.get("session_note"),
                payload.get("source_file"),
                session_id,
            ),
        )
        conn.execute("DELETE FROM exercises WHERE session_id = ?", (session_id,))
        for seq, ex in enumerate(payload.get("exercises") or [], start=1):
            scheme = ex.get("reps_scheme")
            if isinstance(scheme, str) and scheme.strip():
                try:
                    scheme = json.loads(scheme)
                except json.JSONDecodeError:
                    scheme = [p.strip() for p in scheme.replace("，", "+").split("+") if p.strip()]
            insert_exercise(conn, session_id, seq, {
                **ex,
                "reps_scheme": scheme,
                "target": empty_to_none(ex.get("target")),
                "weight_kg": to_float(ex.get("weight_kg")),
                "weight_lb": to_float(ex.get("weight_lb")),
                "reps": empty_to_none(ex.get("reps")),
                "sets": to_int(ex.get("sets")),
                "band": empty_to_none(ex.get("band")),
                "work": empty_to_none(ex.get("work")),
                "rest": empty_to_none(ex.get("rest")),
                "grip": empty_to_none(ex.get("grip")),
                "phase": empty_to_none(ex.get("phase")),
                "superset": empty_to_none(ex.get("superset")),
                "note": empty_to_none(ex.get("note")),
            })
        conn.commit()
        return get_session(lesson)
    finally:
        conn.close()


def empty_to_none(value):
    if value is None:
        return None
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


def to_float(value):
    value = empty_to_none(value)
    if value is None:
        return None
    return float(value)


def to_int(value):
    value = empty_to_none(value)
    if value is None:
        return None
    return int(float(value))


def read_json_body(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    raw = handler.rfile.read(length) if length else b"{}"
    return json.loads(raw.decode("utf-8") or "{}")


def send_json(handler, payload, status=200):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/" or parsed.path == "/index.html":
            return self._send_file(ROOT / "static" / "index.html", "text/html; charset=utf-8")
        if parsed.path == "/api/notebooks":
            return send_json(self, list_notebooks())
        if parsed.path == "/api/sessions":
            qs = parse_qs(parsed.query)
            notebook = qs.get("notebook", [None])[0]
            notebook_id = int(notebook) if notebook else None
            return send_json(self, list_sessions(notebook_id))
        if parsed.path.startswith("/api/sessions/"):
            lesson = parsed.path.rsplit("/", 1)[-1]
            session = get_session(int(lesson))
            if not session:
                return send_json(self, {"error": "not found"}, 404)
            return send_json(self, session)
        if parsed.path.startswith("/scans/"):
            rel = parsed.path[len("/scans/") :]
            parts = Path(rel).parts
            if len(parts) != 2 or not parts[0].isdigit() or Path(parts[1]).suffix.lower() != ".pdf":
                self.send_error(404)
                return
            path = (ROOT / parts[0] / parts[1]).resolve()
            if ROOT not in path.parents or not path.exists():
                self.send_error(404)
                return
            return self._send_file(path, "application/pdf")
        return super().do_GET()

    def do_PUT(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/sessions/"):
            lesson = int(parsed.path.rsplit("/", 1)[-1])
            try:
                saved = save_session(lesson, read_json_body(self))
            except KeyError:
                return send_json(self, {"error": "not found"}, 404)
            except (TypeError, ValueError) as err:
                return send_json(self, {"error": str(err)}, 400)
            return send_json(self, saved)
        self.send_error(404)

    def _send_file(self, path, content_type):
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve():
    connect().close()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"fitness editor http://{HOST}:{PORT}")
    httpd.serve_forever()


if __name__ == "__main__":
    import sys

    cmd = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if cmd == "import":
        import_json()
    elif cmd == "import-book":
        import_notebook_file(sys.argv[2])
    elif cmd == "serve":
        serve()
    else:
        raise SystemExit("usage: python3 app.py [serve|import|import-book <json>]")
