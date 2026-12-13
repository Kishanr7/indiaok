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
]
LABELS = {skill.lower(): skill for skill in SKILLS}
PATTERN = re.compile(r"\b(?:" + "|".join(map(re.escape, SKILLS)) + r")\b", re.I)


def extract(text: str, roles: list[str] | None = None) -> list[str]:
    found = {LABELS[m.lower()] for m in PATTERN.findall(text) if m.lower() != "go" or m == "Go"}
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
