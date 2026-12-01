import os
import bcrypt
import psycopg2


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


def create_table():
    run("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        )
    """)
    # blocks access through Supabase's web API
    run("ALTER TABLE users ENABLE ROW LEVEL SECURITY")


def add_user(username, password):
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    run("INSERT INTO users (username, password_hash) VALUES (%s, %s)",
        (username, hashed))


def check_login(username, password):
    row = run("SELECT password_hash FROM users WHERE username = %s",
              (username,))
    return row is not None and bcrypt.checkpw(password.encode(), row[0].encode())


if __name__ == "__main__":  # run this file once to set up
    create_table()
    add_user(input("New username: ").strip(), input("New password: "))
    print("User created")