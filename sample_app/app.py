"""ReleaseBoard: sample Flask application, SQLite persistence and HTTP health endpoint."""
import os
import secrets
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from flask import Flask, jsonify, render_template, request, redirect, url_for, session, abort, flash

def create_app(config=None):
    app=Flask(__name__)
    data=Path(os.getenv("SAMPLE_DATA_DIR",str(Path(__file__).parent/"data")))
    app.config.update(DATABASE=str(data/"releaseboard.db"),SECRET_KEY=os.getenv("SAMPLE_SECRET_KEY",""),APP_VERSION=os.getenv("APP_VERSION","local"),MAX_CONTENT_LENGTH=65536,
                      SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Strict")
    if config: app.config.update(config)
    path=Path(app.config["DATABASE"]);path.parent.mkdir(parents=True,exist_ok=True)
    if not app.config["SECRET_KEY"]:
        key=path.parent/"session.key"
        if not key.exists():
            try:
                fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"w") as out: out.write(secrets.token_hex(32))
            except FileExistsError: pass
        app.config["SECRET_KEY"]=key.read_text().strip()

    @contextmanager
    def db():
        conn=sqlite3.connect(app.config["DATABASE"],timeout=10)
        conn.row_factory=sqlite3.Row
        try:
            yield conn;conn.commit()
        except BaseException:
            conn.rollback();raise
        finally: conn.close()
    with db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,description TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','DONE')),created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")

    def csrf():
        if "csrf" not in session: session["csrf"]=secrets.token_urlsafe(24)
        return session["csrf"]

    @app.before_request
    def protect():
        import hmac
        if request.method=="POST":
            expected=session.get("csrf","")
            if not expected or not hmac.compare_digest(expected,request.form.get("csrf_token","")): abort(403)

    @app.after_request
    def headers(r):
        r.headers["X-Content-Type-Options"]="nosniff";r.headers["X-Frame-Options"]="DENY"
        r.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'"
        return r

    @app.get("/")
    def index():
        with db() as conn: tasks=conn.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
        return render_template("index.html",tasks=tasks,version=app.config["APP_VERSION"],csrf_token=csrf())

    @app.post("/tasks")
    def create():
        title=request.form.get("title","").strip();description=request.form.get("description","").strip()
        if not 3<=len(title)<=100 or len(description)>1000:
            flash("Title must contain 3–100 characters and description at most 1,000.","error")
            return redirect(url_for("index"))
        with db() as conn: conn.execute("INSERT INTO tasks(title,description) VALUES(?,?)",(title,description))
        flash("Task created.","success")
        return redirect(url_for("index"))

    @app.post("/tasks/<int:task_id>/toggle")
    def toggle(task_id):
        with db() as conn:
            if not conn.execute("UPDATE tasks SET status=CASE WHEN status='OPEN' THEN 'DONE' ELSE 'OPEN' END WHERE id=?",(task_id,)).rowcount: abort(404)
        return redirect(url_for("index"))

    @app.post("/tasks/<int:task_id>/delete")
    def delete(task_id):
        with db() as conn:
            if not conn.execute("DELETE FROM tasks WHERE id=?",(task_id,)).rowcount: abort(404)
        return redirect(url_for("index"))

    @app.get("/health")
    def health():
        try:
            with db() as conn: conn.execute("SELECT COUNT(*) FROM tasks").fetchone()
            return jsonify(status="ok",database="ok",version=app.config["APP_VERSION"])
        except sqlite3.Error: return jsonify(status="error",database="unavailable"),503

    @app.get("/api/version")
    def version(): return jsonify(version=app.config["APP_VERSION"],service="ReleaseBoard")

    return app

if __name__=="__main__":
    create_app().run(host="127.0.0.1",port=8000,debug=False)
