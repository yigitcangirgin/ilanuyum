"""What a visitor does on the site, in a real browser."""

import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.fakes import make_pdf

CV = "Builds REST APIs with Python and FastAPI\nShipment tracking service with PostgreSQL"
POSTING = "- Builds REST APIs with Python and FastAPI\n- Kafka event streaming platform"
VIEWS = ["matches", "applications", "cv", "analysis"]

pytestmark = pytest.mark.usefixtures("problems")


def register(page: Page) -> None:
    page.goto("/")
    form = page.locator("#register-form")
    form.get_by_label("Email").fill("visitor@example.com")
    form.get_by_label("Password").fill("a-long-password")
    form.get_by_role("button", name="Create account").click()
    # Filled in by the script, so the buttons work from here on.
    expect(page.locator("#user-email")).to_have_text("visitor@example.com")


def open_view(page: Page, name: str) -> None:
    page.get_by_label("Dashboard").get_by_role("link", name=name, exact=True).click()


def upload_cv(page: Page) -> None:
    open_view(page, "CV")
    page.get_by_label("Upload a PDF").set_input_files(
        {"name": "cv.pdf", "mimeType": "application/pdf", "buffer": make_pdf(CV)}
    )
    page.get_by_role("button", name="Upload CV").click()
    expect(page.locator("#cv-status")).to_contain_text("Ready")


def add_posting(page: Page, company: str = "Acme") -> None:
    open_view(page, "Applications")
    page.get_by_role("button", name="Add application").click()
    dialog = page.get_by_role("dialog", name="Add application")
    dialog.get_by_label("Company").fill(company)
    dialog.get_by_label("Position").fill("Backend Developer")
    dialog.get_by_label("Job description").fill(POSTING)
    dialog.get_by_role("button", name="Add application").click()
    expect(dialog).to_be_hidden()


def assert_accessible(page: Page) -> None:
    # Text caught halfway through a fade would be measured with the wrong contrast.
    page.evaluate("Promise.allSettled(document.getAnimations().map(a => a.finished)).then(() => 0)")
    violations = Axe().run(page).response["violations"]
    assert [(v["id"], [n["target"] for n in v["nodes"]]) for v in violations] == []


def assert_fits(page: Page) -> None:
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 0


def test_from_sign_up_to_analysis(page: Page) -> None:
    register(page)
    expect(page.locator("#ranking-message")).to_contain_text("Upload a CV first")
    upload_cv(page)
    add_posting(page)

    open_view(page, "Matches")
    match = page.locator(".rank-item")
    expect(match).to_contain_text("1 of 2 requirements covered")
    expect(match.locator(".hl")).to_have_text("Builds REST APIs with Python and FastAPI")
    expect(match.locator(".gap")).to_have_text("Kafka event streaming platform")

    match.get_by_role("link", name="Analyze with AI: Acme").click()
    page.get_by_role("button", name="Analyze", exact=True).click()
    expect(page.locator("#match-score")).to_have_text("72")
    expect(page.locator("#match-missing")).to_contain_text("Kubernetes")


def test_status_filter_and_delete(page: Page) -> None:
    register(page)
    add_posting(page)
    row = page.locator("#app-rows tr")
    row.get_by_role("combobox").select_option("interview")
    expect(page.locator("#stat-interview")).to_have_text("1")
    page.get_by_label("Show").select_option("offer")
    expect(page.get_by_text("No applications here yet.")).to_be_visible()
    page.get_by_label("Show").select_option("")

    page.on("dialog", lambda dialog: dialog.accept())
    row.get_by_role("button", name=re.compile("Delete")).click()
    expect(page.locator("#stat-total")).to_have_text("0")


def test_company_name_is_never_run_as_html(page: Page) -> None:
    register(page)
    add_posting(page, company="<img src=x onerror=alert(1)>")
    expect(page.locator("#app-rows")).to_contain_text("<img src=x onerror=alert(1)>")
    expect(page.locator("#app-rows img")).to_have_count(0)


def test_demo_opens_with_sample_data(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Try the demo").click()
    expect(page.locator("#user-email")).to_have_text("Demo account")
    expect(page.locator(".rank-item")).to_have_count(5)


def test_wrong_password_and_log_out(page: Page) -> None:
    register(page)
    page.get_by_role("button", name="Log out").click()
    form = page.locator("#login-form")
    form.get_by_label("Email").fill("visitor@example.com")
    form.get_by_label("Password").fill("not-the-password")
    form.get_by_role("button", name="Log in").click()
    expect(page.get_by_role("alert")).to_have_text("Incorrect email or password")
    page.goto("/app")
    expect(page.get_by_role("heading", level=1)).to_contain_text("Does your CV")


def test_dialog_works_with_the_keyboard(page: Page) -> None:
    register(page)
    open_view(page, "Applications")
    opener = page.get_by_role("button", name="Add application")
    opener.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_be_hidden()
    expect(opener).to_be_focused()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_pages_are_accessible(page: Page, scheme: str) -> None:
    page.emulate_media(color_scheme=scheme)
    page.goto("/")
    for summary in page.locator("summary").all():
        summary.click()
    assert_accessible(page)
    register(page)
    upload_cv(page)
    add_posting(page)
    for view in VIEWS:
        page.goto(f"/app#{view}")
        expect(page.locator(f"#view-{view}")).to_be_visible()
        assert_accessible(page)
    open_view(page, "Applications")
    page.get_by_role("button", name="Add application").click()
    assert_accessible(page)


@pytest.mark.parametrize("width", [320, 390, 768, 1440])
def test_nothing_overflows(page: Page, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 800})
    page.goto("/")
    assert_fits(page)
    register(page)
    add_posting(page, company="Averyveryverylongcompanynamewithoutanyspaces" * 2)
    for view in VIEWS:
        page.goto(f"/app#{view}")
        assert_fits(page)


def bar_widths(page: Page) -> list[float]:
    page.evaluate("Promise.allSettled(document.getAnimations().map((a) => a.finished))")
    return page.locator("#status-chart .status-bar span").evaluate_all(
        "(parts) => parts.map((part) => part.getBoundingClientRect().width)"
    )


def test_status_chart_follows_a_status_change(page: Page) -> None:
    register(page)
    add_posting(page)
    expect(page.locator("#stat-applied")).to_have_text("1")
    applied, interview, _, _ = bar_widths(page)
    assert applied > 100 and interview < 1

    page.locator("#app-rows tr").get_by_role("combobox").select_option("interview")
    expect(page.locator("#stat-interview")).to_have_text("1")
    applied, interview, _, _ = bar_widths(page)
    assert applied < 1 and interview > 100


def test_charts_end_on_their_real_values(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Try the demo").click()
    item = page.locator(".rank-item").last
    item.scroll_into_view_if_needed()
    expect(item).not_to_have_class(re.compile("waiting"))
    blocks = item.locator(".coverage span")
    covered = item.locator(".coverage .covered").count()
    share = round(100 * covered / blocks.count())
    expect(item.locator(".rank-score")).to_have_text(f"{share}%")


def test_charts_are_complete_without_motion(page: Page) -> None:
    page.emulate_media(reduced_motion="reduce")
    page.goto("/")
    page.get_by_role("button", name="Try the demo").click()
    expect(page.locator(".rank-item")).to_have_count(5)
    expect(page.locator(".waiting")).to_have_count(0)


def test_skill_chart_names_the_postings(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Try the demo").click()
    expect(page.locator(".rank-item")).to_have_count(5)
    open_view(page, "Applications")
    row = page.locator("#skill-stats").get_by_role("button", name="Java")
    expect(row).to_contain_text("not in your CV")
    row.focus()
    expect(row.locator(".tip")).to_have_text("Asked for by Ferro Systems")
    expect(row.locator(".tip")).to_be_visible()
