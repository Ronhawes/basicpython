from dotenv import load_dotenv
load_dotenv()
import os
import psycopg2
from flask import Flask, render_template, request, redirect, session, url_for
from db import check_login

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]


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
def dashboard():
    if "user" not in session:
        return redirect(url_for("login"))
    return render_template("dashboard.html", user=session["user"], active="home")


def simple_page(title, active):
    if "user" not in session:
        return redirect(url_for("login"))
    return render_template("page.html", title=title, active=active,
                           user=session["user"])


@app.route("/schedule")
def schedule():
    return simple_page("Schedule", "schedule")


@app.route("/now")
def now():
    return simple_page("Now", "now")


@app.route("/standing")
def standing():
    return simple_page("Standing", "standing")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)