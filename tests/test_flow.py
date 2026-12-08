"""End-to-end tests. Run:  python -m unittest tests.test_flow -v"""
import io
import os
import re
import sys
import tempfile
import unittest

os.environ["DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as sf  # noqa: E402

PDF = b"%PDF-1.4\n%fake but valid magic\n%%EOF\n"


class Client:
    """Thin wrapper that keeps the CSRF token for a session."""
    def __init__(self):
        self.c = sf.app.test_client()

    def token(self):
        with self.c.session_transaction() as s:
            if "csrf" not in s:
                self.c.get("/login")
        with self.c.session_transaction() as s:
            return s["csrf"]

    def form(self, url, **data):
        return self.c.post(url, data={**data, "csrf": self.token()})

    def api(self, method, url, json=None, **kw):
        return self.c.open(url, method=method, json=json, headers={"X-CSRF-Token": self.token()}, **kw)

    def upload(self, url, data):
        return self.c.post(url, data=data, headers={"X-CSRF-Token": self.token()}, content_type="multipart/form-data")


def register(name, email, pw="Passw0rdX"):
    cl = Client()
    r = cl.form("/register", name=name, email=email, password=pw)
    assert r.status_code == 302, r.data
    return cl


class FlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sf.create_admin("admin@test.com", "AdminPass123")
        cls.a = register("Priya Sharma", "priya@test.com")
        cls.b = register("Ravi Kumar", "ravi@test.com")

    # ---- auth
    def test_01_auth_rules(self):
        c = Client()
        self.assertEqual(c.c.post("/login", data={"email": "x@y.com", "password": "z"}).status_code, 400)  # no CSRF
        self.assertEqual(c.form("/register", name="A", email="bad", password="Passw0rd1").status_code, 400)
        self.assertEqual(c.form("/register", name="A", email="a@b.com", password="short").status_code, 400)
        self.assertEqual(c.form("/register", name="A", email="priya@test.com", password="Passw0rd1").status_code, 400)  # duplicate
        self.assertEqual(c.form("/login", email="priya@test.com", password="wrong").status_code, 401)
        r = c.form("/login", email="priya@test.com", password="Passw0rdX")
        self.assertEqual((r.status_code, r.headers["Location"]), (302, "/dashboard"))

    def test_02_protected_routes(self):
        anon = Client()
        self.assertEqual(anon.c.get("/dashboard").headers["Location"], "/login")
        self.assertEqual(anon.c.get("/api/me").status_code, 401)
        self.assertEqual(self.a.c.get("/admin").status_code, 302)          # student cannot open admin
        self.assertEqual(self.a.api("GET", "/api/admin/overview").status_code, 403)
        self.assertEqual(self.a.c.get("/dashboard").status_code, 200)

    def test_03_brute_force_lockout(self):
        c = Client()
        for _ in range(6):
            c.form("/login", email="ravi@test.com", password="nope")
        self.assertEqual(c.form("/login", email="ravi@test.com", password="Passw0rdX").status_code, 429)
        sf._fail.clear()

    # ---- dashboard data
    def test_04_profile_and_sections(self):
        a = self.a
        prof = dict(full_name="Priya Sharma", headline="CSE student", phone="+91 99999 11111", location="Chennai",
                    summary="", linkedin="linkedin.com/in/priya", github="github.com/priya", website="",
                    slug="priya-sharma", theme="clean", resume_template="classic", is_public=True)
        self.assertEqual(a.api("PUT", "/api/profile", prof).status_code, 200)
        self.assertEqual(a.api("PUT", "/api/profile", {**prof, "github": "javascript:alert(1)"}).status_code, 400)
        self.assertEqual(a.api("PUT", "/api/profile", {**prof, "theme": "evil"}).status_code, 400)
        self.assertEqual(a.api("PUT", "/api/profile", {**prof, "slug": "A b"}).status_code, 400)
        self.assertEqual(a.api("POST", "/api/education", {"institution": "Anna University", "degree": "B.E.", "field": "CSE",
                                                           "start_year": "2023", "end_year": "2027", "grade": "8.9"}).status_code, 201)
        self.assertEqual(a.api("POST", "/api/education", {"degree": "no institution"}).status_code, 400)
        for n in ["Python", "SQL", "React", "Git", "Docker", "Java", "C++", "HTML"]:
            self.assertEqual(a.api("POST", "/api/skills", {"name": n, "level": 4, "category": "Technical"}).status_code, 201)
        self.assertEqual(a.api("POST", "/api/projects", {"title": "<script>alert(1)</script>",
                          "description": "Built a chat app for 200+ users\n- Automated deploys", "tech": "Flask, SQLite",
                          "link": "github.com/priya/chat"}).status_code, 201)
        self.assertEqual(a.api("POST", "/api/projects", {"title": "Second", "description": "Designed UI"}).status_code, 201)
        self.assertEqual(a.api("POST", "/api/nonsense", {"x": 1}).status_code, 404)

    def test_05_certificate_upload_rules(self):
        a = self.a
        ok = a.upload("/api/certificates", {"title": "AWS CP", "issuer": "AWS", "issue_date": "2026-03",
                                            "file": (io.BytesIO(PDF), "aws.pdf")})
        self.assertEqual(ok.status_code, 201, ok.data)
        bad = a.upload("/api/certificates", {"title": "Evil", "file": (io.BytesIO(b"MZ\x90\x00 exe"), "evil.pdf")})
        self.assertEqual(bad.status_code, 400)                                   # extension lies, magic bytes catch it
        self.assertEqual(a.upload("/api/certificates", {"title": "No file"}).status_code, 400)
        self.assertEqual(a.upload("/api/certificates", {"title": "Big", "file": (io.BytesIO(PDF + b"0" * 5_300_000), "b.pdf")}).status_code, 400)
        self.assertEqual(a.upload("/api/certificates", {"title": "D", "issue_date": "May 5", "file": (io.BytesIO(PDF), "d.pdf")}).status_code, 400)

    def test_06_completeness_and_ats(self):
        d = self.a.api("GET", "/api/me").get_json()
        self.assertGreaterEqual(d["completeness"]["percent"], 70)
        self.assertGreaterEqual(d["ats"]["score"], 60)
        self.assertEqual(len(d["sections"]["skills"]), 8)

    # ---- generated output
    def test_07_resume_all_templates(self):
        for t in sf.TEMPLATES:
            r = self.a.c.get(f"/resume/{t}")
            self.assertEqual(r.status_code, 200, t)
            html = r.get_data(as_text=True)
            self.assertIn("Priya Sharma", html)
            self.assertIn("Anna University", html)
            self.assertIn("AWS CP", html)
            self.assertNotIn("<script>alert(1)</script>", html)                   # XSS escaped
            self.assertIn("&lt;script&gt;", html)
        self.assertEqual(self.a.c.get("/resume/hacker").status_code, 404)

    def test_08_auto_summary(self):
        html = self.a.c.get("/resume/modern").get_data(as_text=True)
        self.assertIn("pursuing B.E. in CSE at Anna University", html)           # summary was empty -> auto-written
        self.assertIn("Hands-on skills include", html)

    def test_09_portfolio_public_private_and_views(self):
        anon = Client()
        r = anon.c.get("/u/priya-sharma?theme=sunset")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn('data-theme="sunset"', html)
        self.assertIn("Awaiting verification", html)
        self.assertEqual(anon.c.get("/u/priya-sharma/resume/minimal").status_code, 200)
        self.assertEqual(self.a.c.get("/u/priya-sharma").status_code, 200)               # owner views...
        self.assertEqual(self.a.api("GET", "/api/me").get_json()["profile"]["views"], 1)   # ...don't count; resume views don't either
        # go private
        prof = self.a.api("GET", "/api/me").get_json()["profile"]
        prof["is_public"] = False
        self.assertEqual(self.a.api("PUT", "/api/profile", prof).status_code, 200)
        self.assertEqual(anon.c.get("/u/priya-sharma").status_code, 404)
        self.assertEqual(anon.c.get("/u/priya-sharma/resume/modern").status_code, 404)
        self.assertEqual(self.a.c.get("/u/priya-sharma").status_code, 200)            # owner preview still works
        cid = self.a.api("GET", "/api/me").get_json()["certificates"][0]["id"]
        self.assertEqual(anon.c.get(f"/files/certificate/{cid}").status_code, 404)   # private file protected
        self.assertEqual(self.b.c.get(f"/files/certificate/{cid}").status_code, 404)
        self.assertEqual(self.a.c.get(f"/files/certificate/{cid}").status_code, 200)
        prof["is_public"] = True
        self.a.api("PUT", "/api/profile", prof)

    # ---- isolation
    def test_10_users_cannot_touch_each_others_data(self):
        item = self.a.api("GET", "/api/me").get_json()["sections"]["projects"][0]["id"]
        cid = self.a.api("GET", "/api/me").get_json()["certificates"][0]["id"]
        self.assertEqual(self.b.api("DELETE", f"/api/projects/{item}").status_code, 404)
        self.assertEqual(self.b.api("PUT", f"/api/projects/{item}", {"title": "hijack"}).status_code, 404)
        self.assertEqual(self.b.api("DELETE", f"/api/certificates/{cid}").status_code, 404)
        slug_taken = self.b.api("GET", "/api/me").get_json()["profile"]
        slug_taken["slug"] = "priya-sharma"
        self.assertEqual(self.b.api("PUT", "/api/profile", slug_taken).status_code, 400)

    # ---- admin verification
    def test_11_admin_review_flow(self):
        adm = Client()
        self.assertEqual(adm.form("/login", email="admin@test.com", password="AdminPass123").headers["Location"], "/admin")
        self.assertEqual(adm.c.get("/admin").status_code, 200)
        pending = adm.api("GET", "/api/admin/certificates?status=pending").get_json()["certificates"]
        self.assertEqual(len(pending), 1)
        self.assertEqual(adm.api("POST", f"/api/admin/certificates/{pending[0]['id']}/review",
                                 {"status": "verified"}).status_code, 200)
        ov = adm.api("GET", "/api/admin/overview").get_json()
        self.assertEqual(ov["counts"]["verified"], 1)
        self.assertEqual(len(ov["students"]), 2)
        self.assertEqual(adm.c.get(f"/files/certificate/{pending[0]['id']}").status_code, 200)
        self.assertEqual(adm.api("GET", "/api/me").get_json()["user"]["role"], "admin")
        self.assertEqual(adm.api("PUT", "/api/profile", {}).status_code, 403)           # admin is not a student
        page = Client().c.get("/u/priya-sharma").get_data(as_text=True)
        self.assertIn("✓ Verified", page)
        # editing the title sends it back to review
        cid = pending[0]["id"]
        self.assertEqual(self.a.api("PUT", f"/api/certificates/{cid}", {"title": "AWS Cloud Practitioner", "issuer": "AWS"}).status_code, 200)
        self.assertEqual(self.a.api("GET", "/api/me").get_json()["certificates"][0]["status"], "pending")

    def test_12_photo_upload_and_delete(self):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
        self.assertEqual(self.a.upload("/api/photo", {"file": (io.BytesIO(png), "me.png")}).status_code, 200)
        self.assertEqual(self.a.upload("/api/photo", {"file": (io.BytesIO(PDF), "me.png")}).status_code, 400)
        uid = self.a.api("GET", "/api/me").get_json()["user"]["id"]
        self.assertEqual(Client().c.get(f"/files/photo/{uid}").status_code, 200)
        self.assertEqual(self.a.api("DELETE", "/api/photo").status_code, 200)
        self.assertEqual(Client().c.get(f"/files/photo/{uid}").status_code, 404)

    def test_14_recommendations_follow_skill_updates(self):
        sam = register("Sam Lee", "sam@test.com")
        self.assertEqual(Client().api("GET", "/api/recommendations").status_code, 401)
        self.assertEqual(sam.api("GET", "/api/recommendations").get_json()["jobs"], [])      # no skills yet
        ids = []
        for n in ["Python", "SQL", "Excel", "Statistics", "Power BI"]:
            r = sam.api("POST", "/api/skills", {"name": n, "level": 3, "category": "Technical"})
            self.assertEqual(r.status_code, 201)
            ids.append(r.get_json()["id"])
        rec1 = sam.api("GET", "/api/recommendations").get_json()
        self.assertEqual((rec1["jobs"][0]["title"], rec1["jobs"][0]["percent"]), ("Data Analyst", 90))
        self.assertEqual(sam.api("GET", "/api/me").get_json()["recommendations"], rec1)      # dashboard gets the same data
        # learning a new skill is reflected immediately
        ds_before = next(j for j in rec1["jobs"] if j["title"] == "Data Scientist")["percent"]
        sam.api("POST", "/api/skills", {"name": "Machine Learning", "level": 2, "category": "Technical"})
        rec2 = sam.api("GET", "/api/recommendations").get_json()
        ds_after = next(j for j in rec2["jobs"] if j["title"] == "Data Scientist")
        self.assertGreater(ds_after["percent"], ds_before)
        self.assertNotIn("Machine Learning", [m["skill"] for m in ds_after["missing"]])
        # removing a skill is reflected too
        self.assertEqual(sam.api("DELETE", f"/api/skills/{ids[0]}").status_code, 200)       # Python
        rec3 = sam.api("GET", "/api/recommendations").get_json()
        da = next(j for j in rec3["jobs"] if j["title"] == "Data Analyst")
        self.assertLess(da["percent"], 90)
        self.assertIn("Python", [m["skill"] for m in da["missing"]])
        # admins have no student skills
        adm = Client()
        adm.form("/login", email="admin@test.com", password="AdminPass123")
        self.assertEqual(adm.api("GET", "/api/recommendations").status_code, 403)

    def test_13_logout_and_delete_section_item(self):
        pid = self.a.api("GET", "/api/me").get_json()["sections"]["projects"][-1]["id"]
        self.assertEqual(self.a.api("DELETE", f"/api/projects/{pid}").status_code, 200)
        self.assertEqual(self.b.form("/logout").status_code, 302)
        self.assertEqual(self.b.c.get("/api/me").status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
