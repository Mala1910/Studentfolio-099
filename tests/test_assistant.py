"""AI assistant + admin activity tests.   python -m unittest tests.test_assistant -v"""
import json
import os
import sqlite3
import tempfile
import time
import unittest

TMP = tempfile.mkdtemp()
os.environ["DATA_DIR"] = TMP
os.environ.pop("ANTHROPIC_API_KEY", None)

import app as sf            # noqa: E402
import skill_ai             # noqa: E402
import quiz_bank            # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

# pages we don't test may be missing in a bare checkout; stub the ones login failure renders


def names(items):
    return {i["name"]: i for i in items}


class SkillParsing(unittest.TestCase):
    def test_levels_and_defaults(self):
        r = names(skill_ai.extract_skills("I know Python well, a bit of Docker and basic SQL. I am learning React"))
        self.assertEqual(r["Python"]["level"], 4)
        self.assertEqual(r["Docker"]["level"], 2)
        self.assertEqual(r["SQL"]["level"], 2)
        self.assertEqual(r["React"]["level"], 2)
        self.assertIsNone(names(skill_ai.extract_skills("I know Flask"))["Flask"]["level"])

    def test_java_is_not_javascript(self):
        self.assertEqual(list(names(skill_ai.extract_skills("I code in JavaScript"))), ["JavaScript"])
        self.assertEqual(list(names(skill_ai.extract_skills("expert in MySQL"))), ["MySQL"])

    def test_longest_alias_wins(self):
        self.assertEqual(list(names(skill_ai.extract_skills("React Native and Node.js"))), ["React Native", "Node.js"])

    def test_negation_and_remove(self):
        r = names(skill_ai.extract_skills("I don't know Java but I know Python"))
        self.assertNotIn("Java", r)
        self.assertIn("Python", r)
        self.assertEqual(names(skill_ai.extract_skills("remove Photoshop"))["Photoshop"]["action"], "remove")

    def test_unknown_skill_is_flagged(self):
        it = names(skill_ai.extract_skills("I know Elixir"))["Elixir"]
        self.assertTrue(it["custom"])
        self.assertEqual(skill_ai.extract_skills("I know a lot about cooking"), [])

    def test_symbols(self):
        r = names(skill_ai.extract_skills("C++, C# and CI/CD"))
        self.assertEqual(set(r), {"C++", "C#", "CI/CD"})

    def test_voice_intents(self):
        d = skill_ai.detect_intent
        self.assertEqual(d("yes please")["intent"], "yes")
        self.assertEqual(d("No")["intent"], "no")
        self.assertEqual(d("stop")["intent"], "cancel")
        self.assertEqual(d("what can you do")["intent"], "help")
        self.assertEqual(d("what are my skills")["intent"], "list_skills")
        self.assertEqual((d("test me on Python")["intent"], d("test me on Python")["skill"]), ("quiz", "Python"))
        self.assertEqual(d("I know Python well and a bit of Docker")["intent"], "skills")
        both = d("I know Python, suggest jobs for me")
        self.assertEqual((both["intent"], both["also_jobs"]), ("skills", True))
        self.assertEqual(d("find me jobs")["intent"], "jobs")
        self.assertEqual(d("blah blah")["intent"], "unknown")

    def test_quiz_topics_are_known_skills(self):
        for t in quiz_bank.BANK:
            self.assertIn(t, skill_ai.CATALOG)

    def test_quiz_bank_is_well_formed(self):
        for t, qs in quiz_bank.BANK.items():
            for q, opts, ans, _ in qs:
                self.assertEqual(len(opts), 4, q)
                self.assertTrue(0 <= ans < 4, q)
                self.assertEqual(len(set(opts)), 4, q)

    def test_jobs(self):
        links = {l["site"]: l["url"] for l in skill_ai.job_links("Python Developer", "Coimbatore")}
        self.assertIn("keywords=Python+Developer", links["LinkedIn"])
        self.assertIn("python-developer-jobs-in-coimbatore", links["Naukri"])
        self.assertTrue(all(u.startswith("https://") for u in links.values()))


class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sf.init_db()
        con = sqlite3.connect(sf.DB_PATH)
        now = int(time.time())
        for email, role in [("a@t.com", "student"), ("b@t.com", "student"), ("admin@t.com", "admin")]:
            uid = con.execute("INSERT INTO users(email,password_hash,role,created_at) VALUES(?,?,?,?)",
                              (email, generate_password_hash("Passw0rdX"), role, now)).lastrowid
            if role == "student":
                con.execute("INSERT INTO profiles(user_id,full_name,slug,location) VALUES(?,?,?,?)",
                            (uid, email.split("@")[0].upper(), "slug-" + email[0], "Coimbatore"))
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        # leave the shared test database as we found it, so other test modules in the same run are unaffected
        con = sqlite3.connect(sf.DB_PATH)
        ids = [r[0] for r in con.execute("SELECT id FROM users WHERE email IN ('a@t.com','b@t.com','admin@t.com')")]
        for table in ("certificates", "skills", "skill_tests", "assistant_log", "profiles"):
            con.executemany(f"DELETE FROM {table} WHERE user_id=?", [(i,) for i in ids])
        con.executemany("DELETE FROM users WHERE id=?", [(i,) for i in ids])
        con.execute("DELETE FROM login_events")
        con.commit()
        con.close()

    def client(self, email=None):
        c = sf.app.test_client()
        c.get("/api/me")  # starts a session with a CSRF token
        with c.session_transaction() as s:
            self.token = s["csrf"]
        if email:
            r = c.post("/login", data={"email": email, "password": "Passw0rdX", "csrf": self.token})
            self.assertEqual(r.status_code, 302)
            with c.session_transaction() as s:
                self.token = s["csrf"]
        c.tok = self.token
        return c

    def post(self, c, url, body):
        return c.post(url, json=body, headers={"X-CSRF-Token": c.tok})

    def test_01_skills_by_text_update_resume_data(self):
        c = self.client("a@t.com")
        r = self.post(c, "/api/assistant/parse", {"text": "I know Python well and a bit of Docker"}).get_json()
        self.assertEqual({i["name"]: i["level"] for i in r["items"]}, {"Python": 4, "Docker": 2})
        self.assertEqual(r["items"][0]["action"], "add")
        self.assertEqual(self.post(c, "/api/assistant/apply", {"items": r["items"], "channel": "voice", "heard": "x"}).status_code, 200)
        me = c.get("/api/me").get_json()
        self.assertEqual({s["name"]: s["level"] for s in me["sections"]["skills"]}, {"Python": 4, "Docker": 2})
        # the generated resume/portfolio summary is built from the same table
        with sf.app.app_context():
            self.assertIn("Python", sf.build_view(me["user"]["id"])["summary"])
        # saying it again, with a different level, becomes an update; same level is "exists"
        r2 = self.post(c, "/api/assistant/parse", {"text": "I'm an expert in python and I know Docker"}).get_json()
        self.assertEqual({i["name"]: i["action"] for i in r2["items"]}, {"Python": "update", "Docker": "exists"})
        # no duplicates after applying twice
        self.post(c, "/api/assistant/apply", {"items": [{"name": "python", "level": 5, "action": "add"}]})
        skills = c.get("/api/me").get_json()["sections"]["skills"]
        self.assertEqual(sorted(s["name"] for s in skills), ["Docker", "Python"])
        self.assertEqual([s["level"] for s in skills if s["name"] == "Python"], [5])

    def test_02_apply_validates(self):
        c = self.client("a@t.com")
        self.assertEqual(self.post(c, "/api/assistant/apply", {"items": []}).status_code, 400)
        self.assertEqual(self.post(c, "/api/assistant/parse", {"text": ""}).status_code, 400)
        r = self.post(c, "/api/assistant/apply", {"items": [{"name": "<script>x</script>", "level": 99, "action": "add"}]})
        self.assertEqual(r.status_code, 200)  # stored as plain text, level clamped; templates escape it
        sk = [s for s in c.get("/api/me").get_json()["sections"]["skills"] if "script" in s["name"]]
        self.assertEqual(sk[0]["level"], 5)

    def test_03_csrf_and_roles(self):
        c = self.client("a@t.com")
        self.assertEqual(c.post("/api/assistant/parse", json={"text": "python"}).status_code, 400)
        anon = self.client()
        self.assertEqual(self.post(anon, "/api/assistant/parse", {"text": "python"}).status_code, 401)
        self.assertEqual(c.get("/api/admin/logins").status_code, 403)
        self.assertEqual(c.get("/admin/activity").status_code, 302)

    def test_04_quiz_pass_fail_and_isolation(self):
        c = self.client("a@t.com")
        q = self.post(c, "/api/assistant/quiz/start", {"skill": "python"}).get_json()
        self.assertEqual(len(q["questions"]), 5)
        self.assertNotIn("answer", json.dumps(q))
        db = sqlite3.connect(sf.DB_PATH)
        stored = json.loads(db.execute("SELECT questions FROM skill_tests WHERE id=?", (q["id"],)).fetchone()[0])
        # another student cannot submit it
        other = self.client("b@t.com")
        self.assertEqual(self.post(other, f"/api/assistant/quiz/{q['id']}/submit", {"answers": [0] * 5}).status_code, 404)
        # incomplete answers rejected
        self.assertEqual(self.post(c, f"/api/assistant/quiz/{q['id']}/submit", {"answers": [0]}).status_code, 400)
        res = self.post(c, f"/api/assistant/quiz/{q['id']}/submit", {"answers": [x["answer"] for x in stored]}).get_json()
        self.assertEqual((res["score"], res["pct"], res["passed"], res["suggested_level"]), (5, 100, True, 5))
        self.assertTrue(res["in_profile"])
        # cannot be resubmitted for a better score
        self.assertEqual(self.post(c, f"/api/assistant/quiz/{q['id']}/submit", {"answers": [x["answer"] for x in stored]}).status_code, 400)
        # failing
        q2 = self.post(c, "/api/assistant/quiz/start", {"skill": "SQL"}).get_json()
        stored2 = json.loads(db.execute("SELECT questions FROM skill_tests WHERE id=?", (q2["id"],)).fetchone()[0])
        wrong = [(x["answer"] + 1) % 4 for x in stored2]
        res2 = self.post(c, f"/api/assistant/quiz/{q2['id']}/submit", {"answers": wrong}).get_json()
        self.assertFalse(res2["passed"])
        self.assertEqual(res2["score"], 0)
        db.close()

    def test_05_quiz_from_certificate_and_unknown_topic(self):
        c = self.client("a@t.com")
        db = sqlite3.connect(sf.DB_PATH)
        uid = db.execute("SELECT id FROM users WHERE email='a@t.com'").fetchone()[0]
        cid = db.execute("INSERT INTO certificates(user_id,title,issuer,filename,created_at) VALUES(?,?,?,?,?)",
                         (uid, "Python for Everybody", "Coursera", "x.pdf", 1)).lastrowid
        cid2 = db.execute("INSERT INTO certificates(user_id,title,issuer,filename,created_at) VALUES(?,?,?,?,?)",
                          (uid, "Pottery Masterclass", "Nowhere", "y.pdf", 1)).lastrowid
        db.commit(); db.close()
        q = self.post(c, "/api/assistant/quiz/start", {"certificate_id": cid}).get_json()
        self.assertEqual(q["topic"], "Python")
        r = self.post(c, "/api/assistant/quiz/start", {"certificate_id": cid2})
        self.assertEqual(r.status_code, 422)  # no key configured, no bank questions
        # someone else's certificate is not found
        self.assertEqual(self.post(self.client("b@t.com"), "/api/assistant/quiz/start", {"certificate_id": cid}).status_code, 404)

    def test_06_jobs(self):
        c = self.client("a@t.com")
        r = c.get("/api/assistant/jobs").get_json()
        self.assertTrue(r["roles"])
        self.assertEqual(r["location"], "Coimbatore")
        self.assertIn("linkedin.com", r["roles"][0]["links"][0]["url"])
        self.assertTrue(r["roles"][0]["fit"] > 0)
        # same links ride along with the dashboard's own recommendations
        rec = c.get("/api/recommendations").get_json()
        self.assertIn("naukri.com", [l for l in rec["jobs"][0]["links"] if l["site"] == "Naukri"][0]["url"])
        empty = self.client("b@t.com").get("/api/assistant/jobs").get_json()
        self.assertEqual(empty["roles"], [])

    def test_07_admin_sees_logins_and_records(self):
        self.client("a@t.com")
        bad = sf.app.test_client()
        bad.get("/api/me")
        with bad.session_transaction() as s:
            tok = s["csrf"]
        bad.post("/login", data={"email": "a@t.com", "password": "wrong", "csrf": tok})
        adm = self.client("admin@t.com")
        r = adm.get("/api/admin/logins").get_json()
        kinds = [(e["kind"], e["email"]) for e in r["events"]]
        self.assertIn(("login", "a@t.com"), kinds)
        self.assertIn(("failed", "a@t.com"), kinds)
        self.assertTrue(all("password" not in e for e in r["events"]))
        self.assertGreaterEqual(r["stats"]["logins_24h"], 1)
        # incremental polling returns only newer events
        self.assertEqual(adm.get(f"/api/admin/logins?after={r['stats']['latest_id']}").get_json()["events"], [])
        uid = [e for e in r["events"] if e["email"] == "a@t.com"][0]["user_id"]
        d = adm.get(f"/api/admin/students/{uid}").get_json()
        self.assertTrue(d["sections"]["skills"])
        self.assertTrue(d["tests"])
        self.assertTrue(d["assistant"])
        self.assertTrue(d["logins"])
        self.assertEqual(adm.get("/api/admin/students/999999").status_code, 404)
        self.assertEqual(self.post(adm, "/api/admin/logins/seen", {}).status_code, 200)
        self.assertEqual(adm.get("/api/admin/logins").get_json()["stats"]["unseen"], 0)
        ov = adm.get("/api/admin/overview").get_json()["students"]
        self.assertTrue(any(s["logins"] >= 1 and s["quizzes"] >= 1 for s in ov))
        self.assertEqual(adm.get("/admin/activity").status_code, 200)

    def test_09_portfolio_shows_tested_badge(self):
        c = self.client("a@t.com")
        html = c.get("/u/slug-a").get_data(as_text=True)
        self.assertIn("Tested 100%", html)       # Python quiz passed in test_04
        self.assertNotIn("Tested", self.client("b@t.com").get("/u/slug-b").get_data(as_text=True))
        self.assertIn("&lt;script&gt;x", html)   # skill names stay escaped

    def test_10_voice_intent_route(self):
        c = self.client("a@t.com")
        self.assertEqual(self.post(c, "/api/assistant/intent", {"text": "test me on SQL"}).get_json()["skill"], "SQL")
        r = self.post(c, "/api/assistant/intent", {"text": "quiz me"}).get_json()
        self.assertEqual(r["intent"], "quiz")
        self.assertTrue(r["options"])
        self.assertEqual(self.post(c, "/api/assistant/intent", {"text": ""}).status_code, 400)
        self.assertEqual(self.post(self.client(), "/api/assistant/intent", {"text": "jobs"}).status_code, 401)

    def test_08_pages_render(self):
        c = self.client("a@t.com")
        html = c.get("/assistant").get_data(as_text=True)
        self.assertIn("AI Assistant", html)
        self.assertIn("v-mic", html)
        self.assertIn(self.token, html)


if __name__ == "__main__":
    unittest.main()
