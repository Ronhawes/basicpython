import customtkinter as ctk
import psycopg2
from db import check_login

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

app = ctk.CTk()
app.title("Login")
app.geometry("360x360")
app.resizable(False, False)


def login(event=None):
    username = username_entry.get().strip()
    password = password_entry.get()

    if not username or not password:
        message.configure(text="Please fill in both fields", text_color="orange")
        return

    try:
        valid = check_login(username, password)
    except psycopg2.Error as e:
        print(e)
        message.configure(text="Database error", text_color="red")
        return

    if valid:
        message.configure(text="Login successful", text_color="green")
    else:
        message.configure(text="Invalid username or password", text_color="red")

title = ctk.CTkLabel(app, text="Login", font=("Arial", 24, "bold"))
title.pack(pady=(40, 20))

username_entry = ctk.CTkEntry(
    app, width=250, height=40, placeholder_text="Username"
)
username_entry.pack(pady=8)

password_entry = ctk.CTkEntry(
    app, width=250, height=40, placeholder_text="Password", show="*"
)
password_entry.pack(pady=8)

login_button = ctk.CTkButton(
    app, text="Login", width=250, height=40, command=login
)
login_button.pack(pady=(20, 8))

message = ctk.CTkLabel(app, text="")
message.pack()

app.bind("<Return>", login)  # Enter key also logs in

app.mainloop()