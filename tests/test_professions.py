import pytest

from indiaok.skills import extract
from indiaok.titles import Titles, is_listing

TITLES = Titles()


@pytest.mark.parametrize(
    ("title", "profession"),
    [
        ("Senior Full-Stack Developer", "software"),
        ("UI Developer", "software"),
        ("IT Specialist", "software"),
        ("Information Security Analyst", "software"),
        ("Product Manager, Data Platform", "product"),
        ("Product Designer", "design"),
        ("Video Editor", "design"),
        ("Product Marketing Manager", "marketing"),
        ("Enterprise Account Executive", "sales"),
        ("Regional Sales Opportunities", "sales"),
        ("Sales Data Analyst", "sales"),
        ("Technical Support Engineer", "support"),
        ("Data Entry Specialist", "operations"),
        ("Technical Recruiter", "people"),
        ("People Operations Lead", "people"),
        ("Financial Analyst", "finance"),
        ("Legal Counsel", "legal"),
        ("English Tutor", "education"),
        ("Registered Nurse", "healthcare"),
        ("Medical Writer", "writing"),
        ("UX Writer", "writing"),
        ("Hindi Translator", "writing"),
        ("Tamil Language Project Contributor", "writing"),
        ("Solution Architect", "software"),
        ("Client Support Analyst", "support"),
        ("Civil Engineer", "other"),
        ("Chef", "other"),
    ],
)
def test_non_data_jobs_stay_visible(title: str, profession: str) -> None:
    assert is_listing(title)
    assert TITLES.professions(title, "Collaborate with the data engineering team") == [profession]
    assert not TITLES.matches(title)


def test_data_roles_keep_priority_and_evidence_requirements() -> None:
    assert TITLES.professions("Data Analyst / Data Engineer") == ["engineering", "analyst"]
    assert TITLES.professions("Product Analyst", "SQL for dashboards") == ["analyst"]
    assert TITLES.professions("Product Analyst") == ["product"]
    assert TITLES.professions("ML Engineer", "Build ML models") == ["ml"]
    assert TITLES.professions("ML Engineer") == ["software"]
    assert not TITLES.candidate("Technical Recruiter")


@pytest.mark.parametrize(
    "title",
    [
        "",
        "  ",
        "---",
        "Join our Talent Network",
        "Data Engineer – TALENT POOL",
        "General Applications (India)",
        "Open Application",
        "Future Opportunities in Sales",
        "Submit your resume",
        "Test Job - Do Not Apply",
    ],
)
def test_generic_signups_are_not_vacancies(title: str) -> None:
    assert not is_listing(title)
    assert TITLES.professions(title) == []


def test_cross_profession_skills_require_explicit_terms() -> None:
    skills = [
        "C++",
        "C#",
        ".NET",
        "TypeScript",
        "React",
        "Node.js",
        "Product management",
        "Figma",
        "SEO",
        "Google Ads",
        "Salesforce",
        "Zendesk",
        "Project management",
        "Talent acquisition",
        "Bookkeeping",
        "Contract drafting",
        "Lesson planning",
        "Patient care",
        "Copywriting",
        "Translation",
    ]
    assert set(extract(", ".join(skills))) == set(skills)
    assert extract("Go-to-market teams react quickly and excel at the rest of the workday.") == []
    assert extract("Securities, nodeXjs, example.net, CRMsoft, typescripts, C, HR, IT, PR") == []
