from dataclasses import replace
from pathlib import Path

import pytest

from indiaok.eligibility import classify
from indiaok.models import Job
from indiaok.skills import conditions, extract
from indiaok.titles import Titles

JOB = Job("a", "Example", "Data Engineer", "Remote", "", "https://example.org/a", None, "ashby")


def test_working_conditions() -> None:
    lines = ["Working Hours: U.S. Business Hours", "4+ years of experience as a data engineer"]
    assert conditions("\n".join(lines)) == lines
    assert conditions("5 to 8 years of experience " + "in data " * 35) == [
        "5 to 8 years of experience"
    ]


def test_new_role_skills() -> None:
    assert extract("Spark, SQL, Power BI, DAX", ["bi"])[:3] == ["SQL", "Power BI", "DAX"]
    assert extract("Statistics, forecasting and A/B tests", ["science"]) == [
        "Statistics",
        "Forecasting",
        "A/B tests",
    ]


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Remote - India", "india_ok"),
        ("India (Remote)", "india_ok"),
        ("India • Work from home", "india_ok"),
        ("Remote, Bengaluru", "india_ok"),
        ("Remote in Mumbai, India", "india_ok"),
        ("WFH | Hyderabad", "india_ok"),
        ("Home-based, Delhi", "india_ok"),
        ("India / Singapore (Remote)", "india_ok"),
        ("Remote (AMER, EMEA, India)", "india_ok"),
        ("Home based - Worldwide", "region_ok"),
        ("Remote – APAC", "region_ok"),
        ("Remote: Asia Pacific", "region_ok"),
        ("Remote, Global", "region_ok"),
        ("100% remote, anywhere", "region_ok"),
        ("Fully remote (any time zone)", "region_ok"),
        ("Remote / Any timezone", "region_ok"),
        ("Remote, all timezones", "region_ok"),
        ("Remote, US only", "excluded"),
        ("Remote - Canada", "excluded"),
        ("Remote anywhere in Europe", "excluded"),
        ("EU residents only", "excluded"),
        ("Remote - EMEA", "excluded"),
        ("Remote (AMER)", "excluded"),
        ("Remote - LATAM", "excluded"),
        ("Remote - SF Bay Area", "excluded"),
        ("Prague", "excluded"),
        ("Casablanca", "excluded"),
        ("Headquarters (Lehi, UT)", "excluded"),
        ("Remote - Australia & New Zealand", "excluded"),
        ("Remote worldwide except India", "excluded"),
        ("Remote APAC (Singapore only)", "excluded"),
        ("Bengaluru, India (Hybrid)", "excluded"),
        ("Remote, India (must be in the office on Fridays)", "excluded"),
        ("On-site India", "excluded"),
        ("India", "unclear"),
        ("Remote", "unclear"),
        ("Remote-first", "unclear"),
        ("Global HQ", "unclear"),
        ("", "unclear"),
    ],
)
def test_locations(location: str, expected: str) -> None:
    result, quote = classify(replace(JOB, location=location))
    assert result == expected
    if expected.endswith("_ok"):
        assert quote == location


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Candidates must reside in the United States.", "excluded"),
        ("US work authorization required.", "excluded"),
        ("Candidates must be authorized to work in the U.S.", "excluded"),
        ("Applicants must be based in Germany.", "excluded"),
        ("This role can be filled in European, Middle East or American time zones.", "excluded"),
        ("This role is hybrid.", "excluded"),
        ("We cannot hire in India.", "excluded"),
        ("India is not eligible.", "excluded"),
        ("Applications are open to candidates based in India.", "india_ok"),
        ("You can work from anywhere.", "region_ok"),
        ("We hire globally.", "region_ok"),
        ("Location: Remote (AMER, EMEA and India).", "india_ok"),
        ("Location: Remote (AMER and EMEA)", "excluded"),
        ("Location: Remote (Europe)", "excluded"),
        ("Location: EMEA", "excluded"),
        ("Compensation varies by location worldwide.", "unclear"),
        ("Candidates receive benefits based on geographical location worldwide.", "unclear"),
        ("This role offers pay based on location in India.", "unclear"),
        ("Candidates may be based anywhere in APAC.", "region_ok"),
        ("Our clients are based in India.", "unclear"),
        ("Join our global team of engineers.", "unclear"),
        ("We have offices in India and Japan.", "unclear"),
        ("This role works with our global customers.", "unclear"),
    ],
)
def test_description(text: str, expected: str) -> None:
    status, quote = classify(replace(JOB, description=f"Join us. {text} Build pipelines."))
    assert status == expected
    if status.endswith("_ok"):
        assert quote == text


def test_veto_overrides_worldwide_and_india() -> None:
    line = "Applicants must be based in Canada."
    assert classify(
        replace(JOB, location="Remote worldwide", description="We hire in India. " + line)
    ) == ("excluded", line)
    assert (
        classify(replace(JOB, location="Remote - UK", description="We hire globally."))[0]
        == "excluded"
    )
    assert (
        classify(replace(JOB, location="India", workplace="hybrid", description="Fully remote."))[0]
        == "excluded"
    )


def test_foreign_region_overrides_incidental_compensation_text() -> None:
    restriction = "Location: Remote (AMER and EMEA)"
    description = restriction + "\nPay varies by location worldwide."
    job = replace(JOB, location="", workplace="remote", description=description)
    assert classify(job) == ("excluded", restriction)


def test_negated_foreign_location_allows_independent_hiring_evidence() -> None:
    line = "Location: Open to anyone based outside the U.S."
    assert classify(replace(JOB, description=line))[0] == "unclear"
    job = replace(JOB, description=line + "\nWork from anywhere.")
    assert classify(job) == ("region_ok", "Work from anywhere.")


@pytest.mark.parametrize("location", ["Remote, India", "Remote worldwide"])
@pytest.mark.parametrize(
    "line",
    [
        "Location: Sydney, Australia",
        "Location: Paris, France",
        "Location: Remote (Brisbane, QLD, Australia)",
        "This is a hybrid role combining remote and on-site work.",
        "Work from office is mandatory.",
        "You must work from our office in Delhi.",
    ],
)
def test_workplace_restrictions_override_feed_labels(location: str, line: str) -> None:
    assert classify(replace(JOB, location=location, description=line)) == ("excluded", line)


@pytest.mark.parametrize(
    "sentence",
    [
        "We do not hire in India.",
        "Not accepting applications from India.",
        "You must reside in Finland.",
        "This role is not open to applicants in India.",
        "No Indian residents.",
        "We hire anywhere except for India.",
        "We are unable to hire candidates based in India.",
        "Restricted to residents of the European Union.",
        "India-based candidates are not eligible.",
        "Remote - USA.",
    ],
)
def test_explicit_veto(sentence: str) -> None:
    job = replace(JOB, location="Remote worldwide", description=sentence)
    assert classify(job) == ("excluded", sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "Remote only in select countries.",
        "Applicants must reside in one of our payroll locations.",
    ],
)
def test_country_list_missing(sentence: str) -> None:
    assert classify(replace(JOB, location="Remote worldwide", description=sentence))[0] == "unclear"


def test_long_evidence_is_literal() -> None:
    description = "We are hiring " + ("great " * 50) + "candidates based in India."
    status, quote = classify(replace(JOB, description=description))
    assert status == "india_ok" and quote in description and "India" in quote and len(quote) <= 200


@pytest.mark.parametrize(
    "title",
    [
        "Senior Data Engineer",
        "Analytics Engineer II",
        "Data Platform Lead",
        "ETL Developer",
        "Data Infrastructure",
        "Big Data Architect",
        "BI ENGINEER",
        "VP, Data Engineering",
        "Data-Engineer",
    ],
)
def test_titles(title: str) -> None:
    assert Titles().matches(title)


@pytest.mark.parametrize(
    "title",
    [
        "Manager of Sales Data Engineering",
        "Metadata Engineer",
        "Sales Analyst",
        "Software Engineer",
        "Petland",
        "Political Scientist",
    ],
)
def test_non_data(title: str) -> None:
    assert not Titles().matches(title)


@pytest.mark.parametrize(
    ("title", "roles"),
    [
        ("Senior Product Data Analyst", ["analyst"]),
        ("Data Analyst / Data Engineer", ["engineering", "analyst"]),
        ("Senior Data Scientist, Credit Risk", ["science"]),
        ("Lead, Data Science", ["science"]),
        ("BI Developer", ["bi"]),
        ("Power BI Developer", ["bi"]),
        ("PowerBI Developer", ["bi"]),
        ("BI Full Stack Developer", ["bi"]),
        ("Azure Data Architect", ["engineering"]),
        ("Business Intelligence Developer", ["bi"]),
        ("BI (Business Intelligence) Developer", ["bi"]),
        ("BI Analyst", ["analyst"]),
        ("Reporting Analyst", []),
        ("Business Analyst", []),
        ("Metadata Analyst", []),
        ("SME Task Creator – Data, Business & BI Analysts", []),
        ("Product Manager, Data Platform", []),
    ],
)
def test_role_families(title: str, roles: list[str]) -> None:
    assert Titles().roles(title) == roles


def test_foreign_title_when_location_is_missing() -> None:
    job = replace(JOB, location="", title="Data Architect Mexico", workplace="remote")
    assert classify(job) == ("excluded", "Data Architect Mexico")


@pytest.mark.parametrize(
    "line",
    ["Type: Full-time, remote", "This is a full-time remote position.", "#LI-Remote"],
)
def test_explicit_remote_terms(line: str) -> None:
    job = replace(JOB, location="India", description=line)
    assert classify(job) == ("india_ok", "India")
    assert classify(replace(job, description=line + "\n#LI-HYBRID"))[0] == "excluded"
    assert classify(replace(job, description="Experience managing remote teams."))[0] == "unclear"


def test_adjacent_titles_need_evidence_of_data_work() -> None:
    titles = Titles()
    for title in ("Sr. Product Analyst", "GTM Insights Analyst"):
        assert titles.roles(title, "SQL for dashboards and reporting") == ["analyst"]
        assert titles.roles(title, "Build dashboards") == []
        assert titles.roles(title, "Advanced SQL") == []
    assert titles.roles("Software Engineer, Data", "Scale data infrastructure") == ["engineering"]
    assert titles.roles("Software Engineer, Data", "Create UI components") == []
    for name in ("Senior Snowflake Engineer", "Databricks Engineer", "Data Vault Engineer"):
        assert titles.roles(name, "Build data pipelines and optimize ETL") == ["engineering"]
        assert not titles.matches(name, "Technical support")


def test_remote_with_hybrid_conflict() -> None:
    india = replace(JOB, location="India", workplace="remote")
    for line in [
        "#LI-HYBRID",
        "Flexible hours and a hybrid working model.",
        "Work Mode: Hybrid – 3 days in the office.",
        "Work Mode- Work from Office",
        "Shift from 2 PM to 12 AM IST (Hybrid)",
        "This is a hybrid role based in Bangalore.",
        "This is an on-site position.",
        "3 days work from office",
        "2 days per week in the office",
        "Mandatory one month work from office requirement.",
        "This is a hybrid role across India.",
        "India | Full-time | 🏢 Hybrid | Designer",
        "Location: Bangalore, India (Hybrid ) Team: Marketing",
        "Location: Bengaluru, Hybrid Experience: 5 years",
        "This role requires working in office 3 days per week.",
        "A role that requires regular in-office presence.",
        "You will be expected to be in the office with peers three days a week.",
        "Requires 2 days/week in the office.",
    ]:
        assert classify(replace(india, description=line)) == ("excluded", line)
    text = "This is a hybrid developer/support role. It is 100% remote from India."
    assert classify(replace(india, description=text)) == (
        "india_ok",
        "It is 100% remote from India.",
    )


@pytest.mark.parametrize(
    "line",
    [
        "No mandatory days in the office.",
        "We do not require regular in-office presence.",
        "We don't require three days in the office.",
        "Two days a week in the office are optional.",
        "This is a hybrid role combining design and support.",
        "This is a hybrid role combining research and optional on-site work.",
        "Work from office is not mandatory.",
        "Experience using Microsoft Office is required.",
        "Working from our office in Delhi is optional.",
        "Location: Paris, France or Delhi, India",
        "Experience with hybrid cloud deployments.",
    ],
)
def test_no_office_mandate(line: str) -> None:
    job = replace(JOB, location="India", workplace="remote", description=line)
    assert classify(job) == ("india_ok", "India")
    assert classify(replace(job, description=line + " US only."))[0] == "excluded"


def test_ambiguous_titles_need_specific_description() -> None:
    titles = Titles()
    assert titles.roles("Senior Data Specialist", "Senior Lead Data Engineer") == ["engineering"]
    assert not titles.matches("Data Specialist", "Enter and audit customer records")
    assert not titles.matches("Product Owner", "Work with our data engineering team")


def test_config(tmp_path: Path) -> None:
    path = tmp_path / "titles.yaml"
    path.write_text("include: [Analyst]\nexclude: [Sales Analyst]", encoding="utf-8")
    titles = Titles(path)
    assert titles.matches("Analyst") and not titles.matches("Sales Analyst")
    assert extract("Power BI, SQL, PySpark, NoSQL. We go fast.") == [
        "SQL",
        "PySpark",
        "NoSQL",
        "Power BI",
    ]
