import re
import time
from pathlib import Path
import pytest
from app import create_app
from database import one, query
from pipeline import JenkinsClient, PipelineError, parse_junit

@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING":True,"DATA_DIR":tmp_path,"DATABASE":str(tmp_path/"portal.db"),"SECRET_KEY":"test-only-secret",
                       "ADMIN_PASSWORD":"Admin@12345!","JENKINS_URL":"","JENKINS_USER":"","JENKINS_TOKEN":"","RECOVER_RUNS":False,
                       "LOCAL_TIMEOUT":60,"SESSION_IDLE_SECONDS":1800})

@pytest.fixture
def client(app): return app.test_client()

def token(client,path="/login"):
    r=client.get(path)
    match=re.search(rb'name="csrf_token" value="([^"]+)"',r.data)
    assert match, r.data
    return match.group(1).decode()

def register(client,name="developer"):
    return client.post("/register",data=dict(csrf_token=token(client,"/register"),username=name,email=name+"@example.test",
        full_name=name+" User",phone="9876543210",organization="Engineering College",department="CSE",city="Vijayawada",state="Andhra Pradesh",
        password="StrongPassword!123",confirm_password="StrongPassword!123"),follow_redirects=True)

def login(client,name="admin",password="Admin@12345!"):
    return client.post("/login",data={"csrf_token":token(client),"username":name,"password":password},follow_redirects=True)

def dashboard_token(client):
    return token(client,"/runs/new")

def start(client,title,demo=False,mode="LOCAL"):
    data={"csrf_token":dashboard_token(client),"title":title,"mode":mode}
    if demo:data["demo_failure"]="on"
    r=client.post("/runs/new",data=data)
    assert r.status_code==302,r.data
    rid=r.location.rsplit("/",1)[1]
    return rid

def wait_terminal(app,rid,timeout=30):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        r=one(app.config["DATABASE"],"SELECT * FROM runs WHERE id=?",(rid,))
        if r["status"] not in ("QUEUED","RUNNING"):return r
        time.sleep(.15)
    pytest.fail("Pipeline did not finish")

def test_public_and_login(client,app):
    assert b"Build, test" in client.get("/").data
    assert client.get("/dashboard").status_code==302
    r=login(client)
    assert r.status_code==200 and b"Welcome, System" in r.data
    assert client.get("/admin/users").status_code==200
    assert client.get("/admin/settings").status_code==200
    assert client.get("/health").get_json()["status"]=="ok"
    assert client.post("/logout").status_code==403
    cookie=client.get_cookie("session")
    assert cookie.http_only and cookie.same_site=="Strict"
    csrf=token(client,"/dashboard")
    assert client.post("/logout",data={"csrf_token":csrf}).status_code==302
    assert client.get("/dashboard").status_code==302
    assert one(app.config["DATABASE"],"SELECT COUNT(*) AS n FROM sessions")["n"]==0

def test_registration_and_roles(client):
    assert b"Registration successful" in register(client).data
    r=login(client,"developer","StrongPassword!123")
    assert r.status_code==200
    assert client.get("/admin/users").status_code==403
    assert client.get("/admin/settings").status_code==403
    assert client.post("/runs/new",data={"csrf_token":dashboard_token(client),"title":"Unauthorized deployment","mode":"JENKINS"}).status_code==403

def test_duplicate_account(client):
    assert register(client).status_code==200
    assert b"already exists" in register(client).data

def test_actual_success_and_failure_pipeline(client,app):
    assert login(client).status_code==200
    rid=start(client,"Pass verification")
    r=wait_terminal(app,rid)
    assert r["status"]=="PASSED",r["log"]
    assert r["total_tests"]==8 and r["failed_tests"]==0
    assert "HTTP 200 /health" in r["log"]
    st=query(app.config["DATABASE"],"SELECT name,status FROM stages WHERE run_id=? ORDER BY ordinal",(rid,))
    assert st[4]["status"]=="SKIPPED" and st[5]["status"]=="SKIPPED" and st[6]["status"]=="PASSED"
    assert client.get("/runs/"+rid).status_code==200
    assert client.get("/api/runs/"+rid).get_json()["status"]=="PASSED"
    assert client.get("/runs/"+rid+"/report").status_code==200
    assert b"LOCAL CHECKS PASSED" in client.get("/runs/"+rid+"/log").data
    failed=start(client,"Intentional failure gate",True)
    r=wait_terminal(app,failed)
    assert r["status"]=="FAILED" and r["failed_tests"]==1 and r["total_tests"]==9
    stages=query(app.config["DATABASE"],"SELECT name,status FROM stages WHERE run_id=? ORDER BY ordinal",(failed,))
    assert stages[3]["status"]=="FAILED" and all(s["status"]=="SKIPPED" for s in stages[4:])
    assert b"Intentional failure gate" in client.get("/runs/export.csv").data
    # Non-owner cannot view another account's run.
    other=app.test_client()
    register(other,"otheruser");login(other,"otheruser","StrongPassword!123")
    assert other.get("/runs/"+rid).status_code==404
    assert other.get("/api/runs/"+rid).status_code==404

def test_profile_and_password(client,app):
    login(client)
    t=token(client,"/profile")
    r=client.post("/profile",data={"csrf_token":t,"full_name":"Admin Updated","phone":"9876543210","organization":"College","department":"CSE","city":"Vijayawada","state":"Andhra Pradesh"})
    assert r.status_code==302
    assert b"Admin Updated" in client.get("/profile").data
    t=token(client,"/profile")
    r=client.post("/profile/password",data={"csrf_token":t,"current_password":"Admin@12345!","password":"NewPassword!123","confirm_password":"NewPassword!123"})
    assert r.status_code==302
    assert b"Password changed" in client.get("/profile").data

def test_jenkins_client_validates_queue_id(monkeypatch):
    c=JenkinsClient({"JENKINS_URL":"http://localhost:8080","JENKINS_JOB":"team/deployflow","JENKINS_USER":"user","JENKINS_TOKEN":"fake"})
    class Reply:
        status_code=201
        headers={"Location":"https://untrusted.example/queue/item/42/"}
    monkeypatch.setattr(c,"get",lambda *args,**kwargs:None)
    captured={}
    def call(method,path,**kwargs):
        captured.update(path=path,data=kwargs["data"]);return Reply()
    monkeypatch.setattr(c,"req",call)
    assert c.trigger(True)==42
    assert captured["path"]=="job/team/job/deployflow/buildWithParameters" and captured["data"]=={"DEMO_FAILURE":"true"}
    with pytest.raises(PipelineError):
        JenkinsClient({"JENKINS_URL":"file:///etc","JENKINS_JOB":"deployflow","JENKINS_USER":"u","JENKINS_TOKEN":"t"})

def test_junit_parse(tmp_path):
    p=tmp_path/"junit.xml";p.write_text('<testsuites><testsuite tests="3" failures="1" errors="1" skipped="0"/></testsuites>')
    assert parse_junit(p)=={"total_tests":3,"failed_tests":2,"skipped_tests":0}
