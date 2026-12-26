import asyncio
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import PlainTextResponse

import backend.auth as auth
import backend.main as backend_main
from backend.cart import carts
from backend.main import app
import mcp_server.server as mcp_server
from mcp_server.server import validate_token


@pytest.fixture
def database_path(tmp_path, monkeypatch):
    database = tmp_path / "isolated-twiggy.sqlite3"
    production_database = Path(auth.__file__).parent / "twiggy.db"
    assert database.resolve() != production_database.resolve()
    monkeypatch.setattr(auth, "DB_PATH", database)
    return database


@pytest.fixture
def initialized_database(database_path):
    auth.initialize_database()
    return database_path


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def create_user(email, password="test-password-123"):
    with auth.get_db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users (name, email, password_hash)
            VALUES (?, ?, ?)
            """,
            (email, email, auth.hash_password(password))
        )

    return cursor.lastrowid


def create_order(user_id, order_id="test-order"):
    with auth.get_db() as connection:
        connection.execute(
            """
            INSERT INTO orders
                (order_id, user_id, total, items, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                user_id,
                100,
                "[]",
                "PLACED",
                datetime.now(timezone.utc).isoformat()
            )
        )

    return order_id


def token_headers(user_id):
    return {
        "Authorization": f"Bearer {auth.create_token(user_id)}"
    }


def test_cors_defaults_to_local_frontend_origins(monkeypatch):
    monkeypatch.delenv("TWIGGY_CORS_ALLOWED_ORIGINS", raising=False)

    assert backend_main._get_cors_allowed_origins() == [
        "http://127.0.0.1:5500",
        "http://localhost:5500"
    ]


def test_cors_accepts_configured_exact_origins(monkeypatch):
    monkeypatch.setenv(
        "TWIGGY_CORS_ALLOWED_ORIGINS",
        " HTTPS://Twiggy.Example:443, http://localhost:5500/ "
    )

    assert backend_main._get_cors_allowed_origins() == [
        "https://twiggy.example",
        "http://localhost:5500"
    ]


@pytest.mark.parametrize(
    "configured_origins",
    [
        "*",
        "https://*.example.com",
        "ftp://twiggy.example",
        "https://twiggy.example/path",
        "https://user@twiggy.example"
    ]
)
def test_cors_rejects_wildcards_and_non_origins(
    monkeypatch,
    configured_origins
):
    monkeypatch.setenv("TWIGGY_CORS_ALLOWED_ORIGINS", configured_origins)

    with pytest.raises(RuntimeError, match="exact HTTP\\(S\\) origins"):
        backend_main._get_cors_allowed_origins()


def test_cors_middleware_uses_configured_origins_without_wildcard():
    cors_middleware = next(
        middleware for middleware in app.user_middleware
        if middleware.cls is CORSMiddleware
    )

    assert cors_middleware.kwargs["allow_origins"] == (
        backend_main.CORS_ALLOWED_ORIGINS
    )
    assert "*" not in cors_middleware.kwargs["allow_origins"]


def test_mcp_allows_plain_http_only_for_loopback_clients():
    assert not mcp_server._remote_request_uses_plain_http({
        "type": "http",
        "scheme": "http",
        "client": ("127.0.0.1", 8001)
    })
    assert mcp_server._remote_request_uses_plain_http({
        "type": "http",
        "scheme": "http",
        "client": ("198.51.100.24", 8001)
    })
    assert not mcp_server._remote_request_uses_plain_http({
        "type": "http",
        "scheme": "https",
        "client": ("198.51.100.24", 8001)
    })


@pytest.mark.parametrize(
    ("client_address", "scheme", "expected_status"),
    [
        (("127.0.0.1", 8001), "http", 200),
        (("198.51.100.24", 8001), "http", 403),
        (("198.51.100.24", 8001), "https", 200)
    ]
)
def test_mcp_transport_guard_allows_local_or_encrypted_requests(
    client_address,
    scheme,
    expected_status
):
    downstream_called = []

    async def downstream(scope, receive, send):
        downstream_called.append(True)
        await PlainTextResponse("MCP reached")(scope, receive, send)

    guard = mcp_server.RequireTLSForRemoteClients(downstream)
    scope = {
        "type": "http",
        "scheme": scheme,
        "client": client_address,
        "method": "POST",
        "path": "/mcp",
        "headers": []
    }
    messages = []

    async def exercise():
        async def receive():
            return {
                "type": "http.request",
                "body": b"",
                "more_body": False
            }

        async def send(message):
            messages.append(message)

        await guard(scope, receive, send)

    asyncio.run(exercise())

    response_start = next(
        message for message in messages
        if message["type"] == "http.response.start"
    )
    assert response_start["status"] == expected_status
    assert bool(downstream_called) == (expected_status == 200)


def test_mcp_rejects_remote_bind_without_tls():
    with pytest.raises(RuntimeError, match="require TLS"):
        mcp_server.validate_tls_configuration(
            "0.0.0.0",
            None,
            None
        )


def test_mcp_rejects_partial_tls_configuration():
    with pytest.raises(RuntimeError, match="must be configured together"):
        mcp_server.validate_tls_configuration(
            "0.0.0.0",
            "cert.pem",
            None
        )


def test_mcp_accepts_remote_bind_with_tls():
    mcp_server.validate_tls_configuration(
        "0.0.0.0",
        "cert.pem",
        "key.pem"
    )


def test_mcp_launcher_passes_tls_files_to_uvicorn(monkeypatch):
    arguments = {}

    def capture_run(*_args, **kwargs):
        arguments.update(kwargs)

    monkeypatch.setattr(mcp_server.uvicorn, "run", capture_run)
    monkeypatch.setattr(mcp_server, "MCP_TLS_CERTFILE", "cert.pem")
    monkeypatch.setattr(mcp_server, "MCP_TLS_KEYFILE", "key.pem")
    mcp_server.run_server()

    assert arguments["ssl_certfile"] == "cert.pem"
    assert arguments["ssl_keyfile"] == "key.pem"


def test_eval_token_endpoint_is_disabled_without_server_secret(
    initialized_database,
    client,
    monkeypatch
):
    monkeypatch.delenv("TWIGGY_EVAL_TOKEN", raising=False)

    response = client.post(
        "/api/eval/token",
        json={"city": "Chennai"}
    )

    assert response.status_code == 404
    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0] == 0


def test_eval_token_endpoint_rejects_missing_and_invalid_secret(
    initialized_database,
    client,
    monkeypatch
):
    eval_secret = secrets.token_urlsafe(32)
    monkeypatch.setenv("TWIGGY_EVAL_TOKEN", eval_secret)
    payload = {"city": "Chennai"}

    missing = client.post("/api/eval/token", json=payload)
    invalid = client.post(
        "/api/eval/token",
        json=payload,
        headers={"X-Eval-Token": "invalid"}
    )

    assert missing.status_code == 401
    assert invalid.status_code == 401
    assert eval_secret not in missing.text
    assert eval_secret not in invalid.text
    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0] == 0


def test_eval_token_endpoint_rejects_weak_configured_secret(
    initialized_database,
    client,
    monkeypatch
):
    monkeypatch.setenv("TWIGGY_EVAL_TOKEN", "too-short")

    response = client.post(
        "/api/eval/token",
        json={"city": "Chennai"},
        headers={"X-Eval-Token": "too-short"}
    )

    assert response.status_code == 503
    assert "too-short" not in response.text
    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0] == 0


def test_eval_token_endpoint_accepts_configured_secret(
    initialized_database,
    client,
    monkeypatch
):
    eval_secret = secrets.token_urlsafe(32)
    monkeypatch.setenv("TWIGGY_EVAL_TOKEN", eval_secret)

    response = client.post(
        "/api/eval/token",
        json={"city": "Chennai"},
        headers={"X-Eval-Token": eval_secret}
    )

    assert response.status_code == 200
    assert eval_secret not in response.text
    generated = response.json()
    assert generated["token_type"] == "bearer"
    assert generated["access_token"]
    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM orders"
        ).fetchone()[0] == 0


def test_login_tokens_are_hashed_and_can_be_revoked(
    initialized_database, client
):
    create_user("login@example.test")

    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "login@example.test",
            "password": "test-password-123"
        }
    )
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]

    with auth.get_db() as connection:
        row = connection.execute(
            """
            SELECT token_hash, expires_at, revoked_at
            FROM tokens
            WHERE token_hash = ?
            """,
            (auth.hash_token(token),)
        ).fetchone()

    assert row is not None
    assert token not in row["token_hash"]
    assert row["revoked_at"] is None
    assert datetime.fromisoformat(row["expires_at"]) > datetime.now(
        timezone.utc
    )
    assert validate_token(token)

    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/auth/profile", headers=headers).status_code == 200

    logout_response = client.post("/api/auth/logout", headers=headers)
    assert logout_response.status_code == 200
    assert not validate_token(token)
    assert client.get("/api/auth/profile", headers=headers).status_code == 401


def test_expired_token_is_rejected_by_api_and_mcp(
    initialized_database, client
):
    user_id = create_user("expired@example.test")
    token = auth.create_token(user_id)
    expired_at = (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    ).isoformat()

    with auth.get_db() as connection:
        connection.execute(
            "UPDATE tokens SET expires_at = ? WHERE token_hash = ?",
            (expired_at, auth.hash_token(token))
        )

    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/auth/profile", headers=headers).status_code == 401
    assert not validate_token(token)


def test_legacy_tokens_migrate_without_changing_users_or_orders(
    database_path, client
):
    legacy_token = "legacy-test-token"
    connection = sqlite3.connect(database_path)
    try:
        connection.executescript("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE,
                phone TEXT UNIQUE,
                password_hash TEXT NOT NULL,
                name TEXT NOT NULL,
                city TEXT DEFAULT '',
                address TEXT DEFAULT '',
                diet TEXT DEFAULT 'veg',
                allergens TEXT DEFAULT '',
                budget INTEGER DEFAULT 500
            );
            CREATE TABLE tokens (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL
            );
            CREATE TABLE orders (
                order_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                total REAL NOT NULL,
                items TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
        """)
        connection.execute(
            """
            INSERT INTO users (id, email, password_hash, name)
            VALUES (1, ?, ?, ?)
            """,
            ("legacy@example.test", "test-hash", "Legacy User")
        )
        connection.execute(
            "INSERT INTO tokens (token, user_id) VALUES (?, ?)",
            (legacy_token, 1)
        )
        connection.execute(
            """
            INSERT INTO orders
                (order_id, user_id, total, items, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "preserved-order",
                1,
                100,
                "[]",
                "PLACED",
                datetime.now(timezone.utc).isoformat()
            )
        )
        connection.commit()
    finally:
        connection.close()

    auth.initialize_database()

    with auth.get_db() as connection:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(tokens)")
        }
        token_row = connection.execute(
            "SELECT token_hash, expires_at FROM tokens"
        ).fetchone()
        order = connection.execute(
            "SELECT order_id, user_id FROM orders"
        ).fetchone()
        user = connection.execute(
            "SELECT email, name FROM users WHERE id = 1"
        ).fetchone()

    assert "token" not in columns
    assert token_row["token_hash"] == auth.hash_token(legacy_token)
    assert datetime.fromisoformat(token_row["expires_at"]) > datetime.now(
        timezone.utc
    )
    assert order["order_id"] == "preserved-order"
    assert order["user_id"] == 1
    assert user["email"] == "legacy@example.test"
    assert user["name"] == "Legacy User"
    assert client.get(
        "/api/auth/profile",
        headers={"Authorization": f"Bearer {legacy_token}"}
    ).status_code == 200
    assert validate_token(legacy_token)


def test_orders_and_carts_are_scoped_to_authenticated_user(
    initialized_database, client
):
    owner_id = create_user("owner@example.test")
    other_id = create_user("other@example.test")
    order_id = create_order(owner_id)
    carts.clear()
    carts[owner_id] = {"D0001": 2}

    owner_headers = token_headers(owner_id)
    other_headers = token_headers(other_id)

    own_order = client.get(
        f"/api/orders/{order_id}",
        headers=owner_headers
    )
    other_order = client.get(
        f"/api/orders/{order_id}",
        headers=other_headers
    )
    assert own_order.status_code == 200
    assert own_order.json()["order_id"] == order_id
    assert other_order.status_code == 404
    assert client.get("/api/orders", headers=other_headers).json() == []
    assert client.get("/api/cart", headers=other_headers).json()["cart"] == {}
    assert client.get("/api/cart", headers=owner_headers).json()["cart"] == {
        "D0001": 2
    }

    carts.clear()


def test_database_enforces_foreign_keys_rolls_back_and_closes(
    initialized_database
):
    with auth.get_db() as connection:
        assert connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0] == 1

    with pytest.raises(sqlite3.IntegrityError):
        with auth.get_db() as connection:
            connection.execute(
                """
                INSERT INTO orders
                    (order_id, user_id, total, items, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    "orphan-order",
                    999999,
                    100,
                    "[]",
                    "PLACED",
                    datetime.now(timezone.utc).isoformat()
                )
            )

    closed_connection = None
    with pytest.raises(RuntimeError):
        with auth.get_db() as connection:
            closed_connection = connection
            connection.execute(
                """
                INSERT INTO users (name, email, password_hash)
                VALUES (?, ?, ?)
                """,
                ("Rollback User", "rollback@example.test", "test-hash")
            )
            raise RuntimeError("rollback test")

    assert closed_connection is not None
    with pytest.raises(sqlite3.ProgrammingError):
        closed_connection.execute("SELECT 1")

    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM users WHERE email = ?",
            ("rollback@example.test",)
        ).fetchone()[0] == 0
