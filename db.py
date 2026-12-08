from dotenv import load_dotenv
load_dotenv()
import os
import threading
from contextlib import contextmanager

import bcrypt
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

_pool = None
_pool_lock = threading.Lock()


def _get_pool():
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = ThreadedConnectionPool(
                    1, 10, os.environ["DATABASE_URL"], sslmode="require",
                    connect_timeout=10, keepalives=1, keepalives_idle=30)
    return _pool


@contextmanager
def connection():
    """Borrows a pooled connection; commits on success, rolls back on error.
    Broken connections are thrown away instead of going back to the pool."""
    pool = _get_pool()
    conn = pool.getconn()
    broken = False
    try:
        with conn:
            yield conn
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        broken = True
        raise
    finally:
        pool.putconn(conn, close=broken or bool(conn.closed))


def run(query, params=None):
    with connection() as conn, conn.cursor() as cur:
        cur.execute(query, params)
        return cur.fetchone() if cur.description else None


def fetch_all(query, params=None):
    # reads are safe to retry once, e.g. when the server dropped an idle connection
    for attempt in (1, 2):
        try:
            with connection() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params)
                return cur.fetchall()
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            if attempt == 2:
                raise


def create_table():
    run("""
        CREATE TABLE IF NOT EXISTS app_users (
            id SERIAL PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        )
    """)
    # blocks access through Supabase's web API
    run("ALTER TABLE app_users ENABLE ROW LEVEL SECURITY")


def create_registrations_table():
    run("""
        CREATE TABLE IF NOT EXISTS registrations (
            id SERIAL PRIMARY KEY,
            tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
            level_name TEXT NOT NULL,
            full_name TEXT NOT NULL,
            contact TEXT NOT NULL,
            tshirt_size TEXT NOT NULL,
            partner_name TEXT NOT NULL,
            partner_contact TEXT NOT NULL,
            partner_tshirt_size TEXT NOT NULL,
            payment_ref TEXT NOT NULL,
            consent BOOLEAN NOT NULL,
            user_email TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # blocks access through Supabase's web API
    run("ALTER TABLE registrations ENABLE ROW LEVEL SECURITY")


def add_user(username, password):
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    run("INSERT INTO app_users (username, password_hash) VALUES (%s, %s)",
        (username, hashed))


def check_login(username, password):
    row = run("SELECT password_hash FROM app_users WHERE username = %s",
              (username,))
    return row is not None and bcrypt.checkpw(password.encode(), row[0].encode())


def get_user(email):
    rows = fetch_all("SELECT * FROM app_users WHERE email = %s", (email.lower(),))
    return rows[0] if rows else None


def create_user(name, email, password=None):
    email = email.lower()
    hashed = (bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
              if password else None)
    run("INSERT INTO app_users (username, email, name, password_hash) "
        "VALUES (%s, %s, %s, %s)", (email, email, name, hashed))


def check_login_email(email, password):
    u = get_user(email)
    if not u or not u["password_hash"]:
        return None
    ok = bcrypt.checkpw(password.encode(), u["password_hash"].encode())
    return u if ok else None


def google_user(email, name):
    u = get_user(email)
    if not u:
        create_user(name, email)
        u = get_user(email)
    return u


if __name__ == "__main__":  # run this file once to set up
    create_table()
    add_user(input("New username: ").strip(), input("New password: "))
    print("User created")
