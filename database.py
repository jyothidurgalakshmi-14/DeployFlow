"""PyMySQL production storage; SQLite is an optional isolated test/demo backend."""
import hashlib
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from werkzeug.security import generate_password_hash

try:
    import pymysql
except ImportError:
    pymysql = None

ROOT = Path(__file__).resolve().parent
STAGES = ["Checkout", "Install dependencies", "Build application", "Automated tests", "Docker image", "Deploy container", "Verify deployment"]
INTEGRITY_ERRORS = (sqlite3.IntegrityError,) + ((pymysql.err.IntegrityError,) if pymysql else ())

def now():
    return int(time.time() * 1000)

def new_id():
    return str(uuid.uuid4())

class MySQLConnection:
    """Small DB-API adapter so every query stays parameterized on either backend."""
    def __init__(self, raw):
        self.raw = raw
    def execute(self, sql, values=()):
        cursor = self.raw.cursor()
        cursor.execute(sql.replace('?', '%s'), values)
        return cursor
    def executemany(self, sql, values):
        cursor = self.raw.cursor()
        cursor.executemany(sql.replace('?', '%s'), values)
        return cursor

def mysql_open(config, include_database=True):
    if pymysql is None:
        raise RuntimeError("PyMySQL is missing. Run INSTALL_REQUIREMENTS.bat.")
    kwargs=dict(host=config['host'], port=config['port'], user=config['user'], password=config['password'],
                charset='utf8mb4', cursorclass=pymysql.cursors.DictCursor, connect_timeout=8, read_timeout=30, write_timeout=30,
                autocommit=False)
    if include_database:
        kwargs['database']=config['database']
    return pymysql.connect(**kwargs)

@contextmanager
def connection(path, write=False):
    if isinstance(path, dict):
        raw = mysql_open(path)
        db = MySQLConnection(raw)
        lock = 'deployflow_' + hashlib.sha256(path['database'].encode()).hexdigest()[:32]
        try:
            # Serialize short write transactions, including the check/create run operation.
            if write and db.execute('SELECT GET_LOCK(?,30) AS acquired',(lock,)).fetchone()['acquired'] != 1:
                raise RuntimeError('Database busy; please retry.')
            yield db
            raw.commit()
        except BaseException:
            raw.rollback()
            raise
        finally:
            raw.close()  # MySQL releases its connection-level advisory lock here.
        return
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=30000")
    try:
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()

def query(path, sql, values=()):
    with connection(path) as db:
        return [dict(x) for x in db.execute(sql, values).fetchall()]

def one(path, sql, values=()):
    rows = query(path, sql, values)
    return rows[0] if rows else None

def execute(path, sql, values=()):
    with connection(path, write=True) as db:
        return db.execute(sql, values).rowcount

def initialize(config):
    data = Path(config["DATA_DIR"])
    data.mkdir(parents=True, exist_ok=True)
    path = config["DATABASE"]
    if isinstance(path, dict):
        name=path['database']
        if not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]{0,63}',name):
            raise ValueError('MYSQL_DATABASE must contain only letters, numbers and underscores.')
        try:
            raw=mysql_open(path); raw.close()
        except Exception as e:
            if pymysql is None or not isinstance(e,pymysql.err.OperationalError) or e.args[0]!=1049:
                raise
            raw=mysql_open(path,False)
            try:
                with raw.cursor() as cursor:
                    cursor.execute(f'CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
                raw.commit()
            finally:
                raw.close()
        with connection(path,write=True) as db:
            for statement in (ROOT / 'mysql_schema.sql').read_text(encoding='utf-8').split(';'):
                if statement.strip(): db.execute(statement)
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with connection(path) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
    with connection(path, write=True) as db:
        if not db.execute("SELECT id FROM users WHERE role='ADMIN'").fetchone():
            password = config["ADMIN_PASSWORD"]
            if len(password) < 12:
                raise ValueError("ADMIN_PASSWORD must have at least 12 characters.")
            db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (new_id(), "admin", "admin@deployflow.local", "System Administrator", "0000000000",
                        "DeployFlow", "DevOps", "Local", "Local", generate_password_hash(password, method="scrypt"), "ADMIN", now()))

def audit(path, actor, event, detail):
    execute(path, "INSERT INTO audit(actor_id,event,detail,created_at) VALUES(?,?,?,?)", (actor,event,str(detail)[:500],now()))
