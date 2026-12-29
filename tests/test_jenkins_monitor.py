from pipeline import PipelineManager, run_record
from database import initialize, one, execute, new_id, now, STAGES, connection

class FakeJenkins:
    """Protocol fixture: mirrors returned statuses, never claims a real Jenkins service."""
    def __init__(self, result): self.result=result
    def queue(self,n): return {"executable":{"number":21}}
    def build(self,n): return {"building":False,"result":self.result,"actions":[{"lastBuiltRevision":{"SHA1":"a"*40}}]}
    def stages(self,n):
        values=["SUCCESS"]*7 if self.result=="SUCCESS" else ["SUCCESS","SUCCESS","SUCCESS","FAILED","NOT_EXECUTED","NOT_EXECUTED","NOT_EXECUTED"]
        return {"stages":[{"name":name,"status":value} for name,value in zip(STAGES,values)]}
    def progressive(self,n,offset): return ("Canonical Jenkins test log\n",100)
    def test_report(self,n): return {"totalCount":8 if self.result=="SUCCESS" else 9,"failCount":0 if self.result=="SUCCESS" else 1,"skipCount":0}

def test_mocked_jenkins_monitor_pass_and_fail(tmp_path):
    config={"DATA_DIR":tmp_path,"DATABASE":str(tmp_path/"db.sqlite"),"ADMIN_PASSWORD":"Admin@12345!","JENKINS_MONITOR_TIMEOUT":2,"JENKINS_POLL_SECONDS":0,"DEPLOYED_URL":"http://localhost:8081"}
    initialize(config);path=config["DATABASE"];admin=one(path,"SELECT id FROM users WHERE role='ADMIN'")["id"]
    manager=PipelineManager(config)
    for result in ("SUCCESS","FAILURE"):
        rid=new_id()
        with connection(path,write=True) as conn:
            conn.execute("INSERT INTO runs(id,owner_id,mode,title,demo_failure,status,created_at,queue_id) VALUES(?,?,?,?,?,'QUEUED',?,?)",(rid,admin,"JENKINS","Mock test",0,now(),3))
            conn.executemany("INSERT INTO stages(run_id,ordinal,name) VALUES(?,?,?)",[(rid,i,n) for i,n in enumerate(STAGES)])
        manager._monitor(rid,run_record(path,rid),FakeJenkins(result))
        r=run_record(path,rid)
        assert r["build_number"]==21 and r["commit_sha"]=="a"*40
        if result=="SUCCESS":
            assert r["status"]=="PASSED" and r["deployed_url"]=="http://localhost:8081"
        else:
            assert r["status"]=="FAILED" and r["failed_tests"]==1 and r["deployed_url"] is None
            assert [s["status"] for s in r["stages"][4:]]==["SKIPPED"]*3
