"""Rule-based skill, experience and seniority extraction."""

import pytest

from app.skills import Extraction, extract


def skills(text: str) -> list[str]:
    return extract(text).skills


# ---------- skills ----------


def test_basic_skills_are_sorted_and_canonical():
    assert skills("Python, FastAPI ve PostgreSQL bilen") == ["FastAPI", "PostgreSQL", "Python"]


def test_each_skill_is_listed_once():
    assert skills("Python, python, PYTHON") == ["Python"]


def test_javascript_is_not_java():
    assert skills("JavaScript ve TypeScript") == ["JavaScript", "TypeScript"]


def test_state_management_is_a_frontend_skill():
    assert skills("State management and component testing") == ["State management"]
    assert skills("Redux Toolkit or Zustand") == ["State management"]
    assert skills("a shipment state machine") == []


def test_java_next_to_javascript():
    assert skills("Java veya JavaScript") == ["Java", "JavaScript"]


def test_csharp_and_dotnet_with_punctuation():
    found = skills("(C#, .NET Core) ve ASP.NET MVC")
    assert "C#" in found
    assert ".NET" in found


def test_domain_names_are_not_dotnet():
    assert ".NET" not in skills("Başvuru için kariyer@ornek.net adresine yazın")


@pytest.mark.parametrize("text", ["go-to person", "good communication", "we go fast", "Go-getter"])
def test_go_is_not_matched_in_ordinary_words(text):
    assert "Go" not in skills(text)


@pytest.mark.parametrize("text", ["Golang veya Go", "Go ve Python", "golang"])
def test_go_language(text):
    assert "Go" in skills(text)


def test_nodejs_does_not_add_javascript_by_itself():
    assert skills("Node.js ile servis") == ["Node.js"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Postgres", "PostgreSQL"),
        ("k8s", "Kubernetes"),
        ("Node", "Node.js"),
        ("ci/cd pipeline", "CI/CD"),
        ("CI / CD", "CI/CD"),
        ("mikroservis mimarisi", "Microservices"),
        ("micro-services", "Microservices"),
        ("RESTful servisler", "REST"),
        ("REST API", "REST"),
        ("Amazon Web Services", "AWS"),
        ("Google Cloud", "GCP"),
        ("MS SQL", "MSSQL"),
        ("SQL Server", "MSSQL"),
        ("Spring Boot", "Spring"),
        ("Rabbit MQ", "RabbitMQ"),
        ("büyük dil modelleri", "LLM"),
        ("Retrieval-Augmented Generation", "RAG"),
    ],
)
def test_aliases_map_to_canonical_names(text, expected):
    assert expected in skills(text)


def test_postgresql_is_not_plain_sql():
    assert skills("PostgreSQL") == ["PostgreSQL"]


def test_ordinary_words_are_not_skills():
    assert skills("Take a rest, react quickly and enjoy the rag-tag team spirit") == []


def test_turkish_suffixes_after_apostrophe():
    assert skills("Python'da ve Docker'ı kullanarak") == ["Docker", "Python"]


def test_empty_text():
    assert extract("") == Extraction(skills=[], experience_years=None, seniority=None)


# ---------- experience ----------


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("3+ years of experience", 3),
        ("en az 2 yıl deneyim", 2),
        ("2-4 years", 2),
        ("2 – 4 yıl", 2),
        ("1 yıl", 1),
        ("3 yıllık tecrübe", 3),
        ("minimum 5 yrs", 5),
        ("5+ years overall, 2 years with Go", 5),
        ("deneyim şartı yok", None),
    ],
)
def test_experience_years(text, years):
    assert extract(text).experience_years == years


def test_unrealistic_numbers_are_ignored():
    assert extract("Company founded 150 years ago").experience_years is None


# ---------- seniority ----------


@pytest.mark.parametrize(
    "text",
    ["Junior Backend Developer", "Jr. Developer", "yeni mezun mühendis", "New Grad 2027"],
)
def test_junior_words(text):
    assert extract(text).seniority == "junior"


@pytest.mark.parametrize("text", ["Senior Python Developer", "Kıdemli Yazılım Mühendisi"])
def test_senior_words(text):
    assert extract(text).seniority == "senior"


def test_mid_level_words():
    assert extract("Mid-level backend engineer").seniority == "mid"


def test_first_seniority_word_wins():
    assert extract("Senior engineer who mentors junior developers").seniority == "senior"
    assert extract("Junior developer working with senior engineers").seniority == "junior"


@pytest.mark.parametrize(
    ("text", "level"),
    [("1 yıl deneyim", "junior"), ("3 years", "mid"), ("6+ years", "senior"), ("Python", None)],
)
def test_seniority_from_years_when_no_word(text, level):
    assert extract(text).seniority == level


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("Şirketimiz 20 yıldır sektörde. En az 2 yıl deneyim.", 2),
        ("Founded 15 years ago, we need 3+ years of Python.", 3),
        ("A 10 year old company looking for juniors", None),
        ("30 yıllık geçmişe sahip firmamız", None),
    ],
)
def test_company_age_is_not_experience(text, years):
    assert extract(text).experience_years == years


def test_company_age_does_not_make_a_posting_senior():
    assert extract("Şirketimiz 20 yıldır sektörde. 1 yıl deneyim yeterli.").seniority == "junior"
