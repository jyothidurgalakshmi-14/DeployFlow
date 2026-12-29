"""Fixed-source local verification and authenticated, read-only Jenkins monitoring.
No user-supplied paths, URLs, shell arguments or source code are executed.
"""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlsplit
import requests
from database import connection, execute, one, query, now, new_id, STAGES, audit
from config import ROOT

ACTIVE = ("QUEUED", "RUNNING")
TERMINAL = ("PASSED", "FAILED", "ABORTED", "ERROR", "INTERRUPTED", "UNSTABLE")
MAX_LOG = 180000

class PipelineError(Exception):
    pass

def safe_text(value, limit=MAX_LOG):
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", str(value))
    return text.replace("\x00","")[-limit:]

def add_log(path, run_id, text):
    with connection(path, write=True) as db:
        row = db.execute("SELECT log FROM runs WHERE id=?", (run_id,)).fetchone()
        if row:
            db.execute("UPDATE runs SET log=? WHERE id=?", (safe_text(row["log"] + str(text)), run_id))

def update(path, run_id, **fields):
    allowed = {"status","started_at","finished_at","queue_id","build_number","commit_sha","error","total_tests","failed_tests","skipped_tests","deployed_url"}
    if not fields.keys() <= allowed:
        raise ValueError("Invalid run fields")
    execute(path, "UPDATE runs SET "+",".join(k+"=?" for k in fields)+" WHERE id=?", (*fields.values(),run_id))

def stage(path, run_id, name, status, detail=""):
    st = one(path, "SELECT * FROM stages WHERE run_id=? AND name=?", (run_id,name))
    if not st:
        return
    if status == st["status"] and detail == st["detail"]:
        return
    start = st["started_at"] or (now() if status not in ("PENDING","SKIPPED","UNKNOWN") else None)
    finish = (st["finished_at"] or now()) if status in ("PASSED","FAILED","SKIPPED","ABORTED","UNSTABLE") else None
    execute(path,"UPDATE stages SET status=?,detail=?,started_at=?,finished_at=? WHERE run_id=? AND name=?",
            (status,detail[:400],start,finish,run_id,name))

def run_record(path, run_id, viewer=None, admin=False):
    r = one(path, "SELECT r.*,u.username AS owner_name FROM runs r JOIN users u ON r.owner_id=u.id WHERE r.id=?", (run_id,))
    if not r or (viewer and not admin and viewer != r["owner_id"]):
        return None
    r["stages"] = query(path,"SELECT * FROM stages WHERE run_id=? ORDER BY ordinal",(run_id,))
    return r

def parse_junit(file):
    root = ET.parse(file).getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("./testsuite")
    return {
        "total_tests":sum(int(s.get("tests","0")) for s in suites),
        "failed_tests":sum(int(s.get("failures","0"))+int(s.get("errors","0")) for s in suites),
        "skipped_tests":sum(int(s.get("skipped","0")) for s in suites),
    }

def jenkins_ready(config):
    return bool(config["JENKINS_URL"] and config["JENKINS_USER"] and config["JENKINS_TOKEN"] and config["JENKINS_JOB"])

class JenkinsClient:
    def __init__(self, config):
        url = config["JENKINS_URL"].rstrip("/")
        parts = urlsplit(url)
        if parts.scheme not in {"http","https"} or not parts.netloc or parts.username or parts.password or parts.query or parts.fragment:
            raise PipelineError("Configure a valid Jenkins HTTP(S) base URL.")
        if not jenkins_ready(config):
            raise PipelineError("Jenkins connection is not configured.")
        names = config["JENKINS_JOB"].split("/")
        if not all(re.fullmatch(r"[A-Za-z0-9_. -]{1,80}",n) and n not in {".",".."} for n in names):
            raise PipelineError("Invalid configured Jenkins job name.")
        self.base=url
        self.job="/".join(["job/"+quote(n,safe="") for n in names])
        self.session=requests.Session()
        self.session.auth=(config["JENKINS_USER"],config["JENKINS_TOKEN"])
        self.session.headers["Accept"]="application/json"
        self.session.trust_env=False

    def req(self, method, path, **kwargs):
        try:
            return self.session.request(method,self.base+"/"+path.lstrip("/"),timeout=(5,15),allow_redirects=False,**kwargs)
        except requests.RequestException:
            raise PipelineError("Jenkins could not be contacted. Check its URL, network and API token.") from None

    def get(self,path,optional=False,**kwargs):
        r=self.req("GET",path,**kwargs)
        if optional and r.status_code in {404,403}:
            return None
        if r.status_code != 200:
            raise PipelineError(f"Jenkins API returned HTTP {r.status_code}. Check job permissions and URL.")
        try:
            return r.json()
        except ValueError:
            raise PipelineError("Jenkins returned an invalid JSON response.") from None

    def check(self):
        return self.get(self.job+"/api/json",params={"tree":"name,buildable,inQueue,lastBuild[number,result,url]"})

    def recent_builds(self):
        data=self.get(self.job+"/api/json",params={"tree":"builds[number,result,building,timestamp,duration]{0,20}"})
        return (data.get("builds") or [])[:20]

    def trigger(self, demo_failure):
        headers={}
        crumb=self.get("crumbIssuer/api/json",optional=True)
        if crumb and crumb.get("crumbRequestField") and crumb.get("crumb"):
            headers[crumb["crumbRequestField"]]=crumb["crumb"]
        r=self.req("POST",self.job+"/buildWithParameters",data={"DEMO_FAILURE":str(bool(demo_failure)).lower()},headers=headers)
        if r.status_code not in {201,202}:
            raise PipelineError(f"Jenkins rejected trigger (HTTP {r.status_code}). Initialize the Pipeline job and check Build permission.")
        # Never follow an arbitrary redirect/URL: extract only the queue ID.
        match=re.search(r"/queue/item/(\d+)/?",r.headers.get("Location",""))
        if not match:
            raise PipelineError("Jenkins accepted the request but did not return a queue ID. Check Jenkins directly; do not retry blindly.")
        return int(match.group(1))

    def queue(self,number):
        return self.get(f"queue/item/{int(number)}/api/json",optional=True)

    def build(self,number):
        return self.get(f"{self.job}/{int(number)}/api/json",params={"tree":"number,building,result,duration,actions[lastBuiltRevision[SHA1],parameters[name,value]]"})

    def stages(self,number):
        return self.get(f"{self.job}/{int(number)}/wfapi/describe",optional=True)

    def test_report(self,number):
        return self.get(f"{self.job}/{int(number)}/testReport/api/json",optional=True,
                        params={"tree":"totalCount,failCount,skipCount"})

    def progressive(self,number,offset):
        r=self.req("GET",f"{self.job}/{int(number)}/logText/progressiveText",params={"start":offset},headers={"Accept":"text/plain"})
        if r.status_code != 200:
            return "",offset
        try:
            next_offset=int(r.headers.get("X-Text-Size",offset+len(r.content)))
        except ValueError:
            next_offset=offset+len(r.content)
        return safe_text(r.text),max(offset,next_offset)

class PipelineManager:
    def __init__(self,config):
        self.config=dict(config)
        self.path=config["DATABASE"]
        self.threads={}
        self.lock=threading.Lock()

    def recover(self):
        # Local child processes cannot be safely resumed. Jenkins runs can be polled again
        # without re-triggering a build. An unconfirmed trigger requires manual review.
        for r in query(self.path,"SELECT * FROM runs WHERE status IN ('QUEUED','RUNNING')"):
            if r["mode"]=="JENKINS" and (r["queue_id"] is not None or r["build_number"] is not None) and jenkins_ready(self.config):
                self._launch(r["id"],self._monitor,r)
            else:
                update(self.path,r["id"],status="INTERRUPTED",finished_at=now(),error="Portal restarted; previous operation was not resumed.")
                for s in query(self.path,"SELECT name,status FROM stages WHERE run_id=?", (r["id"],)):
                    if s["status"]=="RUNNING": stage(self.path,r["id"],s["name"],"UNKNOWN","Monitoring interrupted")

    def create(self,actor,mode,title,demo_failure=False):
        if mode not in {"LOCAL","JENKINS"}:
            raise PipelineError("Unknown pipeline mode.")
        if mode=="JENKINS" and not jenkins_ready(self.config):
            raise PipelineError("Configure Jenkins in .env before starting a deployment.")
        rid=new_id()
        with connection(self.path,write=True) as db:
            if db.execute("SELECT id FROM runs WHERE mode=? AND status IN ('QUEUED','RUNNING')",(mode,)).fetchone():
                raise PipelineError("A pipeline of this type is already active. Wait for completion.")
            db.execute("INSERT INTO runs(id,owner_id,mode,title,demo_failure,status,created_at,log) VALUES(?,?,?,?,?,'QUEUED',?,'')",
                       (rid,actor,mode,title,int(demo_failure),now()))
            db.executemany("INSERT INTO stages(run_id,ordinal,name) VALUES(?,?,?)",[(rid,i,n) for i,n in enumerate(STAGES)])
            db.execute("INSERT INTO audit(actor_id,event,detail,created_at) VALUES(?,?,?,?)",(actor,"RUN_CREATED",f"{mode} · {title}",now()))
        if mode=="LOCAL":
            self._launch(rid,self._local,bool(demo_failure))
        else:
            self._launch(rid,self._trigger,bool(demo_failure))
        return rid

    def _launch(self,rid,target,*args):
        def wrapper():
            try:
                target(rid,*args)
            except Exception as e:
                # Do not expose exception internals or token-bearing request metadata.
                msg = str(e) if isinstance(e,PipelineError) else "Pipeline monitoring failed. Check server logs."
                add_log(self.path,rid,f"\n[ERROR] {msg}\n")
                update(self.path,rid,status="ERROR",error=msg,finished_at=now())
                for st in query(self.path,"SELECT name,status FROM stages WHERE run_id=?",(rid,)):
                    if st["status"] in {"RUNNING","PENDING"}:
                        stage(self.path,rid,st["name"],"UNKNOWN" if st["status"]=="RUNNING" else "SKIPPED","Pipeline monitor stopped")
            finally:
                with self.lock:
                    self.threads.pop(rid,None)
        with self.lock:
            t=threading.Thread(target=wrapper,name=f"pipeline-{rid[:8]}",daemon=True)
            self.threads[rid]=t
            t.start()

    def _command(self,rid,args,env=None):
        # Fixed commands only; no shell or untrusted user parameters.
        add_log(self.path,rid,"\n$ "+" ".join(str(x) for x in args)+"\n")
        with tempfile.TemporaryFile() as out:
            try:
                completed=subprocess.run(args,cwd=ROOT,stdout=out,stderr=subprocess.STDOUT,
                    env=env,timeout=self.config["LOCAL_TIMEOUT"],check=False)
            except subprocess.TimeoutExpired:
                add_log(self.path,rid,"Command timed out.\n")
                return 124
            finally:
                out.seek(0,os.SEEK_END);length=out.tell();out.seek(max(0,length-MAX_LOG))
                add_log(self.path,rid,out.read().decode("utf-8",errors="replace"))
        return completed.returncode

    def _local(self,rid,demo_failure):
        update(self.path,rid,status="RUNNING",started_at=now())
        add_log(self.path,rid,"LOCAL VERIFICATION — does not build a Docker image or deploy a container.\n")
        # Check bundled source; Git SHA is recorded only when a Git checkout actually exists.
        stage(self.path,rid,"Checkout","RUNNING","Inspecting bundled source snapshot")
        required=[ROOT/"sample_app"/"app.py",ROOT/"Dockerfile",ROOT/"Jenkinsfile",ROOT/"tests"/"test_sample.py"]
        if not all(p.is_file() for p in required):
            stage(self.path,rid,"Checkout","FAILED","Required project source is missing")
            self._local_fail(rid,"Checkout")
            return
        try:
            git=subprocess.run(["git","rev-parse","HEAD"],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=5)
            if git.returncode==0 and re.fullmatch(r"[a-f0-9]{40,64}",git.stdout.strip()):
                update(self.path,rid,commit_sha=git.stdout.strip())
        except (OSError,subprocess.TimeoutExpired):
            pass
        stage(self.path,rid,"Checkout","PASSED","Bundled source verified (no network checkout)")
        for name,args,success in [
            ("Install dependencies",[sys.executable,"-c","import flask,pytest; print('Flask and pytest imports verified')"],"Installed dependencies verified locally"),
            ("Build application",[sys.executable,"-m","compileall","-q","sample_app"],"Python source compiled"),
        ]:
            stage(self.path,rid,name,"RUNNING","Executing local check")
            if self._command(rid,args):
                stage(self.path,rid,name,"FAILED","Command exited with error")
                self._local_fail(rid,name);return
            stage(self.path,rid,name,"PASSED",success)
        stage(self.path,rid,"Automated tests","RUNNING","Executing actual pytest cases")
        report_dir=Path(self.config["DATA_DIR"])/"reports";report_dir.mkdir(parents=True,exist_ok=True)
        report=report_dir/f"{rid}.xml"
        args=[sys.executable,"-m","pytest","-q","tests/test_sample.py",f"--junitxml={report}"]
        if demo_failure:
            args.append("ci/demo_failure_test.py")
        rc=self._command(rid,args)
        if report.is_file():
            try: update(self.path,rid,**parse_junit(report))
            except (ET.ParseError,ValueError): add_log(self.path,rid,"Could not parse JUnit output.\n")
        if rc:
            stage(self.path,rid,"Automated tests","FAILED","pytest returned nonzero exit code; deployment blocked")
            self._local_fail(rid,"Automated tests");return
        stage(self.path,rid,"Automated tests","PASSED","pytest completed successfully")
        stage(self.path,rid,"Docker image","SKIPPED","Local mode never builds Docker images")
        stage(self.path,rid,"Deploy container","SKIPPED","Local mode never deploys a container")
        stage(self.path,rid,"Verify deployment","RUNNING","Starting sample app briefly on a loopback port")
        if self._command(rid,[sys.executable,"-m","ci.verify_sample"]):
            stage(self.path,rid,"Verify deployment","FAILED","Local HTTP health check failed");self._local_fail(rid,"Verify deployment");return
        stage(self.path,rid,"Verify deployment","PASSED","Actual local HTTP /health response verified")
        update(self.path,rid,status="PASSED",finished_at=now())
        add_log(self.path,rid,"\nLOCAL CHECKS PASSED. No Docker image/container was created.\n")

    def _local_fail(self,rid,name):
        for st in query(self.path,"SELECT name,status FROM stages WHERE run_id=?",(rid,)):
            if st["status"]=="PENDING": stage(self.path,rid,st["name"],"SKIPPED","Earlier stage failed")
        update(self.path,rid,status="FAILED",error=f"{name} failed; later stages blocked.",finished_at=now())
        add_log(self.path,rid,"\nPIPELINE STOPPED. Deployment prevented.\n")

    def _trigger(self,rid,demo_failure):
        client=JenkinsClient(self.config)
        add_log(self.path,rid,"Submitting authenticated Jenkins build request.\n")
        queue=client.trigger(demo_failure)
        update(self.path,rid,queue_id=queue)
        add_log(self.path,rid,f"Jenkins queue item #{queue} accepted.\n")
        self._monitor(rid,run_record(self.path,rid),client)

    def _monitor(self,rid,record,client=None):
        client=client or JenkinsClient(self.config)
        start=time.monotonic();timeout=self.config["JENKINS_MONITOR_TIMEOUT"]
        number=record["build_number"];queue=record["queue_id"];offset=0
        # Restart polling from Jenkins' log start; discard the previous mirrored log only
        # when a build number is known. The canonical log stays in Jenkins.
        if number is not None: execute(self.path,"UPDATE runs SET log=? WHERE id=?",("Reconnected to Jenkins build.\n",rid))
        missing=0
        while time.monotonic()-start<timeout:
            if number is None:
                q=client.queue(queue)
                if q is None:
                    missing+=1
                    if missing>=5: raise PipelineError("Jenkins queue item is no longer accessible. Check Jenkins build history.")
                elif q.get("cancelled"):
                    update(self.path,rid,status="ABORTED",finished_at=now(),error="Jenkins queue item cancelled.")
                    return
                elif q.get("executable",{}).get("number") is not None:
                    number=int(q["executable"]["number"])
                    update(self.path,rid,build_number=number,status="RUNNING",started_at=now())
                    add_log(self.path,rid,f"Jenkins build #{number} started.\n")
                else:
                    missing=0
            if number is not None:
                b=client.build(number)
                for action in b.get("actions") or []:
                    if isinstance(action,dict):
                        sha=(action.get("lastBuiltRevision") or {}).get("SHA1")
                        if sha and re.fullmatch(r"[a-fA-F0-9]{40,64}",sha): update(self.path,rid,commit_sha=sha)
                w=client.stages(number)
                if w:
                    states={"SUCCESS":"PASSED","FAILED":"FAILED","FAILURE":"FAILED","IN_PROGRESS":"RUNNING","NOT_EXECUTED":"SKIPPED","ABORTED":"ABORTED","UNSTABLE":"UNSTABLE","PAUSED_PENDING_INPUT":"RUNNING"}
                    for s in w.get("stages") or []:
                        stage(self.path,rid,s.get("name",""),states.get(s.get("status"),"UNKNOWN"),"Reported by Jenkins")
                chunk,offset=client.progressive(number,offset)
                if chunk: add_log(self.path,rid,chunk)
                if not b.get("building") and b.get("result"):
                    result=b["result"]
                    status={"SUCCESS":"PASSED","FAILURE":"FAILED","ABORTED":"ABORTED","UNSTABLE":"UNSTABLE","NOT_BUILT":"ABORTED"}.get(result,"ERROR")
                    report=client.test_report(number)
                    extra={}
                    if report:
                        extra={"total_tests":int(report.get("totalCount",0)),"failed_tests":int(report.get("failCount",0)),"skipped_tests":int(report.get("skipCount",0))}
                    if status=="PASSED": extra["deployed_url"]=self.config["DEPLOYED_URL"]
                    update(self.path,rid,status=status,finished_at=now(),error=None if status=="PASSED" else f"Jenkins reported {result}.",**extra)
                    for s in query(self.path,"SELECT name,status FROM stages WHERE run_id=?",(rid,)):
                        if s["status"] in {"PENDING","RUNNING"}:
                            stage(self.path,rid,s["name"],"UNKNOWN","No terminal stage status returned; refer to Jenkins log")
                    return
            time.sleep(self.config["JENKINS_POLL_SECONDS"])
        raise PipelineError("Jenkins monitoring timed out. The remote job may still be running; check Jenkins directly.")
