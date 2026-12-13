"""Container support: health check, reverse-proxy setting, first-admin bootstrap."""
import importlib.util
import os
import uuid
from pathlib import Path
from unittest.mock import patch

import psycopg
import pytest
from psycopg import conninfo
from psycopg.rows import dict_row

from app import create_app

URL = os.environ.get("TEST_DATABASE_URL")
ROOT = Path(__file__).parent.parent


# ---- health check ---------------------------------------------------------------

def test_healthz_is_public_and_reports_ok(client):
    r = client.get("/healthz")                       # no login
    assert r.status_code == 200 and r.get_json() == {"status": "ok"}


def test_healthz_returns_503_when_the_database_is_down(client):
    with patch("app.db.get_conn", side_effect=RuntimeError("boom")):
        r = client.get("/healthz")
    assert r.status_code == 503 and r.get_json() == {"status": "database unavailable"}
    assert b"boom" not in r.data                     # never leaks the reason


def test_other_pages_still_require_login(client):
    assert client.get("/collections").status_code == 302


# ---- reverse proxy ---------------------------------------------------------------

def test_trust_proxy_is_off_by_default_and_wraps_the_app_when_on():
    from werkzeug.middleware.proxy_fix import ProxyFix
    with patch("app.db.ConnectionPool"):
        plain = create_app({"TESTING": True, "SECRET_KEY": "t"})
        proxied = create_app({"TESTING": True, "SECRET_KEY": "t", "TRUST_PROXY": True})
    assert not isinstance(plain.wsgi_app, ProxyFix) and isinstance(proxied.wsgi_app, ProxyFix)
    r = proxied.test_client().get("/healthz", headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "nas.lan"})
    assert r.status_code == 200


# ---- deployment files ---------------------------------------------------------------

def test_entrypoint_and_dockerfile_agree_on_the_basics():
    entry = (ROOT / "docker/entrypoint.sh").read_text()
    for step in ("scripts/init_db.py", "scripts/bootstrap_admin.py", "gunicorn run:app"):
        assert step in entry
    assert entry.index("init_db.py") < entry.index("bootstrap_admin.py") < entry.index("gunicorn")
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "USER 568:568" in dockerfile and "/healthz" in dockerfile and "requirements-bgremoval.txt" in dockerfile
    assert "libgomp1" in dockerfile and "U2NET_HOME" in dockerfile
    assert "requirements-bgremoval.txt" not in (ROOT / ".dockerignore").read_text()


def test_compose_file_is_valid_and_wires_the_services_together():
    yaml = pytest.importorskip("yaml")
    compose = yaml.safe_load((ROOT / "docker-compose.truenas.yml").read_text())
    web, db = compose["services"]["web"], compose["services"]["db"]
    assert set(compose["services"]) == {"perms", "db", "web"}
    assert web["depends_on"]["db"]["condition"] == "service_healthy"
    assert f"@db:5432/{db['environment']['POSTGRES_DB']}" in web["environment"]["DATABASE_URL"]
    assert any(v.endswith(":/data/uploads") for v in web["volumes"])
    assert web["image"].startswith("ghcr.io/")


# ---- first-admin bootstrap (needs a real database) ------------------------------------------

def _load_bootstrap():
    spec = importlib.util.spec_from_file_location("bootstrap_admin", ROOT / "scripts/bootstrap_admin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def empty_db():
    """A brand-new database with the schema applied, dropped afterwards."""
    if not URL:
        pytest.skip("TEST_DATABASE_URL not set")
    name = f"bootstrap_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    url = conninfo.make_conninfo(URL, dbname=name)
    with psycopg.connect(url) as conn:
        conn.execute((ROOT / "schema.sql").read_text())
    yield url
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


def _rows(url, sql):
    with psycopg.connect(url, row_factory=dict_row) as conn:
        return conn.execute(sql).fetchall()


def test_bootstrap_creates_admin_collection_and_default_trip_once(empty_db):
    module = _load_bootstrap()
    with patch.object(module.Config, "DATABASE_URL", empty_db):
        msg = module.bootstrap("dwayne", "a-good-password")
        assert "Created admin user 'dwayne'" in msg and "/c/my-collection/" in msg
        assert "Users already exist" in module.bootstrap("someone", "another-password")      # runs once only
    users = _rows(empty_db, "SELECT username, is_admin FROM users")
    assert users == [{"username": "dwayne", "is_admin": True}]
    assert _rows(empty_db, "SELECT m.role FROM collection_members m") == [{"role": "owner"}]
    assert _rows(empty_db, "SELECT name, is_default FROM trips") == [{"name": "Home", "is_default": True}]
    assert _rows(empty_db, "SELECT password_hash FROM users")[0]["password_hash"] != "a-good-password"


def test_bootstrap_rejects_weak_or_missing_settings_without_touching_the_database(empty_db):
    module = _load_bootstrap()
    with patch.object(module.Config, "DATABASE_URL", empty_db):
        assert "No FIRST_ADMIN_USER" in module.bootstrap("", "")
        assert "Not creating" in module.bootstrap("dwayne", "short")
        assert "Not creating" in module.bootstrap("bad name!", "a-good-password")
    assert _rows(empty_db, "SELECT 1 FROM users") == []


def test_bootstrap_adopts_a_collection_left_over_from_before_accounts_existed(empty_db):
    with psycopg.connect(empty_db) as conn:
        cid = conn.execute("INSERT INTO collections (name, slug) VALUES ('Old stuff', 'old-stuff') RETURNING id").fetchone()[0]
        conn.execute("INSERT INTO trips (collection_id, name, is_default) VALUES (%s, 'Home', true)", (cid,))
    module = _load_bootstrap()
    with patch.object(module.Config, "DATABASE_URL", empty_db):
        assert "adopted the existing collection" in module.bootstrap("dwayne", "a-good-password")
    assert _rows(empty_db, "SELECT c.slug, m.role FROM collections c JOIN collection_members m ON m.collection_id = c.id") \
        == [{"slug": "old-stuff", "role": "owner"}]


def test_create_user_script_path_for_a_fresh_database_has_one_default_trip():
    """Regression: create_user.py used to insert the 'Home' trip twice and crash on an empty database."""
    assert (ROOT / "scripts/create_user.py").read_text().count("'Home', true") == 1
