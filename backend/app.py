import os, re, secrets, smtplib, time
from email.message import EmailMessage
import pymysql
from flask import Flask, render_template, request, redirect, session, flash
from translations import HI
from student import add_student_routes
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

@app.context_processor
def translator():
    hindi = request.cookies.get("lang") == "hi"
    return {"t": lambda text: HI.get(text, text) if hindi else text}
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# XAMPP default: user root, no password
DB = dict(host="localhost", user="root", password=os.environ.get("DB_PASSWORD", ""))

def query(sql, values=()):
    con = pymysql.connect(**DB, database="causesphere", autocommit=True,
                          cursorclass=pymysql.cursors.DictCursor)
    with con, con.cursor() as cur:
        cur.execute(sql, values)
        return cur.fetchone()

def setup_database():
    con = pymysql.connect(**DB)
    with con, con.cursor() as cur:
        cur.execute("CREATE DATABASE IF NOT EXISTS causesphere")
    query("""CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(80), role VARCHAR(10),
        email VARCHAR(120) UNIQUE, mobile CHAR(10) UNIQUE, password VARCHAR(255),
        otp VARCHAR(255), otp_expires BIGINT, otp_tries INT DEFAULT 0)""")
    query("""CREATE TABLE IF NOT EXISTS signups (
        id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(80), role VARCHAR(10),
        email VARCHAR(120), mobile CHAR(10), password VARCHAR(255),
        otp VARCHAR(255), expires BIGINT DEFAULT 0, tries INT DEFAULT 0)""")

def add_columns():
    for table in ("users", "signups"):
        for column in ("profession", "organisation", "department", "year"):
            query(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} VARCHAR(80)")

def send_otp(row_id, email, table="signups"):
    code = f"{secrets.randbelow(1000000):06d}"
    expires, tries = ("expires", "tries") if table == "signups" else ("otp_expires", "otp_tries")
    query(f"UPDATE {table} SET otp=%s, {expires}=%s, {tries}=0 WHERE id=%s",
          (generate_password_hash(code), int(time.time()) + 300, row_id))
    try:
        from mail_config import MAIL_USER, MAIL_PASSWORD
    except ImportError:
        MAIL_USER = MAIL_PASSWORD = ""
    if MAIL_USER and MAIL_PASSWORD:
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = "CauseSphere OTP", MAIL_USER, email
        msg.set_content(f"Your CauseSphere OTP is {code}. It is valid for 5 minutes.")
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as mail:
                mail.login(MAIL_USER, MAIL_PASSWORD)
                mail.send_message(msg)
            flash("OTP sent to your email. Check Spam too.")
        except (smtplib.SMTPException, OSError) as error:
            print("Email error:", error, flush=True)
            flash("Email could not be sent. Check mail_config.py, then press Resend.")
    else:
        print("\n*** DEMO OTP:", code, "***\n", flush=True)
        flash("Demo mode: the OTP is shown in the VS Code terminal.")

@app.route("/lang/<code>")
def language(code):
    response = redirect(request.referrer or "/")
    response.set_cookie("lang", "hi" if code == "hi" else "en", max_age=31536000, samesite="Lax")
    return response

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/campaigns")
def campaigns():
    return render_template("campaigns.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        name, email, mobile = f["name"].strip(), f["email"].strip().lower(), f["mobile"]
        role = "donor" if f.get("role") == "donor" else "student"
        if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", email):
            flash("Enter your name and a proper email.")
        elif not re.fullmatch(r"[0-9]{10}", mobile):
            flash("Mobile number must be exactly 10 digits.")
        elif not re.fullmatch(r"(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])(?=.*[^A-Za-z0-9]).{8,12}", f["password"]):
            flash("Password needs 8 to 12 characters with a capital, small letter, number and symbol.")
        elif role == "donor" and not f.get("profession"):
            flash("Choose your profession.")
        elif role == "student" and not (f.get("department", "").strip() and f.get("year")):
            flash("Enter your department and year.")
        elif query("SELECT id FROM users WHERE email=%s OR mobile=%s", (email, mobile)):
            flash("This email or mobile number is already registered.")
        else:
            query("DELETE FROM signups WHERE email=%s OR mobile=%s", (email, mobile))
            extra = [f.get(k, "").strip()[:80] if role == r else "" for k, r in
                     (("profession", "donor"), ("organisation", "donor"),
                      ("department", "student"), ("year", "student"))]
            query("INSERT INTO signups (name, role, email, mobile, password, profession, organisation, department, year) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                  (name, role, email, mobile, generate_password_hash(f["password"]), *extra))
            row = query("SELECT id FROM signups WHERE email=%s", (email,))
            session.clear()
            session["signup"] = row["id"]
            send_otp(row["id"], email)
            return redirect("/verify")
    return render_template("register.html", role=request.values.get("role", "student"))

@app.route("/verify", methods=["GET", "POST"])
def verify():
    row = query("SELECT * FROM signups WHERE id=%s", (session.get("signup", 0),))
    if not row:
        return redirect("/register")
    if request.method == "POST":
        query("UPDATE signups SET tries=tries+1 WHERE id=%s", (row["id"],))
        if time.time() > row["expires"] or row["tries"] >= 5:
            flash("OTP expired. Press Resend OTP.")
        elif check_password_hash(row["otp"], request.form["otp"]):
            keys = "name role email mobile password profession organisation department year".split()
            query(f"INSERT INTO users ({','.join(keys)}) VALUES ({','.join(['%s'] * len(keys))})",
                  [row[k] for k in keys])
            query("DELETE FROM signups WHERE id=%s", (row["id"],))
            session.clear()
            flash("Registration successful! You can log in now.")
            return redirect("/login")
        else:
            flash("Wrong OTP.")
    return render_template("verify.html")

@app.route("/resend", methods=["POST"])
def resend():
    row = query("SELECT * FROM signups WHERE id=%s", (session.get("signup", 0),))
    if not row:
        return redirect("/register")
    if row["expires"] - time.time() > 270:
        flash("Please wait 30 seconds before asking again.")
    else:
        send_otp(row["id"], row["email"])
    return redirect("/verify")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        value = request.form.get("login_id", "").strip().lower()
        user = query("SELECT * FROM users WHERE email=%s OR mobile=%s", (value, value))
        if user and check_password_hash(user["password"], request.form["password"]):
            session.clear()
            session["user_id"] = user["id"]
            flash("Login successful!")
            return redirect("/dashboard")
        flash("Wrong login details.")
    return render_template("login.html")

@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect("/login")
    user = query("SELECT * FROM users WHERE id=%s", (session["user_id"],))
    return render_template("dashboard.html", user=user)

@app.route("/logout")
def logout():
    session.clear()
    flash("You have logged out.")
    return redirect("/")

add_student_routes(app, query)

if __name__ == "__main__":
    setup_database()
    add_columns()
    app.run(debug=True)
