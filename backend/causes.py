import os, secrets, datetime
from flask import render_template, request, redirect, session, flash, abort, send_from_directory

FOLDER = os.path.join(os.path.dirname(__file__), "uploads")
FEES = ["Tuition fee", "Exam fee", "Hostel fee", "Books and material", "Other"]
TEXT = ["title", "college", "course", "roll_no", "fee_type", "story"]
DOCS = [("id_card", "College ID card", True), ("fee_proof", "Fee structure or fee notice", True),
        ("income_proof", "Family income proof (optional)", False)]

def init_table(query):
    query("""CREATE TABLE IF NOT EXISTS campaigns (
        id INT AUTO_INCREMENT PRIMARY KEY, user_id INT, title VARCHAR(100), college VARCHAR(120),
        course VARCHAR(80), roll_no VARCHAR(40), fee_type VARCHAR(40), story TEXT,
        amount INT, raised INT DEFAULT 0, deadline VARCHAR(10), id_card VARCHAR(80),
        fee_proof VARCHAR(80), income_proof VARCHAR(80), status VARCHAR(10) DEFAULT 'pending',
        remark VARCHAR(200))""")

def add_routes(app, query):
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

    def me():
        return query("SELECT * FROM users WHERE id=%s", (session.get("user_id", 0),))

    def token():
        return session.setdefault("csrf", secrets.token_hex(16))
    app.jinja_env.globals["csrf"] = token

    def check_token():
        if not secrets.compare_digest(request.form.get("csrf", "").encode(), token().encode()):
            abort(400)

    @app.route("/campaigns")
    def campaigns():
        rows = query("SELECT * FROM campaigns WHERE status='approved' ORDER BY deadline", many=True)
        return render_template("campaigns.html", rows=rows)

    @app.route("/campaigns/new", methods=["GET", "POST"])
    def new_campaign():
        user = me()
        if not user or user["role"] != "student":
            flash("Login as a student to start a campaign.")
            return redirect("/login")
        if request.method == "POST":
            check_token()
            f = request.form
            data = {k: f.get(k, "").strip() for k in TEXT}
            files, error = {}, None
            try:
                amount = int(f["amount"])
                late = datetime.date.fromisoformat(f["deadline"]) <= datetime.date.today()
            except ValueError:
                amount, late = 0, True
            if not all(data.values()) or data["fee_type"] not in FEES:
                error = "Fill all the details."
            elif not 500 <= amount <= 500000 or late:
                error = "Amount must be 500 to 500000 and the last date must be in the future."
            for name, label, needed in DOCS:
                up = request.files.get(name)
                ext = os.path.splitext(up.filename)[1].lower() if up and up.filename else ""
                if ext in (".pdf", ".jpg", ".jpeg", ".png"):
                    files[name] = (up, secrets.token_hex(16) + ext)
                elif ext or needed:
                    error = error or f"Upload {label} as PDF, JPG or PNG."
            if not error:
                os.makedirs(FOLDER, exist_ok=True)
                for up, saved in files.values():
                    up.save(os.path.join(FOLDER, saved))
                row = dict(data, user_id=user["id"], amount=amount, deadline=f["deadline"],
                           **{n: files[n][1] if n in files else "" for n, _, _ in DOCS})
                query(f"INSERT INTO campaigns ({','.join(row)}) VALUES ({','.join(['%s'] * len(row))})",
                      list(row.values()))
                flash("Campaign sent for admin approval.")
                return redirect("/dashboard")
            flash(error)
        return render_template("new_campaign.html", fees=FEES, docs=DOCS)

    @app.route("/admin", methods=["GET", "POST"])
    def admin():
        user = me()
        if not user or user["role"] != "admin":
            abort(403)
        if request.method == "POST":
            check_token()
            status = "approved" if request.form.get("action") == "approve" else "rejected"
            query("UPDATE campaigns SET status=%s, remark=%s WHERE id=%s AND status='pending'",
                  (status, request.form.get("remark", "")[:200], request.form["id"]))
            return redirect("/admin")
        rows = query("SELECT * FROM campaigns WHERE status='pending'", many=True)
        return render_template("admin.html", rows=rows, docs=DOCS)

    @app.route("/document/<int:cid>/<kind>")
    def document(cid, kind):
        user = me()
        row = query("SELECT * FROM campaigns WHERE id=%s", (cid,))
        if not user or not row or kind not in [d[0] for d in DOCS] or not row[kind]:
            abort(404)
        if user["role"] != "admin" and user["id"] != row["user_id"]:
            abort(403)
        return send_from_directory(FOLDER, row[kind])
