"""DeployFlow — Flask deployment dashboard and Jenkins integration."""
import csv
import hashlib
import hmac
import io
import re
import secrets
import threading
from datetime import datetime
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import (Flask, abort, current_app, flash, g, jsonify, redirect, render_template,
                   request, send_file, session, url_for, Response)
from werkzeug.security import check_password_hash, generate_password_hash
from config import get_config, persistent_secret
from database import initialize, connection, one, query, execute, now, new_id, audit, INTEGRITY_ERRORS
from pipeline import PipelineManager, PipelineError, JenkinsClient, jenkins_ready, run_record

PASSWORD_MIN = 12

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def db():
    return current_app.config["DATABASE"]

def csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]

def valid_password(p):
    return isinstance(p,str) and PASSWORD_MIN <= len(p) <= 128

def field(name,minimum,maximum):
    value=request.form.get(name,"").strip()
    if not minimum<=len(value)<=maximum or any(ord(c)<32 or ord(c)==127 for c in value):
        raise ValueError(f"{name.replace('_',' ').capitalize()} must contain {minimum}–{maximum} characters.")
    return value

def login_required(fn):
    @wraps(fn)
    def wrapper(*args,**kwargs):
        if g.user is None:
            if request.path.startswith("/api/"): return jsonify(error="Sign in required."),401
            flash("Please sign in to continue.","error")
            return redirect(url_for("login"))
        return fn(*args,**kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args,**kwargs):
        if g.user["role"]!="ADMIN": abort(403)
        return fn(*args,**kwargs)
    return wrapper

def is_admin():
    return g.user and g.user["role"]=="ADMIN"

def can_jenkins():
    return bool(g.user and jenkins_ready(current_app.config) and (is_admin() or current_app.config["ALLOW_USER_JENKINS"]))

def visible_run(run_id):
    data=run_record(db(),run_id,g.user["id"],is_admin())
    if not data: abort(404)
    return data

def scoped_runs(limit=100,mode="",status=""):
    sql="SELECT r.id,r.title,r.mode,r.status,r.created_at,r.started_at,r.finished_at,r.build_number,r.total_tests,r.failed_tests,r.deployed_url,u.username AS owner_name FROM runs r JOIN users u ON r.owner_id=u.id WHERE 1=1"
    values=[]
    if not is_admin(): sql+=" AND r.owner_id=?";values.append(g.user["id"])
    if mode in {"LOCAL","JENKINS"}: sql+=" AND r.mode=?";values.append(mode)
    if status in {"QUEUED","RUNNING","PASSED","FAILED","ABORTED","ERROR","INTERRUPTED","UNSTABLE"}: sql+=" AND r.status=?";values.append(status)
    sql+=" ORDER BY r.created_at DESC LIMIT ?";values.append(limit)
    return query(db(),sql,tuple(values))

def stats():
    where="" if is_admin() else " WHERE owner_id=?";args=() if is_admin() else (g.user["id"],)
    counts={r["status"]:r["count"] for r in query(db(),"SELECT status,COUNT(*) AS count FROM runs"+where+" GROUP BY status",args)}
    prefix=" WHERE " if not where else " AND "
    deployments=one(db(),"SELECT COUNT(*) AS count FROM runs"+where+prefix+"mode='JENKINS' AND status='PASSED'",args)["count"]
    failed=sum(counts.get(k,0) for k in ("FAILED","ERROR","ABORTED","INTERRUPTED","UNSTABLE"))
    total=sum(counts.values())
    return dict(total=total,passed=counts.get("PASSED",0),failed=failed,active=counts.get("RUNNING",0)+counts.get("QUEUED",0),deployments=deployments,counts=counts)

def external_url(value):
    p=urlsplit(value or "")
    return value if p.scheme in {"http","https"} and p.netloc and not p.username and not p.password else ""

def create_app(overrides=None):
    app=Flask(__name__)
    app.config.update(get_config())
    if overrides: app.config.update(overrides)
    if not app.config["SECRET_KEY"]: app.config["SECRET_KEY"]=persistent_secret(Path(app.config["DATA_DIR"]))
    initialize(app.config)
    manager=PipelineManager(app.config)
    app.extensions["pipeline"]=manager
    if app.config.get("RECOVER_RUNS",True): manager.recover()
    attempts={};attempts_lock=threading.Lock()

    @app.template_filter("date")
    def format_date(value):
        return datetime.fromtimestamp(value/1000).strftime("%d %b %Y · %H:%M") if value else "—"

    @app.template_filter("duration")
    def duration(run):
        if not run.get("started_at"): return "—"
        sec=max(0,((run.get("finished_at") or now())-run["started_at"])//1000)
        return f"{sec//60}m {sec%60:02d}s" if sec>=60 else f"{sec}s"

    @app.context_processor
    def globals_for_templates():
        return dict(csrf_token=csrf,can_jenkins=can_jenkins(),jenkins_configured=jenkins_ready(app.config),admin=is_admin(),viewer=g.get("user"),safe_url=external_url)

    @app.before_request
    def load_user():
        g.user=None
        if request.endpoint=="static": return
        sid=session.get("sid")
        if sid:
            row=one(db(),"SELECT u.id,u.username,u.email,u.full_name,u.phone,u.organization,u.department,u.city,u.state,u.role,u.created_at,s.expires_at FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.sid_hash=?",(digest(sid),))
            if row and row["expires_at"]>now():
                g.user=row
                execute(db(),"UPDATE sessions SET expires_at=? WHERE sid_hash=?",(now()+app.config["SESSION_IDLE_SECONDS"]*1000,digest(sid)))
            else:
                if row: execute(db(),"DELETE FROM sessions WHERE sid_hash=?",(digest(sid),))
                session.clear()
        if request.method not in {"GET","HEAD","OPTIONS"}:
            expected=session.get("csrf","")
            supplied=request.form.get("csrf_token",request.headers.get("X-CSRF-Token",""))
            if not expected or not hmac.compare_digest(expected,supplied): abort(403)

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        if request.endpoint!="static": response.headers["Cache-Control"]="no-store"
        return response

    @app.errorhandler(403)
    def forbidden(error):
        if request.path.startswith("/api/"): return jsonify(error="Access denied or invalid session token."),403
        return render_template("error.html",code=403,message="Access denied or session verification failed. Return to the dashboard and retry."),403

    @app.errorhandler(404)
    def missing(error):
        return render_template("error.html",code=404,message="This page or build is unavailable."),404

    @app.errorhandler(413)
    def oversized(error):
        return render_template("error.html",code=413,message="The request is too large."),413

    @app.get("/")
    def home():
        if g.user: return redirect(url_for("dashboard"))
        return render_template("home.html")

    @app.route("/register",methods=["GET","POST"])
    def register():
        if g.user: return redirect(url_for("dashboard"))
        if request.method=="POST":
            try:
                username=field("username",4,40).lower();email=field("email",5,120).lower()
                phone=field("phone",7,24);pw=request.form.get("password","")
                if not re.fullmatch(r"[a-z0-9_.-]+",username): raise ValueError("Use letters, numbers, periods, underscores or hyphens in username.")
                if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email): raise ValueError("Enter a valid email address.")
                if not re.fullmatch(r"[0-9+ ()-]+",phone): raise ValueError("Enter a valid phone number.")
                if not valid_password(pw) or pw!=request.form.get("confirm_password"): raise ValueError("Passwords must match and contain at least 12 characters.")
                actor=new_id()
                execute(db(),"INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (actor,username,email,field("full_name",2,100),phone,field("organization",2,100),field("department",2,80),field("city",2,80),field("state",2,80),generate_password_hash(pw,method="scrypt"),"USER",now()))
                audit(db(),actor,"REGISTER","Account created")
                flash("Registration successful. Sign in to your workspace.","success")
                return redirect(url_for("login"))
            except INTEGRITY_ERRORS: flash("Username or email already exists.","error")
            except ValueError as e: flash(str(e),"error")
        return render_template("register.html",form=request.form)

    @app.route("/login",methods=["GET","POST"])
    def login():
        if g.user: return redirect(url_for("dashboard"))
        if request.method=="POST":
            username=request.form.get("username","").strip().lower()[:120];pw=request.form.get("password","")
            ip=request.remote_addr or "local";moment=now()
            with attempts_lock:
                for k in list(attempts):
                    if moment-attempts[k][0]>300000: del attempts[k]
                t,n=attempts.get(ip,(moment,0))
                if n>=15:
                    flash("Too many sign-in attempts. Try again in five minutes.","error")
                    return render_template("login.html"),429
                attempts[ip]=(t,n+1)
            u=one(db(),"SELECT id,password_hash FROM users WHERE lower(username)=? OR lower(email)=?",(username,username))
            if not u or len(pw)>128 or not check_password_hash(u["password_hash"],pw):
                audit(db(),u["id"] if u else None,"LOGIN_DENIED","Invalid credentials")
                flash("Invalid username or password.","error")
                return render_template("login.html"),401
            with attempts_lock: attempts.pop(ip,None)
            sid=secrets.token_urlsafe(32)
            with connection(db(),write=True) as conn:
                conn.execute("DELETE FROM sessions WHERE expires_at<?",(now(),))
                if session.get("sid"): conn.execute("DELETE FROM sessions WHERE sid_hash=?",(digest(session["sid"]),))
                conn.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(sid),u["id"],now()+app.config["SESSION_IDLE_SECONDS"]*1000))
            session.clear();session["sid"]=sid;csrf()
            audit(db(),u["id"],"LOGIN","Session established")
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.post("/logout")
    @login_required
    def logout():
        execute(db(),"DELETE FROM sessions WHERE sid_hash=?",(digest(session["sid"]),))
        audit(db(),g.user["id"],"LOGOUT","Session invalidated")
        session.clear()
        flash("You have signed out.","success")
        return redirect(url_for("login"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        totals=stats()
        recent=scoped_runs(6)
        active=next((r for r in scoped_runs(100) if r["status"] in ("QUEUED","RUNNING")),None)
        latest=next((r for r in scoped_runs(100,mode="JENKINS",status="PASSED")),None)
        return render_template("dashboard.html",stats=totals,recent=recent,active=active,latest=latest)

    @app.get("/runs")
    @login_required
    def runs():
        mode=request.args.get("mode","");status=request.args.get("status","")
        return render_template("runs.html",runs=scoped_runs(250,mode,status),mode=mode,status=status)

    @app.route("/runs/new",methods=["GET","POST"])
    @login_required
    def new_run():
        if request.method=="POST":
            mode=request.form.get("mode","LOCAL").upper()
            if mode=="JENKINS" and not can_jenkins(): abort(403)
            try:
                title=field("title",3,100)
                run_id=manager.create(g.user["id"],mode,title,request.form.get("demo_failure")=="on")
                flash("Pipeline request accepted.","success")
                return redirect(url_for("run_detail",run_id=run_id))
            except (ValueError,PipelineError) as e: flash(str(e),"error")
        return render_template("new_run.html")

    @app.get("/runs/<run_id>")
    @login_required
    def run_detail(run_id):
        run=visible_run(run_id)
        return render_template("run_detail.html",run=run)

    @app.get("/api/runs/<run_id>")
    @login_required
    def run_api(run_id):
        r=visible_run(run_id)
        # Only display fields needed by the browser; no credentials or configuration.
        return jsonify({k:r[k] for k in ("id","status","mode","title","started_at","finished_at","queue_id","build_number","commit_sha","log","error","total_tests","failed_tests","skipped_tests","deployed_url","stages")})

    @app.get("/runs/<run_id>/log")
    @login_required
    def run_log(run_id):
        r=visible_run(run_id)
        return Response(r["log"],mimetype="text/plain",headers={"Content-Disposition":f'attachment; filename="pipeline-{r["id"]}.log"'})

    @app.get("/runs/<run_id>/report")
    @login_required
    def run_report(run_id):
        r=visible_run(run_id)
        path=Path(app.config["DATA_DIR"])/"reports"/f'{r["id"]}.xml'
        if r["mode"]!="LOCAL" or not path.is_file(): abort(404)
        return send_file(path,as_attachment=True,download_name=f"pytest-{r['id']}.xml",mimetype="application/xml")

    @app.get("/runs/export.csv")
    @login_required
    def export_runs():
        out=io.StringIO();writer=csv.writer(out);writer.writerow(["Run ID","Title","Mode","Status","Owner","Created","Tests","Failed tests","Jenkins build"])
        def cell(x):
            s=str(x if x is not None else "")
            return "'"+s if s.startswith(("=","+","-","@","\t","\r")) else s
        for r in scoped_runs(1000):
            writer.writerow([cell(r[k]) for k in ("id","title","mode","status","owner_name","created_at","total_tests","failed_tests","build_number")])
        return Response(out.getvalue(),mimetype="text/csv",headers={"Content-Disposition":'attachment; filename="pipeline-history.csv"'})

    @app.get("/audit")
    @login_required
    def audit_page():
        sql="SELECT a.*,u.username FROM audit a LEFT JOIN users u ON a.actor_id=u.id";params=()
        if not is_admin(): sql+=" WHERE a.actor_id=?";params=(g.user["id"],)
        return render_template("audit.html",events=query(db(),sql+" ORDER BY a.created_at DESC LIMIT 500",params))

    @app.route("/profile",methods=["GET","POST"])
    @login_required
    def profile():
        if request.method=="POST":
            try:
                phone=field("phone",7,24)
                if not re.fullmatch(r"[0-9+ ()-]+",phone): raise ValueError("Enter a valid phone number.")
                execute(db(),"UPDATE users SET full_name=?,phone=?,organization=?,department=?,city=?,state=? WHERE id=?",
                    (field("full_name",2,100),phone,field("organization",2,100),field("department",2,80),field("city",2,80),field("state",2,80),g.user["id"]))
                audit(db(),g.user["id"],"PROFILE","Profile updated")
                flash("Profile updated.","success")
                return redirect(url_for("profile"))
            except ValueError as e: flash(str(e),"error")
        return render_template("profile.html")

    @app.post("/profile/password")
    @login_required
    def change_password():
        old=request.form.get("current_password","");new=request.form.get("password","")
        u=one(db(),"SELECT password_hash FROM users WHERE id=?",(g.user["id"],))
        if len(old)>128 or not check_password_hash(u["password_hash"],old):
            flash("Current password is incorrect.","error")
        elif not valid_password(new) or new!=request.form.get("confirm_password"):
            flash("Use matching passwords of at least 12 characters.","error")
        else:
            with connection(db(),write=True) as conn:
                conn.execute("UPDATE users SET password_hash=? WHERE id=?",(generate_password_hash(new,method="scrypt"),g.user["id"]))
                conn.execute("DELETE FROM sessions WHERE user_id=? AND sid_hash<>?",(g.user["id"],digest(session["sid"])))
            audit(db(),g.user["id"],"PASSWORD","Password updated; other sessions revoked")
            flash("Password changed.","success")
        return redirect(url_for("profile"))

    @app.get("/admin/users")
    @admin_required
    def users():
        return render_template("users.html",users=query(db(),"SELECT id,username,email,full_name,organization,department,role,created_at FROM users ORDER BY created_at DESC"))

    @app.get("/admin/settings")
    @admin_required
    def settings_page():
        c=app.config
        return render_template("settings.html",settings=dict(url=external_url(c["JENKINS_URL"]),job=c["JENKINS_JOB"],ready=jenkins_ready(c),allow_users=c["ALLOW_USER_JENKINS"],deployed_url=external_url(c["DEPLOYED_URL"])))

    @app.get("/admin/jenkins-builds")
    @admin_required
    def jenkins_builds():
        builds=[];error=None;job_url=""
        try:
            client=JenkinsClient(app.config)
            job_url=external_url(client.base+"/"+client.job+"/")
            builds=client.recent_builds()
        except PipelineError as e:
            error=str(e)
        return render_template("jenkins_builds.html",builds=builds,error=error,job_url=job_url)

    @app.post("/admin/check-jenkins")
    @admin_required
    def check_jenkins():
        try:
            data=JenkinsClient(app.config).check()
            flash(f"Jenkins job '{data.get('name','configured job')}' is reachable. Buildable: {bool(data.get('buildable'))}.","success")
            audit(db(),g.user["id"],"JENKINS_CHECK","Connection successful")
        except PipelineError as e: flash(str(e),"error")
        return redirect(url_for("settings_page"))

    @app.get("/health")
    def health():
        one(db(),"SELECT 1 AS ok")
        return jsonify(status="ok",service="deployflow-portal")

    return app

if __name__=="__main__":
    try:
        application=create_app()
    except Exception as exc:
        print(f"Startup failed: {exc}")
        print("Check .env MySQL credentials, start MySQL Server, and see README.md for database setup.")
        raise SystemExit(1) from None
    print(f"DeployFlow: http://localhost:{application.config['PORT']}")
    application.run(host=application.config["HOST"],port=application.config["PORT"],debug=False,threaded=True,use_reloader=False)
