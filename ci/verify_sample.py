"""Actual loopback HTTP verification; temporary database and ephemeral port."""
import json
import tempfile
import threading
from pathlib import Path
from urllib.request import urlopen
from werkzeug.serving import make_server
from sample_app.app import create_app

def main():
    with tempfile.TemporaryDirectory() as tmp:
        app=create_app({"DATABASE":str(Path(tmp)/"verify.db"),"SECRET_KEY":"test-only-local-health-check-key","APP_VERSION":"local-verification"})
        server=make_server("127.0.0.1",0,app)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/health",timeout=5) as response:
                data=json.load(response)
                if response.status!=200 or data.get("status")!="ok" or data.get("database")!="ok":
                    raise RuntimeError("Health check failed")
                print("HTTP 200 /health:",json.dumps(data))
        finally:
            server.shutdown();server.server_close();thread.join(timeout=5)
if __name__=="__main__": main()
