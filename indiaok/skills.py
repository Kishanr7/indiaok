"""Labels extracted from the listing, never inferred requirements."""

import re

SKILLS = [
    "Python",
    "SQL",
    "Scala",
    "Java",
    "Go",
    "Spark",
    "PySpark",
    "Databricks",
    "Snowflake",
    "Airflow",
    "dbt",
    "Kafka",
    "Flink",
    "BigQuery",
    "Redshift",
    "Hadoop",
    "Hive",
    "Trino",
    "PostgreSQL",
    "MySQL",
    "Oracle",
    "MongoDB",
    "Redis",
    "NoSQL",
    "DynamoDB",
    "ClickHouse",
    "AWS",
    "Azure",
    "GCP",
    "S3",
    "Glue",
    "Lambda",
    "EMR",
    "Synapse",
    "Dataflow",
    "Fabric",
    "Power BI",
    "Tableau",
    "Looker",
    "Excel",
    "DAX",
    "Qlik",
    "Superset",
    "ETL",
    "ELT",
    "Data modeling",
    "Data governance",
    "Data warehousing",
    "Data quality",
    "Data pipelines",
    "Delta Lake",
    "Iceberg",
    "Docker",
    "Kubernetes",
    "Terraform",
    "Git",
    "CI/CD",
    "Linux",
    "Bash",
    "REST",
    "APIs",
    "Scrapy",
    "Selenium",
    "Pandas",
    "NumPy",
    "Machine learning",
    "Deep learning",
    "Statistics",
    "Time series",
    "Forecasting",
    "A/B testing",
    "A/B tests",
    "Econometrics",
    "Data structures",
    "NLP",
    "PyTorch",
    "TensorFlow",
    "Scikit-learn",
    "MLflow",
    "Power Query",
    "Microsoft Fabric",
    "SSRS",
    "SSIS",
    "Data visualization",
    "Google Analytics",
    "Looker Studio",
    "Web scraping",
    "Jira",
    "JavaScript",
    "TypeScript",
    "HTML",
    "CSS",
    "React",
    "Angular",
    "Vue.js",
    "Node.js",
    "Next.js",
    "C++",
    "C#",
    ".NET",
    "ASP.NET",
    "Rust",
    "Kotlin",
    "PHP",
    "Django",
    "Spring Boot",
    "GraphQL",
    "Test automation",
    "Cybersecurity",
    "Penetration testing",
    "Product management",
    "Product strategy",
    "User research",
    "Usability testing",
    "Scrum",
    "Figma",
    "Photoshop",
    "Adobe Illustrator",
    "Canva",
    "Wireframing",
    "Prototyping",
    "Graphic design",
    "UX design",
    "SEO",
    "Google Ads",
    "Meta Ads",
    "Email marketing",
    "Content marketing",
    "Social media marketing",
    "Lead generation",
    "Cold calling",
    "Account management",
    "Salesforce",
    "HubSpot",
    "CRM",
    "Customer support",
    "Customer service",
    "Customer success",
    "Zendesk",
    "Intercom",
    "Project management",
    "Vendor management",
    "Supply chain management",
    "Procurement",
    "Logistics",
    "Talent acquisition",
    "Recruitment",
    "Employee relations",
    "Payroll",
    "Workday",
    "Accounting",
    "Bookkeeping",
    "QuickBooks",
    "Financial analysis",
    "Financial modeling",
    "Budgeting",
    "Legal research",
    "Contract drafting",
    "Contract review",
    "GDPR",
    "Instructional design",
    "Curriculum development",
    "Lesson planning",
    "Tutoring",
    "Patient care",
    "Medical coding",
    "Clinical research",
    "Clinical trials",
    "Copywriting",
    "Technical writing",
    "Content writing",
    "Proofreading",
    "Translation",
    "Localization",
]
# Unicode IGNORECASE matches dotted and dotless I as well as long s and Kelvin K.
# Fold these variants before lookup, keeping the source text intact for evidence.
_TURKISH_I = str.maketrans("İı", "Ii")


def _key(label: str) -> str:
    return "".join(label.translate(_TURKISH_I).casefold().split())


LABELS = {_key(skill): skill for skill in SKILLS}
# Consume longer labels first (Looker Studio before Looker). Keep display order separate.
_NAMES = [re.escape(s).replace(r"\ ", r"\s*") for s in sorted(SKILLS, key=len, reverse=True)]
PATTERN = re.compile(r"(?<!\w)(?:" + "|".join(_NAMES) + r")(?!\w)", re.I)
_GO_TO = re.compile(r"[-‑ ]to[-‑ ]", re.I)


def extract(text: str, roles: list[str] | None = None) -> list[str]:
    found = set()
    for match in PATTERN.finditer(text):
        word = match.group()
        skill = LABELS.get(_key(word))
        if skill is None:
            continue
        # Ordinary verbs and benefits language shouldn't become résumé keywords.
        if skill == "Go" and (word != "Go" or _GO_TO.match(text, match.end())):
            continue
        if skill in {"React", "REST", "Excel", "Workday"} and word.islower():
            continue
        found.add(skill)
    priority = []
    if roles and ("bi" in roles or "analyst" in roles):
        priority = ["SQL", "Power BI", "Tableau", "Excel", "Looker", "DAX"]
    elif roles and "science" in roles:
        priority = ["Python", "SQL", "Machine learning", "Statistics", "Forecasting", "A/B tests"]
    return [skill for skill in dict.fromkeys(priority + SKILLS) if skill in found]


def conditions(description: str) -> list[str]:
    """Keep the employer's wording for hours and experience, without guessing a level."""
    patterns = (
        r"\b(?:working hours|work schedule|business hours|time zone overlap|hours of overlap)\b",
        r"\b\d{1,2}(?:\s*(?:[-–]|to)\s*\d{1,2})?\+?\s+years? (?:of |working |in |experience)",
    )
    lines = [s.strip() for s in description.splitlines() if s.strip()]
    quotes = []
    for pattern in patterns:
        for line in lines:
            if len(line) > 200 and (
                match := re.search(
                    r"\b\d{1,2}(?:\s*(?:[-–]|to)\s*\d{1,2})?\+?\s+years? of experience\b",
                    line,
                    re.I,
                )
            ):
                line = match.group()
            if len(line) <= 200 and re.search(pattern, line, re.I) and line not in quotes:
                quotes.append(line)
                break
    return quotes
