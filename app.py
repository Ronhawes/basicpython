from dotenv import load_dotenv
load_dotenv(override=True)

import os
from datetime import datetime
from functools import wraps
from zoneinfo import ZoneInfo

import psycopg2
from flask import Flask, render_template, request, redirect, session, url_for
from db import check_login, fetch_all

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
TZ = ZoneInfo("Africa/Nairobi")


def today():
    return datetime.now(TZ).date()


def fmt_range(s, e):
    if s == e:
        return f"{s.day} {s.strftime('%b %Y')}"
    if s.month == e.month and s.year == e.year:
        return f"{s.day}–{e.day} {e.strftime('%b %Y')}"
    return f"{s.day} {s.strftime('%b')} – {e.day} {e.strftime('%b %Y')}"


app.jinja_env.globals["fmt_range"] = fmt_range


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def get_featured():
    """Tournament to feature: from 3 days before its start until it ends,
    otherwise the next one, otherwise the most recent."""
    t = today()
    rows = fetch_all(
        "SELECT * FROM tournaments "
        "WHERE %s BETWEEN start_date - 3 AND end_date "
        "ORDER BY start_date LIMIT 1", (t,))
    if rows:
        return rows[0], ("live" if rows[0]["start_date"] <= t else "soon")

    rows = fetch_all(
        "SELECT * FROM tournaments WHERE start_date > %s "
        "ORDER BY start_date LIMIT 1", (t,))
    if rows:
        return rows[0], "next"

    rows = fetch_all("SELECT * FROM tournaments ORDER BY start_date DESC LIMIT 1")
    if rows:
        return rows[0], "past"
    return None, None


def localize(m):
    local = m["scheduled_at"].astimezone(TZ)
    m["time"] = local.strftime("%H:%M")
    m["when"] = local.strftime("%a %d %b, %H:%M")
    m["day"] = local.date()
    return m


def group_by_day(matches):
    days = {}
    for m in matches:
        localize(m)
        days.setdefault(m["day"], []).append(m)
    return list(days.items())


@app.errorhandler(psycopg2.Error)
def db_error(e):
    print(e)
    return "Database error. Check DATABASE_URL in your .env file.", 500


@app.route("/", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            error = "Please fill in both fields"
        else:
            try:
                valid = check_login(username, password)
            except psycopg2.Error as e:
                print(e)
                error = "Database error"
            else:
                if valid:
                    session["user"] = username
                    return redirect(url_for("dashboard"))
                error = "Invalid username or password"

    return render_template("login.html", error=error)


@app.route("/dashboard")
@login_required
def dashboard():
    tour, phase = get_featured()
    days_until = (tour["start_date"] - today()).days if tour else None
    upcoming = fetch_all(
        "SELECT * FROM tournaments WHERE start_date > %s AND id <> %s "
        "ORDER BY start_date LIMIT 12",
        (today(), tour["id"] if tour else 0))
    past = fetch_all(
        "SELECT * FROM tournaments WHERE end_date < %s "
        "ORDER BY end_date DESC LIMIT 12", (today(),))
    return render_template("dashboard.html", user=session["user"], active="home",
                           tour=tour, phase=phase, days_until=days_until,
                           upcoming=upcoming, past=past)


@app.route("/schedule")
@login_required
def schedule():
    tid = request.args.get("t", type=int)
    tour = None
    if tid:
        rows = fetch_all("SELECT * FROM tournaments WHERE id = %s", (tid,))
        tour = rows[0] if rows else None
    if tour is None:
        tour, _ = get_featured()

    to_play, played = [], []
    if tour:
        rows = fetch_all(
            "SELECT * FROM matches WHERE tournament_id = %s "
            "ORDER BY scheduled_at", (tour["id"],))
        to_play = group_by_day([m for m in rows if m["status"] != "finished"])
        played = group_by_day(
            [m for m in reversed(rows) if m["status"] == "finished"])
    return render_template("schedule.html", user=session["user"],
                           active="schedule", tour=tour,
                           to_play=to_play, played=played)

@app.route("/now")
@login_required
def now():
    live = fetch_all(
        "SELECT m.*, t.name AS tournament FROM matches m "
        "JOIN tournaments t ON t.id = m.tournament_id "
        "WHERE m.status = 'live' ORDER BY m.scheduled_at")
    coming = fetch_all(
        "SELECT m.*, t.name AS tournament FROM matches m "
        "JOIN tournaments t ON t.id = m.tournament_id "
        "WHERE m.status = 'scheduled' AND m.scheduled_at >= now() "
        "ORDER BY m.scheduled_at LIMIT 5")
    for m in live + coming:
        localize(m)
    return render_template("now.html", user=session["user"], active="now",
                           live=live, coming=coming)


@app.route("/standing")
@login_required
def standing():
    cat = request.args.get("c", "men")
    if cat not in ("men", "women"):
        cat = "men"
    rows = fetch_all(
    "SELECT rank, player, tournaments, points, updated_on FROM rankings "
    "WHERE category = %s ORDER BY rank, player", (cat,))
    updated = max((r["updated_on"] for r in rows), default=None)
    return render_template("standing.html", user=session["user"],
                           active="standing", cat=cat, rows=rows,
                           updated=updated)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)