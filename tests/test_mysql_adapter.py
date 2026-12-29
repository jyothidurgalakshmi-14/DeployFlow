"""Test SQL parameter adaptation and commit/rollback without a server."""
from unittest.mock import Mock
import pytest
import database
from config import get_config

def test_mysql_adapter_transaction(monkeypatch):
    raw=Mock();cursor=raw.cursor.return_value
    cursor.fetchone.return_value={"acquired":1}
    cursor.rowcount=1
    monkeypatch.setattr(database,"mysql_open",lambda conf:raw)
    conf={"database":"deployflow_test"}
    assert database.execute(conf,"UPDATE users SET full_name=? WHERE id=?",("O'Neil","123"))==1
    calls=cursor.execute.call_args_list
    assert calls[0].args[0]=="SELECT GET_LOCK(%s,30) AS acquired"
    assert calls[1].args==("UPDATE users SET full_name=%s WHERE id=%s",("O'Neil","123"))
    raw.commit.assert_called_once();raw.close.assert_called_once()


def test_mysql_adapter_rollback(monkeypatch):
    raw=Mock();raw.cursor.return_value.fetchone.return_value={"acquired":1}
    monkeypatch.setattr(database,"mysql_open",lambda conf:raw)
    with pytest.raises(RuntimeError):
        with database.connection({"database":"deployflow_test"},write=True):
            raise RuntimeError("test rollback")
    raw.rollback.assert_called_once();raw.close.assert_called_once();raw.commit.assert_not_called()


def test_mysql_default_configuration(monkeypatch):
    monkeypatch.delenv("DB_BACKEND",raising=False)
    monkeypatch.setenv("MYSQL_PASSWORD","test-only")
    conf=get_config()["DATABASE"]
    assert isinstance(conf,dict) and conf["password"]=="test-only"
    assert "database" in conf and "host" in conf
