from app.ranking import COVER_THRESHOLD, Coverage, best_similarities, coverage, is_requirement


def test_identical_vectors_cover_everything():
    vecs = [("a", [1.0, 0.0]), ("b", [0.0, 1.0])]
    result = coverage(vecs, vecs)
    assert result.score == 100
    assert result.covered == result.total == 2


def test_orthogonal_vectors_cover_nothing():
    result = coverage([("r", [1.0, 0.0])], [("c", [0.0, 1.0])])
    assert result.score == 0
    assert result.covered == 0
    assert result.total == 1


def test_score_is_share_of_covered_requirements():
    cv = [("c", [1.0, 0.0, 0.0, 0.0])]
    reqs = [
        ("r1", [1.0, 0.0, 0.0, 0.0]),
        ("r2", [1.0, 0.0, 0.0, 0.0]),
        ("r3", [0.9, 0.1, 0.0, 0.0]),
        ("r4", [0.0, 1.0, 0.0, 0.0]),
    ]
    result = coverage(reqs, cv)
    assert result.covered == 3
    assert result.total == 4
    assert result.score == 75


def test_evidence_pairs_each_requirement_with_its_closest_cv_chunk():
    reqs = [("r0", [1.0, 0.0, 0.0]), ("r1", [0.0, 1.0, 0.0]), ("r2", [0.0, 0.0, 1.0])]
    cv = [("c2", [0.0, 0.1, 1.0]), ("c0", [1.0, 0.1, 0.0]), ("c1", [0.1, 1.0, 0.0])]
    result = coverage(reqs, cv)
    pairs = {e.requirement: e.cv_text for e in result.evidence}
    assert pairs == {"r0": "c0", "r1": "c1", "r2": "c2"}


def test_evidence_is_sorted_by_similarity():
    reqs = [("weak", [0.5, 0.5]), ("strong", [1.0, 0.0]), ("mid", [0.8, 0.2])]
    result = coverage(reqs, [("c", [1.0, 0.0])])
    sims = [e.similarity for e in result.evidence]
    assert sims == sorted(sims, reverse=True)
    assert [e.requirement for e in result.evidence] == ["strong", "mid", "weak"]


def test_empty_cv_or_posting():
    assert coverage([("r", [1.0])], []) == Coverage(0, 0, 1, [])
    assert coverage([], [("c", [1.0])]) == Coverage(0, 0, 0, [])


def test_threshold_default_is_exposed():
    assert COVER_THRESHOLD == 0.55


def test_evidence_marks_covered_at_the_threshold_boundary():
    req = [("r", [0.6, 0.8])]
    cv = [("c", [1.0, 0.0])]
    sim = best_similarities([v for _, v in req], [v for _, v in cv])[0]

    at = coverage(req, cv, threshold=sim)
    below = coverage(req, cv, threshold=sim + 1e-9)

    assert at.evidence[0].covered is True
    assert below.evidence[0].covered is False
    assert at.covered == 1
    assert below.covered == 0


FAR = [1.0, 0.0]
NEAR = [0.0, 1.0]
CLOSE = [0.85, 0.527]  # similarity 0.527 to NEAR: below the threshold, above the skill floor
CV_LANGUAGES = "Languages: Python, SQL, C#, JavaScript (basic), HTML/CSS"


def test_named_skill_in_the_cv_covers_a_requirement_with_low_similarity():
    req = "Knowledge of Java, C#, TypeScript or Python"
    result = coverage([(req, CLOSE)], [(CV_LANGUAGES, NEAR), ("Built a REST API", [0.527, -0.85])])
    assert result.covered == 1
    assert result.evidence[0].covered is True
    assert result.evidence[0].cv_text == CV_LANGUAGES


def test_all_named_skills_are_needed_without_or():
    req = "Experience with Python and Kubernetes"
    result = coverage([(req, CLOSE)], [(CV_LANGUAGES, NEAR)])
    assert result.covered == 0


def test_years_requirement_is_not_covered_by_a_degree():
    req = "7+ years of software development experience"
    degree = "B.Sc. Software Engineering – Example University (2020 – 2024)"
    result = coverage([(req, NEAR)], [(degree, NEAR)])
    assert result.covered == 0
    assert result.evidence[0].covered is False


def test_years_requirement_is_covered_when_the_cv_states_enough_years():
    req = "3+ years of Python experience"
    result = coverage([(req, CLOSE)], [("5 years of backend development with Python", NEAR)])
    assert result.covered == 1


def test_responsibility_and_company_lines_are_not_requirements():
    reqs = [
        ("You work directly with product managers and designers", FAR),
        ("You will build our matching engine", FAR),
        ("We offer a hybrid working model", FAR),
        ("You have experience with Python", NEAR),
    ]
    result = coverage(reqs, [("Python backend projects", NEAR)])
    assert result.total == 1
    assert result.covered == 1
    assert result.score == 100


def test_heading_lines_are_not_requirements():
    result = coverage([("REQUIREMENTS", NEAR), ("Python", NEAR)], [("Python", NEAR)])
    assert result.total == 1


def test_covered_evidence_comes_first():
    reqs = [("Knowledge of C#", CLOSE), ("Mentoring people", [0.9, 0.4])]
    result = coverage(reqs, [(CV_LANGUAGES, NEAR)])
    assert [e.covered for e in result.evidence] == [True, False]


def test_a_named_skill_does_not_cover_an_unrelated_line():
    req = (
        "Build integrations between Salesforce and Adyen's in-house middleware and "
        "back-office systems using REST, SOAP and event-driven messaging"
    )
    result = coverage([(req, FAR)], [("Built a REST API with FastAPI and PostgreSQL", NEAR)])
    assert result.covered == 0
    assert result.evidence[0].covered is False


def test_a_named_skill_covers_a_short_line_whatever_its_similarity():
    cv = [("Python, Celery, RabbitMQ, Git", NEAR)]
    assert coverage([("Run background jobs on Celery", FAR)], cv).covered == 1
    assert coverage([("Kafka event streaming", FAR)], cv).covered == 0


def test_a_similar_line_is_a_gap_when_the_cv_lacks_its_skills():
    cv = [("Python, SQL, FastAPI, Django, PostgreSQL, pytest, Docker", NEAR)]
    assert coverage([("Spring Boot and Hibernate", NEAR)], cv).covered == 0
    assert coverage([("Kubernetes deployments", NEAR)], cv).covered == 0
    # A shipment "state machine" is close to it, but it is a frontend skill.
    assert coverage([("State management and component testing", NEAR)], cv).covered == 0
    # One of the skills is there, so the similarity decides.
    assert coverage([("Docker and Kubernetes", NEAR)], cv).covered == 1
    # No known skill is named, so the similarity decides.
    assert coverage([("Clean, tested code", NEAR)], cv).covered == 1


def test_a_related_skill_keeps_a_similar_line_covered():
    cv = [("Designed PostgreSQL schemas", NEAR)]
    assert coverage([("Good knowledge of SQL", NEAR)], cv).covered == 1
    assert coverage([("Good knowledge of SQL", FAR)], cv).covered == 0
    react = [("Built the web app in React", NEAR)]
    assert coverage([("State management and component testing", NEAR)], react).covered == 1


def test_thresholds_follow_the_embedding_provider(monkeypatch):
    from app.config import settings
    from app.ranking import GEMINI_COVER_THRESHOLD, cover_threshold, skill_min_similarity

    monkeypatch.setattr(settings, "embedding_provider", "local")
    assert cover_threshold() == COVER_THRESHOLD
    assert skill_min_similarity() == 0.45
    monkeypatch.setattr(settings, "embedding_provider", "gemini")
    assert cover_threshold() == GEMINI_COVER_THRESHOLD == 0.835
    # Unrelated Gemini vectors already score about 0.80.
    assert skill_min_similarity() == 0.80


def test_lines_that_ask_for_nothing_are_not_requirements():
    for line in ("0-2 years of experience", "No minimum years of experience"):
        assert is_requirement(line) is False
    assert is_requirement("0-2 years of Python experience") is True


def test_lines_about_the_team_are_not_requirements():
    assert is_requirement("Join the team behind our patient scheduling product.") is False
    assert is_requirement("Build user interfaces for our design tools.") is False
    assert is_requirement("Improve our Django services") is True


def test_requirements_that_mention_the_company_still_count():
    for line in (
        "Strong communication skills to support our customers",
        "Willingness to travel to our customers in Europe",
        "Sehr gute Deutschkenntnisse für die Kommunikation mit unseren Kunden",
        "Affiniteit met onze sector",
        "No degree required, but experience with distributed systems is a must",
        "Keine Angst vor Verantwortung und erste Berufserfahrung",
        "You must be eligible to work in the EU",
        "We require fluent Dutch and English",
        "Wir erwarten ein abgeschlossenes Studium",
        "Je beheerst de Nederlandse taal",
        "Work experience in our industry is a plus",
        "Keine Berufserfahrung nötig, jedoch gute Deutschkenntnisse",
        "You already have experience with distributed systems",
    ):
        assert is_requirement(line) is True, line
