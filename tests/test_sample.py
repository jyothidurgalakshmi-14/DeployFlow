import re
import pytest
from sample_app.app import create_app

@pytest.fixture
def sample(tmp_path):
    return create_app({"TESTING":True,"DATABASE":str(tmp_path/"sample.db"),"SECRET_KEY":"test-secret","APP_VERSION":"test-build"})

@pytest.fixture
def client(sample):
    return sample.test_client()

def csrf(client):
    page=client.get("/")
    return re.search(rb'name="csrf_token" value="([^"]+)"',page.data).group(1).decode()

def test_health(client):
    r=client.get("/health")
    assert r.status_code==200
    assert r.get_json()=={"status":"ok","database":"ok","version":"test-build"}

def test_home_and_version(client):
    assert b"ReleaseBoard" in client.get("/").data
    assert client.get("/api/version").get_json()["version"]=="test-build"

def test_create_task(client):
    token=csrf(client)
    r=client.post("/tasks",data={"csrf_token":token,"title":"Verify Docker deployment","description":"Check /health"},follow_redirects=True)
    assert r.status_code==200 and b"Verify Docker deployment" in r.data

def test_invalid_task(client):
    token=csrf(client)
    r=client.post("/tasks",data={"csrf_token":token,"title":"x"},follow_redirects=True)
    assert b"Title must contain" in r.data

def test_toggle_and_delete(client):
    token=csrf(client)
    client.post("/tasks",data={"csrf_token":token,"title":"Release checklist"})
    r=client.post("/tasks/1/toggle",data={"csrf_token":token},follow_redirects=True)
    assert b"Done" in r.data
    r=client.post("/tasks/1/delete",data={"csrf_token":token},follow_redirects=True)
    assert b"No tasks yet" in r.data

def test_csrf_required(client):
    assert client.post("/tasks",data={"title":"Unauthorized task"}).status_code==403

def test_persistence(sample,client):
    token=csrf(client)
    client.post("/tasks",data={"csrf_token":token,"title":"Persisted release task"})
    second=create_app({"TESTING":True,"DATABASE":sample.config["DATABASE"],"SECRET_KEY":"test-secret","APP_VERSION":"next"})
    assert b"Persisted release task" in second.test_client().get("/").data

def test_missing_task(client):
    token=csrf(client)
    assert client.post("/tasks/999/toggle",data={"csrf_token":token}).status_code==404
