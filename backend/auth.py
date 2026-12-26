
import re
import sqlite3
import secrets
import hashlib
import os

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Depends, Header
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field


router = APIRouter()

bearer_scheme = HTTPBearer()
optional_bearer_scheme = HTTPBearer(auto_error=False)

DB_PATH = Path(
    os.environ.get("TWIGGY_DB_PATH")
    or Path(__file__).parent / "twiggy.db"
)
TOKEN_TTL = timedelta(days=7)


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(DB_PATH)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_tokens_table(connection):
    connection.execute("""
        CREATE TABLE tokens (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)


def migrate_legacy_tokens(connection):
    legacy_tokens = connection.execute(
        "SELECT token, user_id FROM tokens"
    ).fetchall()

    connection.execute("ALTER TABLE tokens RENAME TO tokens_legacy")
    create_tokens_table(connection)

    expires_at = (
        datetime.now(timezone.utc) + TOKEN_TTL
    ).isoformat()

    for legacy_token in legacy_tokens:
        token = legacy_token["token"]
        if not isinstance(token, str) or not token:
            raise RuntimeError("Cannot migrate an invalid legacy token")

        connection.execute(
            """
            INSERT INTO tokens
                (token_hash, user_id, expires_at, revoked_at)
            VALUES (?, ?, ?, NULL)
            """,
            (
                hash_token(token),
                legacy_token["user_id"],
                expires_at
            )
        )

    connection.execute("DROP TABLE tokens_legacy")


def initialize_database():
    with get_db() as connection:
        connection.execute("BEGIN IMMEDIATE")

        # Users table
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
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
            )
        """)

        # Permanent orders table
        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                total REAL NOT NULL,
                items TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        token_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(tokens)")
        }

        if not token_columns:
            create_tokens_table(connection)
        elif "token_hash" not in token_columns:
            if not {"token", "user_id"}.issubset(token_columns):
                raise RuntimeError("Unsupported tokens table schema")
            migrate_legacy_tokens(connection)
        elif not {"user_id", "expires_at", "revoked_at"}.issubset(
            token_columns
        ):
            raise RuntimeError("Unsupported tokens table schema")

# Initialize database on startup
initialize_database()


# --------------------------------------------------
# PASSWORD SECURITY
# --------------------------------------------------

def hash_password(password):
    salt = secrets.token_hex(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt),
        100000
    ).hex()

    return f"pbkdf2_sha256${salt}${password_hash}"


def verify_password(password, stored_hash):

    if stored_hash.startswith("pbkdf2_sha256$"):

        _, salt, original_hash = stored_hash.split("$")

        new_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt),
            100000
        ).hex()

        return secrets.compare_digest(new_hash, original_hash)

    # Compatibility with earlier accounts
    old_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        b"twiggy_genie_salt",
        100000
    ).hex()

    return secrets.compare_digest(old_hash, stored_hash)


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class SignupRequest(BaseModel):
    name: str
    email: str | None = None
    phone: str | None = None
    password: str


class LoginRequest(BaseModel):
    email: str | None = None
    phone: str | None = None
    password: str


class ProfileRequest(BaseModel):
    city: str
    address: str
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = 500


class EvalTokenRequest(BaseModel):
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int = 500


# --------------------------------------------------
# TOKEN GENERATION
# --------------------------------------------------

def create_token(user_id):

    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc) + TOKEN_TTL).isoformat()

    with get_db() as connection:
        connection.execute(
            """
            INSERT INTO tokens
                (token_hash, user_id, expires_at, revoked_at)
            VALUES (?, ?, ?, NULL)
            """,
            (hash_token(token), user_id, expires_at)
        )

    return token


# --------------------------------------------------
# AUTHENTICATION
# --------------------------------------------------

def get_logged_in_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)
):

    token = credentials.credentials
    now = datetime.now(timezone.utc).isoformat()

    with get_db() as connection:
        user = connection.execute(
            """
            SELECT user_id
            FROM tokens
            WHERE token_hash = ?
              AND revoked_at IS NULL
              AND expires_at > ?
            """,
            (hash_token(token), now)
        ).fetchone()

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid, expired, or revoked login token"
        )

    return user["user_id"]


def get_optional_logged_in_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        optional_bearer_scheme
    )
) -> int | None:
    if credentials is None:
        return None

    return get_logged_in_user(credentials)


@router.post("/api/auth/logout")
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)
):
    user_id = get_logged_in_user(credentials)
    revoked_at = datetime.now(timezone.utc).isoformat()

    with get_db() as connection:
        connection.execute(
            """
            UPDATE tokens
            SET revoked_at = ?
            WHERE token_hash = ?
              AND user_id = ?
              AND revoked_at IS NULL
            """,
            (revoked_at, hash_token(credentials.credentials), user_id)
        )

    return {"message": "Logout successful"}


# --------------------------------------------------
# USER SIGNUP
# --------------------------------------------------

@router.post("/api/auth/signup")
def signup(request: SignupRequest):

    email = request.email.strip().lower() if request.email else None
    phone = request.phone.strip() if request.phone else None

    if not email and not phone:
        raise HTTPException(
            status_code=400,
            detail="Enter an email address or phone number"
        )

    if email and not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid email address"
        )

    if phone and not re.fullmatch(r"\+?[0-9]{10,15}", phone):
        raise HTTPException(
            status_code=400,
            detail="Invalid phone number"
        )

    if len(request.password) < 8:
        raise HTTPException(
            status_code=400,
            detail="Password must contain at least 8 characters"
        )

    if not request.name.strip():
        raise HTTPException(
            status_code=400,
            detail="Name is required"
        )

    with get_db() as connection:

        existing = connection.execute("""
            SELECT id FROM users
            WHERE (? IS NOT NULL AND email = ?)
               OR (? IS NOT NULL AND phone = ?)
        """, (email, email, phone, phone)).fetchone()

        if existing:
            raise HTTPException(
                status_code=409,
                detail="Account already exists. Please log in."
            )

        cursor = connection.execute("""
            INSERT INTO users (
                name, email, phone, password_hash
            )
            VALUES (?, ?, ?, ?)
        """, (
            request.name.strip(),
            email,
            phone,
            hash_password(request.password)
        ))

        user_id = cursor.lastrowid

    return {
        "message": "Account created successfully. Please log in.",
        "user_id": user_id
    }


# --------------------------------------------------
# USER LOGIN
# --------------------------------------------------

@router.post("/api/auth/login")
def login(request: LoginRequest):

    email = request.email.strip().lower() if request.email else None
    phone = request.phone.strip() if request.phone else None

    if not email and not phone:
        raise HTTPException(
            status_code=400,
            detail="Enter your email or phone number"
        )

    with get_db() as connection:

        user = connection.execute("""
            SELECT * FROM users
            WHERE (? IS NOT NULL AND email = ?)
               OR (? IS NOT NULL AND phone = ?)
        """, (email, email, phone, phone)).fetchone()

        if not user:
            raise HTTPException(
                status_code=404,
                detail="Account not found. Please sign up."
            )

        if not verify_password(
            request.password,
            user["password_hash"]
        ):
            raise HTTPException(
                status_code=401,
                detail="Incorrect password"
            )

        user_id = user["id"]

    token = create_token(user_id)

    return {
        "message": "Login successful",
        "access_token": token,
        "token_type": "bearer",
        "user_id": user_id
    }


# --------------------------------------------------
# UPDATE USER PROFILE
# --------------------------------------------------

@router.put("/api/auth/profile")
def update_profile(
    profile: ProfileRequest,
    user_id: int = Depends(get_logged_in_user)
):

    allowed_diets = [
        "veg",
        "nonveg",
        "jain",
        "eggetarian"
    ]

    if profile.diet.lower() not in allowed_diets:
        raise HTTPException(
            status_code=400,
            detail="Invalid food preference"
        )

    if profile.budget <= 0:
        raise HTTPException(
            status_code=400,
            detail="Budget must be greater than zero"
        )

    if not profile.city.strip() or not profile.address.strip():
        raise HTTPException(
            status_code=400,
            detail="City and address are required"
        )

    with get_db() as connection:

        connection.execute("""
            UPDATE users
            SET city = ?,
                address = ?,
                diet = ?,
                allergens = ?,
                budget = ?
            WHERE id = ?
        """, (
            profile.city.strip(),
            profile.address.strip(),
            profile.diet.lower(),
            ",".join(profile.allergens),
            profile.budget,
            user_id
        ))

    return {
        "message": "Profile updated successfully",
        "user_id": user_id,
        "city": profile.city,
        "address": profile.address,
        "diet": profile.diet.lower(),
        "allergens": profile.allergens,
        "budget": profile.budget
    }


# --------------------------------------------------
# VIEW USER PROFILE
# --------------------------------------------------

@router.get("/api/auth/profile")
def view_profile(
    user_id: int = Depends(get_logged_in_user)
):

    with get_db() as connection:

        user = connection.execute("""
            SELECT id, name, email, phone,
                   city, address, diet, allergens, budget
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    return {
        "user_id": user["id"],
        "name": user["name"],
        "email": user["email"],
        "phone": user["phone"],
        "city": user["city"],
        "address": user["address"],
        "diet": user["diet"],
        "allergens": (
            user["allergens"].split(",")
            if user["allergens"] else []
        ),
        "budget": user["budget"]
    }


# --------------------------------------------------
# EVALUATION TOKEN ENDPOINT
# --------------------------------------------------

def require_eval_token(
    x_eval_token: str | None = Header(default=None, alias="X-Eval-Token")
) -> None:
    configured_token = os.environ.get("TWIGGY_EVAL_TOKEN", "")
    if not configured_token.strip():
        raise HTTPException(status_code=404, detail="Not found")

    configured_token_bytes = configured_token.encode("utf-8")
    if len(configured_token_bytes) < 32:
        raise HTTPException(
            status_code=503,
            detail="Evaluation token authentication is misconfigured"
        )

    if not x_eval_token or not secrets.compare_digest(
        x_eval_token.encode("utf-8"),
        configured_token_bytes
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid evaluation token"
        )


@router.post("/api/eval/token")
def generate_eval_token(
    request: EvalTokenRequest,
    _authorized: None = Depends(require_eval_token)
):
    allowed_diets = [
        "veg",
        "nonveg",
        "jain",
        "eggetarian"
    ]

    if request.diet.lower() not in allowed_diets:
        raise HTTPException(
            status_code=400,
            detail="Invalid food preference"
        )

    if request.budget <= 0:
        raise HTTPException(
            status_code=400,
            detail="Budget must be greater than zero"
        )

    if not request.city.strip():
        raise HTTPException(
            status_code=400,
            detail="City is required"
        )

    email = f"eval_{secrets.token_hex(8)}@twiggy.local"

    with get_db() as connection:

        cursor = connection.execute("""
            INSERT INTO users (
                name, email, password_hash,
                city, diet, allergens, budget
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            "Evaluation User",
            email,
            hash_password(secrets.token_urlsafe(20)),
            request.city.strip(),
            request.diet.lower(),
            ",".join(request.allergens),
            request.budget
        ))

        user_id = cursor.lastrowid

    token = create_token(user_id)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user_id": user_id
    }
