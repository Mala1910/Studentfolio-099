"""
Skill understanding and job-link helpers for the StudentFolio AI assistant.

Pure Python: no Flask, no network. Everything here is deterministic and unit-testable.
  extract_skills(text)  -> skills found in typed / spoken text, with level guesses
  job_links(role, loc)  -> search links for LinkedIn, Indeed, Naukri, ...
"""
import os
import re
from urllib.parse import quote, quote_plus

# canonical name -> (category, [aliases]); categories match the dashboard's skill categories
CATALOG = {
    # ---- Technical
    "Python": ("Technical", ["python3"]),
    "Java": ("Technical", []),
    "JavaScript": ("Technical", ["js", "ecmascript"]),
    "TypeScript": ("Technical", []),
    "C++": ("Technical", ["cpp"]),
    "C#": ("Technical", ["csharp"]),
    "C": ("Technical", ["c programming", "c language"]),
    "Go": ("Technical", ["golang"]),
    "Rust": ("Technical", []),
    "PHP": ("Technical", []),
    "Kotlin": ("Technical", []),
    "Swift": ("Technical", []),
    "Dart": ("Technical", []),
    "SQL": ("Technical", []),
    "MySQL": ("Technical", []),
    "PostgreSQL": ("Technical", ["postgres"]),
    "MongoDB": ("Technical", ["mongo"]),
    "SQLite": ("Technical", []),
    "HTML": ("Technical", ["html5"]),
    "CSS": ("Technical", ["css3"]),
    "React": ("Technical", ["reactjs", "react.js"]),
    "Angular": ("Technical", ["angularjs"]),
    "Vue.js": ("Technical", ["vue", "vuejs"]),
    "Node.js": ("Technical", ["node", "nodejs", "node js"]),
    "Express": ("Technical", ["expressjs", "express.js"]),
    "Flask": ("Technical", []),
    "Django": ("Technical", []),
    "FastAPI": ("Technical", []),
    "Spring Boot": ("Technical", ["springboot", "spring"]),
    "Flutter": ("Technical", []),
    "React Native": ("Technical", ["react-native"]),
    "Android": ("Technical", ["android development"]),
    "Bootstrap": ("Technical", []),
    "Tailwind CSS": ("Technical", ["tailwind"]),
    "jQuery": ("Technical", []),
    "GraphQL": ("Technical", []),
    "Firebase": ("Technical", []),
    "REST APIs": ("Technical", ["rest", "rest api", "restful", "restful apis", "rest apis"]),
    "Machine Learning": ("Technical", ["ml"]),
    "Deep Learning": ("Technical", []),
    "NLP": ("Technical", ["natural language processing"]),
    "Data Analysis": ("Technical", ["data analytics", "data analyst"]),
    "Pandas": ("Technical", []),
    "NumPy": ("Technical", []),
    "TensorFlow": ("Technical", []),
    "PyTorch": ("Technical", []),
    "Scikit-learn": ("Technical", ["sklearn", "scikit learn"]),
    "Power BI": ("Technical", ["powerbi"]),
    "Tableau": ("Technical", []),
    "Excel": ("Technical", ["ms excel", "microsoft excel"]),
    "Data Structures": ("Technical", ["dsa", "data structures and algorithms"]),
    "Algorithms": ("Technical", []),
    "Cybersecurity": ("Technical", ["cyber security", "ethical hacking"]),
    "Networking": ("Technical", ["computer networks"]),
    "Embedded Systems": ("Technical", ["embedded"]),
    "IoT": ("Technical", ["internet of things"]),
    "Arduino": ("Technical", []),
    "Testing": ("Technical", ["unit testing", "software testing", "manual testing"]),
    "Selenium": ("Technical", []),
    # ---- Tools
    "Git": ("Tools", []),
    "GitHub": ("Tools", []),
    "Docker": ("Tools", []),
    "Kubernetes": ("Tools", ["k8s"]),
    "AWS": ("Tools", ["amazon web services"]),
    "Azure": ("Tools", ["microsoft azure"]),
    "GCP": ("Tools", ["google cloud"]),
    "Jenkins": ("Tools", []),
    "CI/CD": ("Tools", ["cicd"]),
    "Linux": ("Tools", ["ubuntu"]),
    "Figma": ("Tools", []),
    "Postman": ("Tools", []),
    "Jira": ("Tools", []),
    "Canva": ("Tools", []),
    "Photoshop": ("Tools", []),
    # ---- Languages (spoken)
    "English": ("Languages", []),
    "Tamil": ("Languages", []),
    "Hindi": ("Languages", []),
    "Telugu": ("Languages", []),
    "Malayalam": ("Languages", []),
    "Kannada": ("Languages", []),
    "French": ("Languages", []),
    "German": ("Languages", []),
    # ---- Soft skills
    "Communication": ("Soft skills", ["communication skills"]),
    "Leadership": ("Soft skills", ["team leadership", "team lead"]),
    "Teamwork": ("Soft skills", ["team work", "collaboration"]),
    "Problem Solving": ("Soft skills", ["problem-solving"]),
    "Time Management": ("Soft skills", []),
    "Public Speaking": ("Soft skills", []),
    "Critical Thinking": ("Soft skills", []),
    "Creativity": ("Soft skills", []),
    "Adaptability": ("Soft skills", []),
    "Project Management": ("Soft skills", []),
}
CATEGORIES = ["Technical", "Tools", "Languages", "Soft skills"]


def _build_patterns():
    rows = []
    for canon, (cat, aliases) in CATALOG.items():
        for a in {canon.lower(), *aliases}:
            rows.append((a, canon, cat))
    rows.sort(key=lambda r: -len(r[0]))  # longest alias first ("react native" before "react")
    # the lookarounds stop "java" matching inside "javascript" and "sql" inside "mysql"
    return [(re.compile(r"(?<![a-z0-9+#.])" + re.escape(a) + r"(?![a-z0-9+#])"), canon, cat)
            for a, canon, cat in rows]


_PATTERNS = _build_patterns()
_CAT_OF = {c.lower(): cat for c, (cat, _) in CATALOG.items()}

LEVEL_CUES = [  # checked top to bottom, first hit wins
    (5, r"expert|master(?:ed|y)?|fluent|very (?:good|strong|well)|excellent|\d+\+? years?"),
    (4, r"advanced|proficient|strong|comfortable|confident|experienced|good|well"),
    (3, r"intermediate|working knowledge|decent|average|okay|ok|moderate"),
    (2, r"basic|beginner|a bit|a little|little|learning|just started|started|novice|familiar|fresher"),
]
_LEVEL_RES = [(lv, re.compile(r"\b(?:" + p + r")\b", re.I)) for lv, p in LEVEL_CUES]
_NEG = re.compile(r"\b(?:not|no|never|don'?t|do not|didn'?t|dont|without|zero)\b", re.I)
_REMOVE = re.compile(r"\b(?:remove|delete|drop|erase|forget)\b", re.I)
_SPLIT = re.compile(r"[.;!?\n,]+|\s(?:and|but|plus|also|then)\s|\s&\s", re.I)
_CUSTOM = re.compile(
    r"\b(?:know|knows|learned|learnt|learning|skilled (?:in|at)|experience (?:in|with)|worked (?:on|with)|"
    r"good at|expert in|proficient in|familiar with|using)\s+(?:about\s+|in\s+|with\s+)?"
    r"([A-Za-z][A-Za-z0-9+#.\- ]{1,28})$", re.I)
_STOP_FIRST = {"a", "an", "the", "some", "lot", "many", "more", "how", "to", "it", "this", "that",
               "my", "about", "what", "much", "everything", "nothing", "something", "so", "very"}


def category_of(name):
    return _CAT_OF.get((name or "").strip().lower(), "Technical")


def canonical_name(name):
    """'reactjs' -> 'React'. Unknown names are returned stripped, so they still compare sensibly."""
    found = _find_matches((name or "").lower())
    if found and found[0][0] == 0 and found[0][1] >= len((name or "").strip().lower()):
        return found[0][2]
    return (name or "").strip()


def _find_matches(low):
    hits = []
    for pat, canon, cat in _PATTERNS:
        for m in pat.finditer(low):
            hits.append((m.start(), m.end(), canon, cat))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    out, last = [], 0
    for h in hits:  # drop overlaps, keeping the longest match at each position
        if h[0] >= last:
            out.append(h)
            last = h[1]
    return out


def _segments(text):
    segs, pos = [], 0
    for m in _SPLIT.finditer(text):
        segs.append((pos, m.start()))
        pos = m.end()
    segs.append((pos, len(text)))
    return segs


def _level_in(seg_text):
    for lv, rx in _LEVEL_RES:
        if rx.search(seg_text):
            return lv
    return None


def extract_skills(text, limit=15):
    """Return [{name, category, level|None, action: add|remove, custom: bool}] in spoken order.

    level is None when the person gave no cue ("I know Python"); the caller picks a default.
    """
    text = (text or "")[:1000]
    low = text.lower()
    segs = _segments(low)
    items, seen = [], set()
    for s, e, canon, cat in _find_matches(low):
        if canon in seen:
            continue
        seg_s, seg_e = next(((a, b) for a, b in segs if a <= s <= b), (0, len(low)))
        before = low[seg_s:s]
        if _NEG.search(before):
            continue  # "I don't know Java"
        seen.add(canon)
        action = "remove" if _REMOVE.search(before) else "add"
        items.append({"name": canon, "category": cat, "action": action, "custom": False,
                      "level": None if action == "remove" else _level_in(before + " " + low[e:seg_e])})
    # unknown skills ("I know Elixir"): offered but flagged so the person can confirm them
    recognised = [(s, e) for s, e, _, _ in _find_matches(low)]
    customs = 0
    for a, b in segs:
        seg = low[a:b].strip()
        if not seg or any(a <= s < b for s, _ in recognised) or _NEG.search(seg):
            continue
        m = _CUSTOM.search(text[a:b].strip())
        if not m or customs >= 5:
            continue
        cand = m.group(1).strip(" .-")
        words = cand.split()
        if not (1 <= len(words) <= 3) or words[0].lower() in _STOP_FIRST or len(cand) < 2:
            continue
        name = cand if any(c.isupper() for c in cand) else cand.title()
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        customs += 1
        items.append({"name": name, "category": "Technical", "action": "add", "custom": True,
                      "level": _level_in(seg)})
    return items[:limit]


# ------------------------------------------------------------------ job links
def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def job_links(keyword, location="", entry=True):
    """Search links on several job sites. These open each site's own search page; nothing is scraped.

    Site URL formats can change, so each link is a plain search the site itself will resolve.
    """
    kw, loc = keyword.strip(), (location or "").strip()
    q = quote_plus(kw)
    l = quote_plus(loc)
    indeed = os.environ.get("INDEED_DOMAIN", "in.indeed.com")
    naukri = f"https://www.naukri.com/{_slug(kw)}-jobs" + (f"-in-{_slug(loc)}" if loc else "")
    if entry:
        naukri += "?experience=0"
    links = [
        ("LinkedIn", f"https://www.linkedin.com/jobs/search/?keywords={q}" + (f"&location={l}" if loc else "")
         + ("&f_E=1%2C2" if entry else "")),
        ("Indeed", f"https://{indeed}/jobs?q={quote_plus(kw + (' fresher' if entry else ''))}"
         + (f"&l={l}" if loc else "")),
        ("Naukri", naukri),
        ("Glassdoor", f"https://www.glassdoor.co.in/Job/jobs.htm?sc.keyword={q}"),
        ("Google Jobs", "https://www.google.com/search?q=" + quote_plus(f"{kw} jobs" + (f" in {loc}" if loc else ""))
         + "&ibp=htl;jobs"),
        ("Foundit", f"https://www.foundit.in/srp/results?query={quote(kw)}" + (f"&locations={quote(loc)}" if loc else "")),
    ]
    if entry:
        links.append(("Internshala", f"https://internshala.com/internships/keywords-{_slug(kw)}"))
    return [{"site": s, "url": u} for s, u in links]


# ------------------------------------------------------------------ voice: what did the person ask for?
_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "correct", "save", "save it", "confirm", "do it",
        "go ahead", "please do", "yes please", "right", "that's right", "sounds good"}
_NO = {"no", "nope", "nah", "not now", "don't", "do not", "wrong", "no thanks", "no thank you"}
_CANCEL = re.compile(r"\b(stop|cancel|quit|exit|never ?mind|forget it|goodbye|bye)\b", re.I)
_HELP = re.compile(r"\b(help|what can you do|how (?:does|do) (?:this|you)|commands)\b", re.I)
_LIST = re.compile(r"\b(?:what|which|list|read|tell|show|say)\b.*\bmy skills?\b|\bmy skills\b.*\b(?:list|are)\b", re.I)
_QUIZ = re.compile(r"\b(test|quiz|exam|assess|examine|evaluate|verify)\b", re.I)
_JOBS = re.compile(r"\b(jobs?|careers?|roles?|openings?|vacanc\w+|hiring|internships?|placements?)\b", re.I)
_CERT_STOP = {"for", "the", "of", "and", "course", "certification", "certificate", "professional", "with", "from", "to"}


def detect_intent(text):
    """Classify a spoken sentence. Returns {"intent": ..., "skill": str|None, "also_jobs": bool}.

    intents: yes, no, cancel, help, list_skills, quiz, skills, jobs, unknown.
    "I know Python, suggest jobs" is intent=skills with also_jobs=True, so both things happen.
    """
    t = (text or "").strip()
    norm = re.sub(r"[^a-z' ]", "", t.lower()).strip()
    out = {"intent": "unknown", "skill": None, "also_jobs": False}
    if norm in _YES:
        return {**out, "intent": "yes"}
    if norm in _NO:
        return {**out, "intent": "no"}
    if _CANCEL.search(t):
        return {**out, "intent": "cancel"}
    if _HELP.search(t):
        return {**out, "intent": "help"}
    if _LIST.search(t):
        return {**out, "intent": "list_skills"}
    found = [i for i in extract_skills(t) if not i["custom"]]
    jobs = bool(_JOBS.search(t))
    if _QUIZ.search(t):
        return {**out, "intent": "quiz", "skill": found[0]["name"] if found else None}
    if found:
        return {**out, "intent": "skills", "also_jobs": jobs}
    if jobs:
        return {**out, "intent": "jobs"}
    return out


def cert_words(title):
    return {w for w in re.findall(r"[a-z0-9+#]+", (title or "").lower()) if len(w) >= 3 and w not in _CERT_STOP}
