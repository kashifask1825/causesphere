import json, os, re
from datetime import date
from flask import render_template, request, redirect, session, flash, abort, send_from_directory, Response
from fpdf import FPDF

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
STATES = dict(line.split(":") for line in """Andhra Pradesh:Visakhapatnam,Vijayawada
Arunachal Pradesh:Itanagar
Assam:Guwahati,Silchar
Bihar:Patna,Gaya
Chhattisgarh:Raipur,Bilaspur
Goa:Panaji,Margao
Gujarat:Ahmedabad,Surat,Vadodara
Haryana:Gurugram,Faridabad
Himachal Pradesh:Shimla
Jharkhand:Ranchi,Jamshedpur
Karnataka:Bengaluru,Mysuru,Mangaluru
Kerala:Kochi,Thiruvananthapuram
Madhya Pradesh:Bhopal,Indore
Maharashtra:Mumbai,Thane,Navi Mumbai,Pune,Nagpur,Nashik
Manipur:Imphal
Meghalaya:Shillong
Mizoram:Aizawl
Nagaland:Kohima,Dimapur
Odisha:Bhubaneswar,Cuttack
Punjab:Ludhiana,Amritsar
Rajasthan:Jaipur,Jodhpur
Sikkim:Gangtok
Tamil Nadu:Chennai,Coimbatore
Telangana:Hyderabad,Warangal
Tripura:Agartala
Uttar Pradesh:Lucknow,Kanpur,Varanasi
Uttarakhand:Dehradun
West Bengal:Kolkata,Howrah
Andaman and Nicobar Islands:Port Blair
Chandigarh:Chandigarh
Dadra and Nagar Haveli and Daman and Diu:Daman,Silvassa
Delhi:New Delhi
Jammu and Kashmir:Srinagar,Jammu
Ladakh:Leh
Lakshadweep:Kavaratti
Puducherry:Puducherry""".split("\n"))
STATES = {s: c.split(",") + ["Other"] for s, c in STATES.items()}
LABELS = dict(title="Title", last_name="Last name / Surname", first_name="First name", middle_name="Middle name",
    gender="Gender", dob="Date of birth", roll="Enrolment / Roll number", college="College name",
    college_address="College address", course="Course", year="Year", father="Father's name",
    father_job="Father's occupation", mother="Mother's name", mother_job="Mother's occupation",
    address="Home address", state="State", city="City", other_city="Other city", pin="PIN code",
    phone="Telephone number", income_source="Source of income", income="Annual family income (Rs)",
    place="Place", date="Date")
OPTIONAL = {"middle_name", "father", "father_job", "mother", "mother_job", "other_city"}
DOCS = [("photo", "Passport size photo"), ("signature", "Signature"), ("id_proof", "Student ID proof"),
    ("college_front", "College ID (front)"), ("college_back", "College ID (back)"),
    ("parent", "Father's or mother's ID"), ("domicile", "Domicile certificate"), ("income", "Income certificate")]

def kind(file):
    head = file.read(8)
    file.seek(0)
    if head.startswith(b"\xff\xd8\xff"): return "jpg"
    if head.startswith(b"\x89PNG"): return "png"
    if head.startswith(b"%PDF"): return "pdf"

def add_student_routes(app, query):
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

    def setup():
        query("CREATE TABLE IF NOT EXISTS applications (user_id INT PRIMARY KEY, data LONGTEXT, id_type VARCHAR(20))")

    def student():
        user = query("SELECT * FROM users WHERE id=%s", (session.get("user_id", 0),))
        if not user or user["role"] != "student":
            flash("Please log in as a student.")
            abort(redirect("/login"))
        setup()
        return user["id"]

    def saved(uid):
        return query("SELECT * FROM applications WHERE user_id=%s", (uid,))

    def uploaded(uid):
        path = os.path.join(FOLDER, str(uid))
        return {n.rsplit(".", 1)[0]: n for n in os.listdir(path)} if os.path.isdir(path) else {}

    @app.route("/application", methods=["GET", "POST"])
    def application():
        uid = student()
        row = saved(uid)
        data = json.loads(row["data"]) if row else {}
        if request.method == "POST":
            data = {k: request.form.get(k, "").strip()[:200] for k in LABELS}
            data["income_source"] = ", ".join(request.form.getlist("income_source"))
            missing = [LABELS[k] for k in LABELS if k not in OPTIONAL and not data[k]]
            if missing:
                flash("Please fill: " + ", ".join(missing))
            elif not (data["father"] and data["father_job"]) and not (data["mother"] and data["mother_job"]):
                flash("Enter name and occupation of at least one parent.")
            elif not all(v.isascii() for v in data.values()):
                flash("Please fill the form in English.")
            elif not re.fullmatch(r"[0-9]{10}", data["phone"]) or not re.fullmatch(r"[0-9]{6}", data["pin"]):
                flash("Telephone must be 10 digits and PIN code 6 digits.")
            elif "No income" in data["income_source"] and "," in data["income_source"]:
                flash("Do not tick other sources with No income.")
            else:
                query("REPLACE INTO applications (user_id, data) VALUES (%s,%s)", (uid, json.dumps(data)))
                return redirect("/application/done")
        return render_template("application.html", d=data, states=STATES, today=date.today().isoformat())

    @app.route("/application/done")
    def done():
        if not saved(student()):
            return redirect("/application")
        return render_template("done.html")

    @app.route("/application/pdf")
    def pdf():
        row = saved(student())
        if not row:
            return redirect("/application")
        data = json.loads(row["data"])
        doc = FPDF()
        doc.add_page()
        doc.set_font("Helvetica", "B", 16)
        doc.cell(0, 10, "CauseSphere - Student Application Form", align="C", new_x="LMARGIN", new_y="NEXT")
        for key, label in LABELS.items():
            if data.get(key):
                doc.set_font("Helvetica", "B", 10)
                doc.cell(55, 7, label, border=1)
                doc.set_font("Helvetica", "", 10)
                doc.multi_cell(0, 7, data[key], border=1, new_x="LMARGIN", new_y="NEXT")
        doc.ln(8)
        doc.multi_cell(0, 7, "I declare that the above information is true.\n\nSignature: ______________________")
        return Response(bytes(doc.output()), mimetype="application/pdf")

    @app.route("/documents", methods=["GET", "POST"])
    def documents():
        uid = student()
        row = saved(uid)
        if not row:
            return redirect("/application")
        have = uploaded(uid)
        if request.method == "POST":
            path = os.path.join(FOLDER, str(uid))
            os.makedirs(path, exist_ok=True)
            for key, label in DOCS:
                file = request.files.get(key)
                if not file or not file.filename:
                    continue
                ext = kind(file)
                if not ext or (ext == "pdf" and key in ("photo", "signature")):
                    flash(label + ": upload a JPG or PNG file (PDF only for documents).")
                    continue
                if key in have:
                    os.remove(os.path.join(path, have[key]))
                file.save(os.path.join(path, f"{key}.{ext}"))
            if request.form.get("id_type") in ("Aadhaar", "PAN"):
                query("UPDATE applications SET id_type=%s WHERE user_id=%s", (request.form["id_type"], uid))
            if all(key in uploaded(uid) for key, _ in DOCS):
                flash("All documents uploaded.")
            else:
                flash("Saved. Some documents are still missing.")
            return redirect("/documents")
        return render_template("documents.html", docs=DOCS, have=have, id_type=row["id_type"])

    @app.route("/documents/<key>")
    def document(key):
        uid = student()
        have = uploaded(uid)
        if key not in have:
            abort(404)
        return send_from_directory(os.path.join(FOLDER, str(uid)), have[key])
