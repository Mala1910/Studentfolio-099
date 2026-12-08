#!/usr/bin/env python3
"""Creates a demo admin and a fully filled demo student so you can see everything immediately.

    python seed.py

Student: student@demo.com / Student123
Admin:   admin@demo.com   / Admin12345
"""
import os
import shutil
import time
import uuid

from werkzeug.security import generate_password_hash

import app as studentfolio

TINY_PDF = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
            b"4 0 obj<</Length 62>>stream\nBT /F1 18 Tf 30 100 Td (Sample Certificate) Tj ET\nendstream endobj\n"
            b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")


def main():
    with studentfolio.app.app_context():
        db = studentfolio.get_db()
        now = int(time.time())
        for email in ("student@demo.com", "admin@demo.com"):
            db.execute("DELETE FROM users WHERE email=?", (email,))
        db.execute("INSERT INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)",
                   ("admin@demo.com", generate_password_hash("Admin12345"), "admin", now))
        uid = db.execute("INSERT INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)",
                         ("student@demo.com", generate_password_hash("Student123"), "student", now)).lastrowid
        db.execute("""INSERT INTO profiles(user_id,full_name,headline,phone,location,summary,linkedin,github,slug,theme,resume_template)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                   (uid, "Aarav Krishnan", "Final-year CSE student | Full-stack developer", "+91 98765 43210",
                    "Coimbatore, India", "", "https://linkedin.com/in/aarav-demo", "https://github.com/aarav-demo",
                    "aarav-krishnan", "aurora", "modern"))
        db.execute("INSERT INTO education(user_id,institution,degree,field,start_year,end_year,grade) VALUES(?,?,?,?,?,?,?)",
                   (uid, "PSG College of Technology", "B.E.", "Computer Science", "2023", "2027", "8.7 CGPA"))
        db.execute("INSERT INTO education(user_id,institution,degree,field,start_year,end_year,grade) VALUES(?,?,?,?,?,?,?)",
                   (uid, "Sri Vidya Matric Hr Sec School", "Higher Secondary", "Maths & Computer Science", "2021", "2023", "94%"))
        for n, lv, cat in [("Python", 5, "Technical"), ("JavaScript", 4, "Technical"), ("React", 4, "Technical"),
                           ("SQL", 4, "Technical"), ("Flask", 4, "Technical"), ("Git", 4, "Tools"),
                           ("Docker", 3, "Tools"), ("Figma", 3, "Tools"), ("Tamil", 5, "Languages"),
                           ("English", 4, "Languages"), ("Team leadership", 4, "Soft skills")]:
            db.execute("INSERT INTO skills(user_id,name,level,category) VALUES(?,?,?,?)", (uid, n, lv, cat))
        db.execute("INSERT INTO projects(user_id,title,description,tech,link) VALUES(?,?,?,?,?)",
                   (uid, "Campus Placement Tracker",
                    "Built a Flask + SQLite web app used by 600+ students to track placement drives\n"
                    "Automated eligibility emails, cutting coordinator effort by 70%\nDesigned a role-based admin dashboard",
                    "Python, Flask, SQLite, Bootstrap", "https://github.com/aarav-demo/placement-tracker"))
        db.execute("INSERT INTO projects(user_id,title,description,tech,link) VALUES(?,?,?,?,?)",
                   (uid, "Smart Expense Splitter",
                    "Developed a React PWA to split group expenses with offline support\nImplemented debt-simplification algorithm reducing transactions by 40%",
                    "React, Node.js, IndexedDB", "https://github.com/aarav-demo/expense-splitter"))
        db.execute("INSERT INTO experience(user_id,company,role,start,end,description) VALUES(?,?,?,?,?,?)",
                   (uid, "TechNova Solutions", "Software Engineering Intern", "Jun 2026", "Aug 2026",
                    "Developed REST APIs in Flask serving 10k+ daily requests\nWrote 45 unit tests, raising coverage from 52% to 88%\nCollaborated with a 5-member team in Agile sprints"))
        db.execute("INSERT INTO achievements(user_id,text) VALUES(?,?)", (uid, "Winner, Smart India Hackathon 2026 internal round (120 teams)"))
        db.execute("INSERT INTO achievements(user_id,text) VALUES(?,?)", (uid, "Led the college coding club of 200+ members"))
        for title, issuer, date, status in [("AWS Cloud Practitioner", "Amazon Web Services", "2026-03", "verified"),
                                            ("Python for Everybody", "Coursera", "2025-11", "pending")]:
            name = f"{uuid.uuid4().hex}.pdf"
            with open(os.path.join(studentfolio.UPLOAD_DIR, name), "wb") as f:
                f.write(TINY_PDF)
            db.execute("""INSERT INTO certificates(user_id,title,issuer,issue_date,filename,original_name,status,created_at)
                          VALUES(?,?,?,?,?,?,?,?)""", (uid, title, issuer, date, name, title.lower().replace(" ", "_") + ".pdf", status, now))
        db.commit()
    print("Seeded.\n  Student: student@demo.com / Student123\n  Admin:   admin@demo.com / Admin12345")


if __name__ == "__main__":
    main()
