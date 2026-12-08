"""
Skill-based job recommendation engine (no randomness, no external services).

How a match percentage is calculated
------------------------------------
Every job lists the skills it needs, each with a weight from 1 to 5
(5 = the skill that defines the role, 1 = nice to have). A requirement can list
alternatives ("Power BI|Tableau": either one satisfies it).

    match % = (sum of weights of requirements the student satisfies)
              ----------------------------------------------------  x 100
              (sum of weights of ALL requirements of the job)

Student skills are normalised first ("MS Excel", "excel", "Advanced Excel" -> Excel;
"PowerBI" -> Power BI; "MySQL" -> SQL), and a few obvious implications are applied
("React" implies JavaScript, "Flask" implies Python). Implied skills are flagged so
the student can see why they were counted.

Jobs are sorted by match % (ties: more must-have weight first, then title).
For every job the engine also returns the missing skills (with the % each would add),
and across the best-fit jobs it ranks which skill to learn next.
"""
import re

# --------------------------------------------------------------------------- vocabulary
# canonical skill -> accepted spellings / sub-skills that count as that skill
ALIASES = {
    "Python": ["py", "python3", "python programming"],
    "JavaScript": ["js", "java script", "ecmascript", "es6", "vanilla js"],
    "TypeScript": ["ts"],
    "Java": ["core java", "java se", "advanced java", "java programming"],
    "C++": ["cpp", "c plus plus"],
    "C": ["c programming"],
    "C#": ["c sharp", "csharp"],
    "Go": ["golang"],
    "SQL": ["mysql", "postgresql", "postgres", "sqlite", "sql server", "mssql", "oracle sql",
            "pl/sql", "plsql", "t-sql", "tsql", "structured query language", "dbms", "rdbms", "oracle"],
    "MongoDB": ["mongo", "nosql"],
    "Firebase": ["firestore"],
    "Excel": ["ms excel", "microsoft excel", "advanced excel", "excel vba", "vba", "spreadsheets",
              "google sheets", "pivot tables"],
    "Power BI": ["powerbi", "microsoft power bi", "power-bi", "dax"],
    "Tableau": ["tableau desktop"],
    "Statistics": ["statistical analysis", "stats", "probability", "probability and statistics",
                   "hypothesis testing", "descriptive statistics", "statistical modeling"],
    "Machine Learning": ["ml", "machine-learning", "supervised learning", "predictive modeling"],
    "Deep Learning": ["dl", "neural networks", "cnn", "rnn", "nlp", "computer vision"],
    "Pandas": [],
    "NumPy": [],
    "scikit-learn": ["sklearn", "scikit learn"],
    "TensorFlow": ["tf"],
    "PyTorch": ["torch"],
    "Keras": [],
    "Data Visualization": ["data viz", "data visualisation", "visualization", "matplotlib", "seaborn",
                           "plotly", "dashboards", "dashboarding"],
    "Data Cleaning": ["data wrangling", "data preprocessing", "data preparation", "data munging"],
    "ETL": ["data pipelines", "data pipeline", "etl pipelines"],
    "Data Warehousing": ["data warehouse", "snowflake", "redshift", "bigquery", "star schema"],
    "Apache Spark": ["spark", "pyspark", "hadoop", "big data"],
    "Apache Airflow": ["airflow"],
    "HTML": ["html5"],
    "CSS": ["css3", "sass", "scss"],
    "Responsive Design": ["responsive web design", "bootstrap", "tailwind", "tailwind css", "mobile first"],
    "React": ["reactjs", "react.js"],
    "Angular": ["angularjs", "angular.js"],
    "Vue": ["vuejs", "vue.js"],
    "Node.js": ["node", "nodejs", "node js"],
    "Express": ["expressjs", "express.js"],
    "Flask": [],
    "Django": [],
    "FastAPI": ["fast api"],
    "Spring Boot": ["spring", "springboot", "spring framework", "hibernate"],
    "REST API": ["rest", "restful api", "restful apis", "rest apis", "api development", "apis",
                 "web services", "api design"],
    "Git": ["github", "gitlab", "version control", "git/github", "git & github", "git and github"],
    "Docker": ["containers", "containerization", "docker compose"],
    "Kubernetes": ["k8s"],
    "Linux": ["ubuntu", "unix", "linux administration", "red hat"],
    "Shell Scripting": ["bash", "shell", "bash scripting", "powershell"],
    "AWS": ["amazon web services", "ec2", "s3", "aws cloud"],
    "Azure": ["microsoft azure"],
    "GCP": ["google cloud", "google cloud platform"],
    "Terraform": ["infrastructure as code", "iac"],
    "CI/CD": ["cicd", "jenkins", "github actions", "continuous integration", "gitlab ci"],
    "OOP": ["object oriented programming", "object-oriented programming", "oops", "object oriented",
            "object oriented design"],
    "Data Structures": ["dsa", "data structures and algorithms", "algorithms", "data structure",
                        "data structures & algorithms"],
    "Unit Testing": ["testing", "pytest", "junit", "jest", "unittest", "tdd"],
    "Manual Testing": ["functional testing", "software testing", "regression testing"],
    "Test Case Design": ["test cases", "test case writing", "test plans", "test planning"],
    "Selenium": ["cypress", "playwright", "test automation", "automation testing"],
    "API Testing": ["postman", "api testing with postman"],
    "Jira": ["bug tracking", "bugzilla", "issue tracking"],
    "Figma": ["adobe xd", "sketch"],
    "UI Design": ["ui/ux", "ui ux design", "user interface design", "ui", "visual design"],
    "UX Research": ["user research", "usability testing", "ux"],
    "Wireframing": ["prototyping", "wireframes", "mockups"],
    "Design Thinking": [],
    "Android": ["android development", "android studio", "android sdk"],
    "Kotlin": [],
    "Flutter": [],
    "Dart": [],
    "React Native": [],
    "Swift": ["swiftui"],
    "iOS Development": ["ios", "ios app development", "xcode"],
    "Networking": ["computer networks", "computer networking", "tcp/ip", "tcpip", "lan wan", "routing and switching"],
    "Cisco": ["ccna", "cisco packet tracer", "packet tracer"],
    "Troubleshooting": ["technical support", "debugging", "root cause analysis"],
    "Cybersecurity": ["cyber security", "information security", "infosec", "ethical hacking",
                      "network security", "penetration testing", "vapt"],
    "Security Tools": ["wireshark", "nmap", "burp suite", "metasploit", "kali linux", "siem", "splunk"],
    "Cryptography": ["encryption"],
    "Digital Marketing": ["online marketing", "digital marketing strategy", "performance marketing"],
    "SEO": ["search engine optimization", "search engine optimisation"],
    "Content Writing": ["copywriting", "blogging", "content creation", "content marketing"],
    "Social Media Marketing": ["social media", "smm", "social media management"],
    "Google Analytics": ["ga4", "web analytics"],
    "Email Marketing": ["mailchimp"],
    "Requirement Gathering": ["requirements analysis", "business analysis", "requirements gathering",
                             "stakeholder management", "user stories"],
    "Communication": ["communication skills", "verbal communication", "written communication",
                      "english communication", "presentation skills", "public speaking"],
    "Teamwork": ["team work", "collaboration", "team player"],
    "Problem Solving": ["problem-solving", "analytical thinking", "analytical skills", "logical thinking",
                        "critical thinking"],
    "Leadership": ["team leadership", "team lead"],
}

# knowing the key skill also proves these (only obvious, one-directional implications)
IMPLIES = {
    "React": ["JavaScript"], "Vue": ["JavaScript"], "Node.js": ["JavaScript"], "Express": ["Node.js", "JavaScript"],
    "TypeScript": ["JavaScript"], "Angular": ["TypeScript", "JavaScript"], "React Native": ["React", "JavaScript"],
    "Flask": ["Python"], "Django": ["Python"], "FastAPI": ["Python"], "Pandas": ["Python"], "NumPy": ["Python"],
    "scikit-learn": ["Python", "Machine Learning"], "TensorFlow": ["Python", "Machine Learning", "Deep Learning"],
    "PyTorch": ["Python", "Machine Learning", "Deep Learning"], "Keras": ["Python", "Machine Learning", "Deep Learning"],
    "Deep Learning": ["Machine Learning"], "Spring Boot": ["Java"], "Kubernetes": ["Docker"],
    "Power BI": ["Data Visualization"], "Tableau": ["Data Visualization"], "Kotlin": ["Android"],
    "Apache Airflow": ["ETL"], "Cisco": ["Networking"], "Flutter": ["Dart"], "Swift": ["iOS Development"],
    "Security Tools": ["Cybersecurity"],
}

# one-line "how to learn it" tips shown with suggestions (anything missing gets a generic tip)
HINTS = {
    "SQL": "Practise joins, GROUP BY and window functions on a free sample database.",
    "Python": "Work through a beginner course, then automate a small task end to end.",
    "Excel": "Learn pivot tables, lookups (XLOOKUP) and charts using a real dataset.",
    "Power BI": "Build one dashboard from a public dataset and publish a screenshot.",
    "Tableau": "Recreate a public dashboard with Tableau Public.",
    "Statistics": "Cover distributions, hypothesis testing and regression with worked examples.",
    "Machine Learning": "Train and evaluate 3 models in scikit-learn on a Kaggle dataset.",
    "Deep Learning": "Build an image classifier with Keras or PyTorch.",
    "Pandas": "Clean and summarise a messy CSV file using Pandas.",
    "NumPy": "Learn arrays and vectorised operations alongside Pandas.",
    "scikit-learn": "Follow the official tutorials, then fit a model on your own data.",
    "Data Cleaning": "Take a messy dataset: fix types, missing values and duplicates, and document the steps.",
    "Data Visualization": "Make 5 charts of one dataset and write what each one shows.",
    "Git": "Put every project on GitHub with clear commits and a README.",
    "Docker": "Containerise one of your projects with a Dockerfile.",
    "Kubernetes": "Deploy a container to a local cluster using minikube or kind.",
    "Linux": "Use Linux daily: file permissions, processes, package managers, ssh.",
    "Shell Scripting": "Automate a backup or log clean-up task with a Bash script.",
    "AWS": "Study for Cloud Practitioner and deploy a small app on EC2 or S3.",
    "CI/CD": "Add a GitHub Actions workflow that runs tests on every push.",
    "REST API": "Build a CRUD API and document it with example requests.",
    "Flask": "Build a small app with a database and login using Flask.",
    "Django": "Follow the official polls tutorial, then add authentication.",
    "FastAPI": "Build a typed API and explore its automatic docs page.",
    "Spring Boot": "Build a REST service with Spring Boot and a database.",
    "React": "Build a to-do app, then one that calls a real API.",
    "JavaScript": "Master the fundamentals (DOM, async/await, fetch) before frameworks.",
    "TypeScript": "Convert a small JavaScript project to TypeScript.",
    "HTML": "Hand-code 2 static pages without a template.",
    "CSS": "Recreate a real site layout with Flexbox and Grid.",
    "Responsive Design": "Make a page work from phone to desktop using media queries.",
    "Node.js": "Build an Express API with a database.",
    "OOP": "Model a small system (library, bank) with classes and inheritance.",
    "Data Structures": "Solve 50 problems on arrays, hash maps, trees and graphs.",
    "Unit Testing": "Write tests for one of your projects until key paths are covered.",
    "Manual Testing": "Write test cases for a real website and log the bugs you find.",
    "Selenium": "Automate a login and search flow with Selenium or Playwright.",
    "Figma": "Design a 5-screen mobile app flow and share the prototype.",
    "UX Research": "Interview 5 users about one problem and summarise the findings.",
    "Cybersecurity": "Practise on TryHackMe or Hack The Box beginner rooms.",
    "Networking": "Learn the OSI model, IP addressing and subnetting; simulate a LAN.",
    "Communication": "Present a project in 5 minutes to friends and ask for feedback.",
    "Requirement Gathering": "Write user stories and acceptance criteria for any app you use.",
    "SEO": "Optimise a small blog and track rankings with Search Console.",
    "Google Analytics": "Add GA4 to a site and build a simple report.",
    "ETL": "Build a pipeline that loads a CSV into a database on a schedule.",
    "Apache Spark": "Process a large CSV with PySpark locally.",
    "Terraform": "Provision a cloud resource with Terraform code.",
}


def skill_key(text):
    """'Power-BI' / 'power bi' / 'PowerBI' all become 'powerbi'."""
    return re.sub(r"[^a-z0-9+#]", "", str(text).lower())


# ------------------------------------------------------------------------------ job catalog
def _parse(spec):
    """'SQL:4, Power BI|Tableau:4' -> [{'alts': ['SQL'], 'weight': 4}, ...]"""
    out = []
    for part in spec.split(","):
        name, weight = part.rsplit(":", 1)
        out.append({"alts": [a.strip() for a in name.split("|")], "weight": int(weight)})
    return out


def _job(title, area, summary, spec):
    return {"title": title, "area": area, "summary": summary, "requirements": _parse(spec)}


JOBS = [
    _job("Data Analyst", "Data", "Turn raw data into dashboards and decisions.",
         "SQL:4, Excel:4, Statistics:4, Power BI|Tableau:4, Python:3, Data Cleaning:1, Communication:1"),
    _job("Data Scientist", "Data", "Build models that predict and explain.",
         "Machine Learning:5, Python:4, Statistics:4, SQL:3, Pandas:3, scikit-learn:3, Data Visualization:2, NumPy:2"),
    _job("Machine Learning Engineer", "Data", "Train, ship and maintain ML systems.",
         "Machine Learning:5, Python:5, TensorFlow|PyTorch:4, Deep Learning:3, Statistics:3, NumPy:2, Pandas:2, Git:1, Docker:1"),
    _job("Data Engineer", "Data", "Build the pipelines that move and store data.",
         "SQL:5, Python:4, ETL:4, Data Warehousing:3, Apache Spark|Apache Airflow:3, AWS|Azure|GCP:3, Git:2, Linux:1"),
    _job("Business Analyst", "Business", "Bridge business needs and technical teams.",
         "Requirement Gathering:4, Communication:4, Excel:4, SQL:3, Power BI|Tableau:3, Statistics:2, Problem Solving:2, Jira:1"),
    _job("Python Developer", "Software", "Build applications and services in Python.",
         "Python:5, SQL:3, Git:2, OOP:2, Flask|Django|FastAPI:2, REST API:1"),
    _job("Software Engineer (Fresher)", "Software", "Entry-level generalist developer role.",
         "Data Structures:4, OOP:4, Python|Java|C++|C#|JavaScript:5, Git:3, SQL:3, Problem Solving:3, Unit Testing:1"),
    _job("Full-Stack Developer", "Software", "Build both the interface and the server.",
         "JavaScript:4, HTML:3, CSS:3, React|Angular|Vue:4, Node.js|Django|Flask|Spring Boot:4, SQL|MongoDB:3, REST API:3, Git:2"),
    _job("Frontend Developer", "Software", "Craft fast, accessible user interfaces.",
         "JavaScript:5, HTML:4, CSS:4, React|Angular|Vue:4, Git:2, Responsive Design:2, TypeScript:1"),
    _job("Backend Developer", "Software", "Design APIs, databases and server logic.",
         "Python|Java|Node.js:4, REST API:4, SQL:4, Flask|Django|FastAPI|Spring Boot|Express:3, Git:2, Docker:2, MongoDB:1"),
    _job("Java Developer", "Software", "Build enterprise applications in Java.",
         "Java:5, OOP:4, Spring Boot:4, SQL:3, REST API:3, Data Structures:3, Git:2, Unit Testing:1"),
    _job("Mobile App Developer", "Software", "Build Android, iOS or cross-platform apps.",
         "Android|Flutter|React Native|iOS Development:5, Kotlin|Java|Dart|Swift|JavaScript:3, REST API:3, Git:2, Firebase:2, UI Design:2"),
    _job("DevOps Engineer", "Cloud & Infra", "Automate building, testing and running software.",
         "Linux:4, Docker:4, CI/CD:4, Git:3, Kubernetes:3, AWS|Azure|GCP:3, Shell Scripting:2, Terraform:2, Networking:1"),
    _job("Cloud Engineer", "Cloud & Infra", "Design and run systems on the cloud.",
         "AWS|Azure|GCP:5, Linux:3, Networking:3, Docker:2, Terraform:2, Python|Shell Scripting:2, SQL:1"),
    _job("Network Engineer", "Cloud & Infra", "Keep networks fast, secure and online.",
         "Networking:5, Cisco:3, Linux:3, Troubleshooting:2, Cybersecurity:2, Shell Scripting:1"),
    _job("Cybersecurity Analyst", "Security", "Detect, investigate and prevent attacks.",
         "Cybersecurity:5, Networking:4, Linux:4, Security Tools:3, Cryptography:2, Python|Shell Scripting:2"),
    _job("QA / Test Engineer", "Quality", "Make sure software works before users see it.",
         "Manual Testing:4, Selenium:4, Test Case Design:3, SQL:2, Jira:2, API Testing:2, Python|Java:2"),
    _job("UI/UX Designer", "Design", "Design products people enjoy using.",
         "Figma:5, UI Design:4, UX Research:3, Wireframing:3, Communication:2, Design Thinking:2, HTML|CSS:1"),
    _job("Digital Marketing Executive", "Marketing", "Grow audiences and customers online.",
         "Digital Marketing:5, SEO:4, Content Writing:3, Social Media Marketing:3, Google Analytics:3, Communication:2, Email Marketing:1"),
]


# ------------------------------------------------------------------ canonical lookup (built once)
def _build_lookup():
    names = set(ALIASES)
    for job in JOBS:
        for req in job["requirements"]:
            names.update(req["alts"])
    lookup = {}
    for canon in names:
        lookup[skill_key(canon)] = canon
    for canon, aliases in ALIASES.items():
        for a in aliases:
            lookup.setdefault(skill_key(a), canon)
    return lookup, sorted(names, key=str.lower)


_LOOKUP, VOCAB = _build_lookup()

# a catalog typo would silently make a skill unmatchable, so fail loudly at import
for _src, _targets in IMPLIES.items():
    assert _src in VOCAB and all(t in VOCAB for t in _targets), _src


def canonical(name):
    """Canonical skill for what the student typed, or None if we don't track it."""
    return _LOOKUP.get(skill_key(name))


# ------------------------------------------------------------------------------ the algorithm
def student_skills(rows):
    """rows: [{'name':..., 'level':1-5}] -> ({canonical: info}, [unrecognised names])."""
    have, unknown = {}, []
    for r in rows:
        name = str(r.get("name") or "").strip()
        if not name:
            continue
        canon = canonical(name)
        if not canon:
            if name not in unknown:
                unknown.append(name)
            continue
        level = int(r.get("level") or 3)
        if canon not in have or level > have[canon]["level"]:
            have[canon] = {"level": level, "name": name, "implied_by": None}
    for canon in list(have):                       # apply implications (never overwrite a listed skill)
        for implied in IMPLIES.get(canon, []):
            if implied not in have:
                have[implied] = {"level": have[canon]["level"], "name": implied, "implied_by": canon}
    return have, unknown


def _priority(weight):
    return "must-have" if weight >= 4 else "important" if weight == 3 else "nice-to-have"


def _label(pct):
    return ("Excellent fit" if pct >= 80 else "Good fit" if pct >= 60
            else "Partial fit" if pct >= 40 else "Early stage")


def score_job(job, have):
    total = sum(r["weight"] for r in job["requirements"])
    matched, missing, got = [], [], 0
    for req in job["requirements"]:
        hit = [a for a in req["alts"] if a in have]
        label = " / ".join(req["alts"])
        if hit:
            best = max(hit, key=lambda a: have[a]["level"])
            info = have[best]
            got += req["weight"]
            matched.append({"skill": best, "requirement": label, "weight": req["weight"], "level": info["level"],
                            "implied_by": info["implied_by"],
                            "weak": info["level"] <= 2 and not info["implied_by"]})
        else:
            missing.append({"skill": req["alts"][0], "requirement": label, "alts": req["alts"],
                            "weight": req["weight"], "priority": _priority(req["weight"]),
                            "gain": round(100 * req["weight"] / total),
                            "hint": HINTS.get(req["alts"][0], f"Take a beginner course in {req['alts'][0]} and build one small project.")})
    exact = 100 * got / total
    must_total = sum(r["weight"] for r in job["requirements"] if r["weight"] >= 4)
    must_got = sum(m["weight"] for m in matched if m["weight"] >= 4)
    matched.sort(key=lambda m: -m["weight"])
    missing.sort(key=lambda m: (-m["weight"], m["requirement"]))
    return {"title": job["title"], "area": job["area"], "summary": job["summary"],
            "percent": int(exact + 0.5), "exact": exact, "label": _label(int(exact + 0.5)),
            "matched": matched, "missing": missing, "matched_weight": got, "total_weight": total,
            "must_have": f"{sum(1 for m in matched if m['weight'] >= 4)}/{sum(1 for r in job['requirements'] if r['weight'] >= 4)}",
            "_must_got": must_got, "_must_total": must_total}


def recommend(skill_rows, best_n_for_learning=5, learn_limit=6):
    have, unknown = student_skills(skill_rows)
    scored = [score_job(j, have) for j in JOBS]
    scored = [s for s in scored if s["matched_weight"] > 0]      # at least one real skill match
    scored.sort(key=lambda s: (-s["exact"], -s["_must_got"], s["title"]))
    for i, s in enumerate(scored, 1):
        s["rank"] = i
        for k in ("exact", "_must_got", "_must_total"):
            s.pop(k)

    # Skills worth learning next. Each missing skill is scored by the % it adds to a role, weighted by
    # how close the student already is to that role (finishing a 90% path beats starting a 40% one).
    agg = {}
    for s in scored[:best_n_for_learning]:
        for m in s["missing"]:
            a = agg.setdefault(m["skill"], {"skill": m["skill"], "hint": m["hint"], "score": 0.0, "roles": []})
            a["score"] += m["gain"] * s["percent"] / 100
            a["roles"].append({"title": s["title"], "gain": m["gain"]})
    learn = sorted(agg.values(), key=lambda a: (-a["score"], -len(a["roles"]), a["skill"]))[:learn_limit]
    for a in learn:
        a["score"] = round(a["score"], 1)

    return {"jobs": scored, "learn_next": learn, "recognized": sorted(have, key=str.lower),
            "unrecognized": unknown, "skill_count": len(have)}
