import os
import sqlite3
from datetime import datetime
from pathlib import Path

from flask import Flask, g, jsonify, redirect, render_template, request, url_for
from waitress import serve

BASE_DIR = Path(__file__).resolve().parent
FILTERS = ("all", "open", "done")
TITLE_LIMIT = 280


def database_path() -> Path:
    raw = os.environ.get("DATABASE_PATH")
    if raw:
        return Path(raw).expanduser().resolve()
    return BASE_DIR / "data" / "tasks.db"


DB_PATH = database_path()

app = Flask(__name__)
app.json.ensure_ascii = False
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH, timeout=5) as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                done INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )


init_db()


def get_db() -> sqlite3.Connection:
    db = g.get("db")
    if db is None:
        db = sqlite3.connect(DB_PATH, timeout=5)
        db.row_factory = sqlite3.Row
        g.db = db
    return db


@app.teardown_appcontext
def close_db(_exc: BaseException | None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def timestamp() -> str:
    return datetime.now().astimezone().strftime("%d.%m.%Y %H:%M")


def clean_title(raw: object) -> tuple[str | None, str | None]:
    if not isinstance(raw, str):
        return None, "empty"
    title = " ".join(raw.split())
    if not title:
        return None, "empty"
    if len(title) > TITLE_LIMIT:
        return None, "long"
    return title, None


def selected_filter() -> str:
    value = request.values.get("filter", "all")
    if value not in FILTERS:
        return "all"
    return value


def counts(db: sqlite3.Connection) -> dict[str, int]:
    row = db.execute(
        """
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(CASE WHEN done = 0 THEN 1 ELSE 0 END), 0) AS open_count,
            COALESCE(SUM(CASE WHEN done = 1 THEN 1 ELSE 0 END), 0) AS done_count
        FROM tasks
        """
    ).fetchone()
    return {
        "total": int(row["total"]),
        "open": int(row["open_count"]),
        "done": int(row["done_count"]),
    }


def fetch_tasks(db: sqlite3.Connection, filt: str) -> list[sqlite3.Row]:
    if filt == "open":
        clause, params = "WHERE done = ?", (0,)
    elif filt == "done":
        clause, params = "WHERE done = ?", (1,)
    else:
        clause, params = "", ()
    return list(
        db.execute(
            f"SELECT id, title, done, created_at FROM tasks {clause} ORDER BY done ASC, id DESC",
            params,
        )
    )


def fetch_task(db: sqlite3.Connection, task_id: int) -> sqlite3.Row | None:
    return db.execute(
        "SELECT id, title, done, created_at FROM tasks WHERE id = ?",
        (task_id,),
    ).fetchone()


def task_view(row: sqlite3.Row) -> dict[str, object]:
    return {
        "id": row["id"],
        "title": row["title"],
        "done": bool(row["done"]),
        "created_at": row["created_at"],
    }


def insert_task(db: sqlite3.Connection, title: str) -> dict[str, object]:
    cur = db.execute(
        "INSERT INTO tasks (title, done, created_at) VALUES (?, 0, ?)",
        (title, timestamp()),
    )
    db.commit()
    row = fetch_task(db, int(cur.lastrowid or 0))
    if row is None:
        raise RuntimeError("task was not saved")
    return task_view(row)


def page_error() -> str | None:
    error = request.args.get("error")
    if error in {"empty", "long"}:
        return error
    return None


@app.get("/")
def index():
    filt = selected_filter()
    db = get_db()
    return render_template(
        "index.html",
        tasks=[task_view(row) for row in fetch_tasks(db, filt)],
        filt=filt,
        counts=counts(db),
        error=page_error(),
    )


@app.post("/tasks")
def create_task():
    title, error = clean_title(request.form.get("title"))
    if title is None:
        return redirect(url_for("index", filter=selected_filter(), error=error))
    insert_task(get_db(), title)
    return redirect(url_for("index", filter="open"))


@app.post("/tasks/<int:task_id>/toggle")
def toggle_task(task_id: int):
    db = get_db()
    db.execute(
        "UPDATE tasks SET done = CASE WHEN done = 0 THEN 1 ELSE 0 END WHERE id = ?",
        (task_id,),
    )
    db.commit()
    return redirect(url_for("index", filter=selected_filter()))


@app.post("/tasks/<int:task_id>/delete")
def delete_task(task_id: int):
    db = get_db()
    db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    db.commit()
    return redirect(url_for("index", filter=selected_filter()))


@app.get("/health")
def health():
    get_db().execute("SELECT 1").fetchone()
    return jsonify(status="ok")


@app.get("/api/tasks")
def api_tasks():
    return jsonify([task_view(row) for row in fetch_tasks(get_db(), "all")])


@app.post("/api/tasks")
def api_create_task():
    payload = request.get_json(silent=True)
    raw_title = payload.get("title") if isinstance(payload, dict) else None
    title, error = clean_title(raw_title)
    if title is None:
        message = "title is too long" if error == "long" else "title is required"
        return jsonify(error=message), 400
    return jsonify(insert_task(get_db(), title)), 201


@app.post("/api/tasks/<int:task_id>/toggle")
def api_toggle_task(task_id: int):
    db = get_db()
    if fetch_task(db, task_id) is None:
        return jsonify(error="not found"), 404
    db.execute(
        "UPDATE tasks SET done = CASE WHEN done = 0 THEN 1 ELSE 0 END WHERE id = ?",
        (task_id,),
    )
    db.commit()
    row = fetch_task(db, task_id)
    if row is None:
        return jsonify(error="not found"), 404
    return jsonify(task_view(row))


@app.delete("/api/tasks/<int:task_id>")
def api_delete_task(task_id: int):
    db = get_db()
    if fetch_task(db, task_id) is None:
        return jsonify(error="not found"), 404
    db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    db.commit()
    return "", 204


@app.errorhandler(404)
def not_found(_err: Exception):
    if request.path.startswith("/api"):
        return jsonify(error="not found"), 404
    return render_template("404.html"), 404


def parse_port(raw: str) -> int:
    try:
        port = int(raw)
    except ValueError:
        raise SystemExit(f"PORT must be an integer, got {raw!r}") from None
    if port < 1 or port > 65535:
        raise SystemExit(f"PORT out of range: {port}")
    return port


def main() -> None:
    port = parse_port(os.environ.get("PORT", "8080"))
    dev = os.environ.get("DEV", "").strip().lower() in {"1", "true", "yes"}
    if dev:
        app.run(
            host="0.0.0.0",
            port=port,
            debug=False,
            use_reloader=True,
            use_debugger=False,
            threaded=True,
            load_dotenv=False,
        )
        return
    print(f"Listening on http://0.0.0.0:{port}", flush=True)
    serve(app, host="0.0.0.0", port=port, threads=4)


if __name__ == "__main__":
    main()
