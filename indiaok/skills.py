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
    "Web scraping",
    "Jira",
]
LABELS = {skill.lower(): skill for skill in SKILLS}
PATTERN = re.compile(r"\b(?:" + "|".join(map(re.escape, SKILLS)) + r")\b", re.I)


def extract(text: str) -> list[str]:
    found = {LABELS[m.lower()] for m in PATTERN.findall(text) if m.lower() != "go" or m == "Go"}
    return [skill for skill in SKILLS if skill in found]


def conditions(description: str) -> list[str]:
    """Keep the employer's wording for hours and experience, without guessing a level."""
    patterns = (
        r"\b(?:working hours|work schedule|business hours|time zone overlap|hours of overlap)\b",
        r"\b\d{1,2}(?:\s*[-–]\s*\d{1,2})?\+?\s+years? (?:of |working |in |experience)",
    )
    lines = [s.strip() for s in description.splitlines() if 0 < len(s.strip()) <= 200]
    quotes = []
    for pattern in patterns:
        for line in lines:
            if re.search(pattern, line, re.I) and line not in quotes:
                quotes.append(line)
                break
    return quotes
