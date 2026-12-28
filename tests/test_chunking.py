from app.chunking import split_into_chunks


def test_bullets_become_chunks():
    text = (
        "- Python ile REST API geliştirmek\n"
        "* PostgreSQL veritabanı tasarlamak\n"
        "• Docker ile servisleri yayınlamak\n"
    )
    assert split_into_chunks(text) == [
        "Python ile REST API geliştirmek",
        "PostgreSQL veritabanı tasarlamak",
        "Docker ile servisleri yayınlamak",
    ]


def test_numbered_and_dot_bullets_are_stripped():
    text = "1. Write clean Python code\n2) Review pull requests daily\n· Mentor junior developers"
    assert split_into_chunks(text) == [
        "Write clean Python code",
        "Review pull requests daily",
        "Mentor junior developers",
    ]


def test_long_paragraph_is_split_into_sentences():
    sentences = [
        "We build backend services for a large logistics platform.",
        "You will design and own the matching engine end to end!",
        "Do you enjoy working with a small and friendly engineering team?",
        "Join us and help shape the product roadmap for the coming year.",
        "We offer a flexible schedule and a modern remote setup for everyone.",
    ]
    text = " ".join(sentences)
    assert len(text) > 300
    assert split_into_chunks(text) == sentences


def test_short_and_duplicate_lines_are_dropped():
    text = (
        "Gereksinimler:\n"
        "\n"
        "- Python ile REST API geliştirmek\n"
        "- Python ile REST API geliştirmek\n"
        "- SQL bilgisi\n"
    )
    assert split_into_chunks(text) == ["Python ile REST API geliştirmek"]


def test_chunks_never_exceed_500_chars():
    text = " ".join(f"word{i}" for i in range(300))
    chunks = split_into_chunks(text)
    assert len(chunks) > 1
    assert all(len(c) <= 500 for c in chunks)
    assert " ".join(chunks).split() == text.split()


def test_turkish_text_keeps_characters():
    text = "İş tanımı: Python ve PostgreSQL ile REST API geliştirmek"
    assert split_into_chunks(text) == [text]


def test_chunks_keep_document_order():
    text = "- Third item comes last here\n- First item comes first\n"
    assert split_into_chunks(text) == ["Third item comes last here", "First item comes first"]


def test_empty_text_has_no_chunks():
    assert split_into_chunks("") == []
    assert split_into_chunks("  \n \n") == []


def test_inline_separators_keep_the_line():
    assert split_into_chunks("Python · SQL · Docker · AWS") == ["Python · SQL · Docker · AWS"]


def test_section_headings_are_not_chunks():
    text = (
        "TECHNICAL SKILLS\n"
        "Languages: Python, SQL, C#, JavaScript (basic), HTML/CSS\n"
        "What you will bring:\n"
        "SQL, AWS, GCP, CI/CD PIPELINES\n"
    )
    assert split_into_chunks(text) == [
        "Languages: Python, SQL, C#, JavaScript (basic), HTML/CSS",
        "SQL, AWS, GCP, CI/CD PIPELINES",
    ]


def test_sentences_wrapped_by_a_pdf_are_joined():
    text = (
        "Python, SQL, FastAPI, Django, SQLAlchemy, Alembic, PostgreSQL,\n"
        "Docker Compose, GitHub Actions\n"
        "Parcel Tracker: FastAPI service with JWT auth, a shipment state\n"
        "machine and an event history table; tested with pytest.\n"
        "Task Board: Django app with permissions\n"
    )
    assert split_into_chunks(text, from_pdf=True) == [
        "Python, SQL, FastAPI, Django, SQLAlchemy, Alembic, PostgreSQL, "
        "Docker Compose, GitHub Actions",
        "Parcel Tracker: FastAPI service with JWT auth, a shipment state "
        "machine and an event history table; tested with pytest.",
        "Task Board: Django app with permissions",
    ]


def test_separate_lines_are_not_joined():
    text = (
        "python and django in production\n"
        "docker and linux in production\n"
        "- A bullet that is long enough to have been wrapped here\n"
        "- another bullet that starts in lower case\n"
    )
    assert len(split_into_chunks(text, from_pdf=True)) == 4


def test_pasted_postings_keep_one_requirement_per_line():
    lines = [
        "abgeschlossenes Studium der Informatik oder eine vergleichbare Ausbildung",
        "sehr gute Deutschkenntnisse in Wort und Schrift sowie gutes Englisch",
        "Experience with relational databases, data modelling and code review,",
        "Good written English and Dutch",
    ]
    assert split_into_chunks("\n".join(lines)) == lines


def test_a_heading_is_not_joined_to_the_line_before_it():
    text = "Built a parcel tracking service with FastAPI, PostgreSQL, Docker,\nWORK EXPERIENCE\n"
    assert len(split_into_chunks(text, from_pdf=True)) == 1
    assert "EXPERIENCE" not in split_into_chunks(text, from_pdf=True)[0]
