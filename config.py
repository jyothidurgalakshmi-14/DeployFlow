from pathlib import Path
import os
import secrets
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

def truth(name, default=False):
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes"}

def get_config():
    data = Path(os.environ.get("DATA_DIR", str(ROOT / "data"))).resolve()
    backend = os.getenv("DB_BACKEND", "mysql").lower()
    if backend not in {"mysql", "sqlite"}:
        raise ValueError("DB_BACKEND must be mysql or sqlite.")
    database = str(data / "deployflow.db") if backend == "sqlite" else {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"), "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"), "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": os.getenv("MYSQL_DATABASE", "deployflow"),
    }
    return {
        "DATA_DIR": data, "DATABASE": database,
        "SECRET_KEY": os.getenv("SECRET_KEY", ""), "ADMIN_PASSWORD": os.getenv("ADMIN_PASSWORD", "Admin@12345!"),
        "SESSION_COOKIE_HTTPONLY": True, "SESSION_COOKIE_SAMESITE": "Strict",
        "SESSION_COOKIE_SECURE": truth("COOKIE_SECURE"), "SESSION_IDLE_SECONDS": 1800,
        "MAX_CONTENT_LENGTH": 512 * 1024,
        "JENKINS_URL": os.getenv("JENKINS_URL", "").rstrip("/"),
        "JENKINS_JOB": os.getenv("JENKINS_JOB", "deployflow"),
        "JENKINS_USER": os.getenv("JENKINS_USER", ""), "JENKINS_TOKEN": os.getenv("JENKINS_TOKEN", ""),
        "ALLOW_USER_JENKINS": truth("ALLOW_USER_JENKINS"),
        "DEPLOYED_URL": os.getenv("DEPLOYED_URL", "http://localhost:8081"),
        "HOST": os.getenv("HOST", "127.0.0.1"), "PORT": int(os.getenv("PORT", "5000")),
        "JENKINS_POLL_SECONDS": 3, "JENKINS_MONITOR_TIMEOUT": 1800,
        "LOCAL_TIMEOUT": 180,
    }

def persistent_secret(data):
    data.mkdir(parents=True, exist_ok=True)
    p = data / "session.key"
    if not p.exists():
        try:
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as out:
                out.write(secrets.token_hex(32))
        except FileExistsError:
            pass
    return p.read_text().strip()
