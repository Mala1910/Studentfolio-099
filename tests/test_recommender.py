"""Unit tests for the job recommender.  Run:  python -m unittest tests.test_recommender -v"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import recommender as rec  # noqa: E402


def rows(*names, level=3):
    return [{"name": n, "level": level} for n in names]


EXAMPLE = rows("Python", "SQL", "Excel", "Statistics", "Power BI")


def by_title(result):
    return {j["title"]: j for j in result["jobs"]}


class RecommenderTests(unittest.TestCase):
    def test_example_from_the_brief(self):
        res = rec.recommend(EXAMPLE)
        jobs = res["jobs"]
        self.assertEqual(jobs[0]["title"], "Data Analyst")
        self.assertEqual(jobs[0]["percent"], 90)                     # 19 of 21 weight points
        self.assertEqual((jobs[0]["matched_weight"], jobs[0]["total_weight"]), (19, 21))
        percents = [j["percent"] for j in jobs]
        self.assertEqual(percents, sorted(percents, reverse=True))   # best match first
        self.assertEqual([j["rank"] for j in jobs], list(range(1, len(jobs) + 1)))
        titles = [j["title"] for j in jobs[:6]]
        self.assertIn("Python Developer", titles)
        self.assertIn("Data Scientist", titles)

    def test_percentages_match_an_independent_calculation(self):
        """Recompute every job's % straight from the catalog, without using the engine's scoring code."""
        skill_sets = [
            ["Python", "SQL", "Excel", "Statistics", "Git"],
            ["HTML", "CSS", "Git", "Communication"],
            ["Linux", "Docker", "Git", "SQL"],
            ["Python", "Statistics"],
        ]
        for names in skill_sets:        # none of these skills implies another, so the set is exactly what is owned
            owned = set(names)
            res = by_title(rec.recommend(rows(*names)))
            for job in rec.JOBS:
                total = sum(r["weight"] for r in job["requirements"])
                got = sum(r["weight"] for r in job["requirements"] if owned & set(r["alts"]))
                if got == 0:
                    self.assertNotIn(job["title"], res)
                else:
                    self.assertEqual(res[job["title"]]["percent"], int(100 * got / total + 0.5), (names, job["title"]))

    def test_aliases_are_normalised(self):
        for typed, expected in [("MS Excel", "Excel"), ("powerbi", "Power BI"), ("Power-BI", "Power BI"),
                                ("MySQL", "SQL"), ("reactjs", "React"), ("NodeJS", "Node.js"),
                                ("sklearn", "scikit-learn"), ("ML", "Machine Learning"), ("c++", "C++"),
                                ("  python  ", "Python"), ("GitHub", "Git")]:
            self.assertEqual(rec.canonical(typed), expected, typed)
        self.assertIsNone(rec.canonical("Underwater basket weaving"))

    def test_typing_style_does_not_change_the_result(self):
        a = rec.recommend(rows("python", "sql", "ms excel", "statistics", "powerbi"))
        b = rec.recommend(EXAMPLE)
        self.assertEqual([(j["title"], j["percent"]) for j in a["jobs"]], [(j["title"], j["percent"]) for j in b["jobs"]])

    def test_alternatives_either_one_counts(self):
        for tool in ("Power BI", "Tableau"):
            da = by_title(rec.recommend(rows("SQL", "Excel", "Statistics", "Python", tool)))["Data Analyst"]
            self.assertEqual(da["percent"], 90, tool)
            self.assertFalse(any("Power BI" in m["requirement"] for m in da["missing"]), tool)

    def test_implied_skills_are_counted_and_flagged(self):
        fe = by_title(rec.recommend(rows("React", "HTML", "CSS")))["Frontend Developer"]
        js = next(m for m in fe["matched"] if m["skill"] == "JavaScript")
        self.assertEqual(js["implied_by"], "React")
        self.assertFalse(js["weak"])
        # a skill the student typed themselves is never overwritten by an implication
        have, _ = rec.student_skills(rows("JavaScript", "React"))
        self.assertIsNone(have["JavaScript"]["implied_by"])

    def test_missing_skills_are_exact(self):
        da = by_title(rec.recommend(EXAMPLE))["Data Analyst"]
        self.assertEqual({m["skill"] for m in da["missing"]}, {"Communication", "Data Cleaning"})
        self.assertTrue(all(m["gain"] == 5 for m in da["missing"]))          # 1/21 of the role
        res = by_title(rec.recommend(EXAMPLE))
        py = res["Python Developer"]                  # needs Git:2, OOP:2, Flask|Django|FastAPI:2, REST API:1
        self.assertEqual([m["skill"] for m in py["missing"]], ["Flask", "Git", "OOP", "REST API"])
        self.assertEqual([m["gain"] for m in py["missing"]], [13, 13, 13, 7])
        ds = res["Data Scientist"]                    # most important gap first, with priority labels
        self.assertEqual([(m["skill"], m["priority"]) for m in ds["missing"]],
                         [("Machine Learning", "must-have"), ("Pandas", "important"),
                          ("scikit-learn", "important"), ("NumPy", "nice-to-have")])

    def test_learning_a_missing_skill_adds_exactly_its_gain(self):
        before = by_title(rec.recommend(EXAMPLE))
        after = by_title(rec.recommend(EXAMPLE + rows("Git")))
        gain = next(m["gain"] for m in before["Python Developer"]["missing"] if m["skill"] == "Git")
        self.assertAlmostEqual(after["Python Developer"]["percent"] - before["Python Developer"]["percent"], gain, delta=1)
        for title, job in before.items():                     # adding a skill can never lower any match
            self.assertGreaterEqual(after[title]["percent"], job["percent"], title)

    def test_full_skill_set_gives_100_percent(self):
        for job in rec.JOBS:
            names = [r["alts"][0] for r in job["requirements"]]
            top = by_title(rec.recommend(rows(*names)))[job["title"]]
            self.assertEqual(top["percent"], 100, job["title"])
            self.assertEqual(top["missing"], [], job["title"])

    def test_empty_and_unknown_skills(self):
        self.assertEqual(rec.recommend([])["jobs"], [])
        self.assertEqual(rec.recommend(rows("", "   "))["jobs"], [])
        res = rec.recommend(rows("Python", "Quantum Knitting"))
        self.assertEqual(res["unrecognized"], ["Quantum Knitting"])
        self.assertGreater(len(res["jobs"]), 0)

    def test_weak_skills_are_flagged_but_do_not_change_the_percent(self):
        strong = by_title(rec.recommend(rows("SQL", "Excel", level=5)))["Data Analyst"]
        weak = by_title(rec.recommend(rows("SQL", "Excel", level=1)))["Data Analyst"]
        self.assertEqual(strong["percent"], weak["percent"])
        self.assertTrue(all(m["weak"] for m in weak["matched"]))
        self.assertFalse(any(m["weak"] for m in strong["matched"]))

    def test_learn_next(self):
        res = rec.recommend(EXAMPLE)
        owned = set(res["recognized"])
        scores = [l["score"] for l in res["learn_next"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(res["learn_next"])
        for l in res["learn_next"]:
            self.assertNotIn(l["skill"], owned)               # never suggests what the student already has
            self.assertTrue(l["hint"])
            self.assertTrue(l["roles"])

    def test_deterministic(self):
        self.assertEqual(rec.recommend(EXAMPLE), rec.recommend(list(reversed(EXAMPLE))))

    def test_catalog_is_sane(self):
        titles = [j["title"] for j in rec.JOBS]
        self.assertEqual(len(titles), len(set(titles)))
        for job in rec.JOBS:
            seen = set()
            for req in job["requirements"]:
                self.assertIn(req["weight"], range(1, 6), job["title"])
                for alt in req["alts"]:
                    self.assertEqual(rec.canonical(alt), alt, f"{job['title']}: {alt}")
                    self.assertNotIn(alt, seen, f"{job['title']} repeats {alt}")
                    seen.add(alt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
