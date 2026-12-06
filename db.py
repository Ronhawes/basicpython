from dotenv import load_dotenv
load_dotenv()
import os
import bcrypt
import psycopg2
from psycopg2.extras import RealDictCursor


def connect():
    return psycopg2.connect(
        os.environ["DATABASE_URL"], sslmode="require", connect_timeout=10
    )


def run(query, params=None):
    conn = connect()
    try:
        with conn, conn.cursor() as cur:  # commits on success
            cur.execute(query, params)
            return cur.fetchone() if cur.description else None
    finally:
        conn.close()




def fetch_all(query, params=None):
    conn = connect()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params)
            return cur.fetchall()
    finally:
        conn.close()        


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


def add_user(username, password):
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    run("INSERT INTO app_users (username, password_hash) VALUES (%s, %s)",
        (username, hashed))


def check_login(username, password):
    row = run("SELECT password_hash FROM app_users WHERE username = %s",
              (username,))
    return row is not None and bcrypt.checkpw(password.encode(), row[0].encode())


if __name__ == "__main__":  # run this file once to set up
    create_table()
    add_user(input("New username: ").strip(), input("New password: "))
    print("User created")