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
