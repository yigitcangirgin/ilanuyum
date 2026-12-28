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
    form.get_by_label("Password", exact=True).fill("a-long-password")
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
    expect(page.get_by_text("No applications with this status.")).to_be_visible()
    page.get_by_label("Show").select_option("")

    row.get_by_role("button", name=re.compile("Delete")).click()
    question = page.get_by_role("dialog", name="Delete Acme?")
    question.get_by_role("button", name="Cancel").click()
    expect(row).to_have_count(1)
    row.get_by_role("button", name=re.compile("Delete")).click()
    question.get_by_role("button", name="Delete").click()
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
    page.get_by_role("tab", name="Log in").click()
    form = page.locator("#login-form")
    form.get_by_label("Email").fill("visitor@example.com")
    form.get_by_label("Password", exact=True).fill("not-the-password")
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
    skill = page.locator("#skill-stats li").filter(has_text="Java")
    row = skill.get_by_role("button")
    expect(row).to_contain_text("not in your CV")
    row.focus()
    expect(skill.locator(".tip")).to_have_text("Asked for by Ferro Systems")
    expect(skill.locator(".tip")).to_be_visible()
    page.keyboard.press("Escape")
    expect(skill.locator(".tip")).to_be_hidden()


def test_account_card_checks_the_fields(page: Page) -> None:
    page.goto("/")
    page.get_by_role("link", name="Log in").click()
    expect(page.locator("#login-form")).to_be_visible()
    expect(page.locator("#register-form")).to_be_hidden()

    page.get_by_role("tab", name="Log in").press("ArrowLeft")
    form = page.locator("#register-form")
    email = form.get_by_label("Email")
    email.fill("someone@")
    password = form.get_by_label("Password", exact=True)
    password.fill("short")
    expect(form.get_by_text("Enter a full address")).to_be_visible()
    form.get_by_role("button", name="Create account").click()
    expect(email).to_be_focused()
    expect(form.get_by_text("Use at least 8 characters.")).to_be_visible()

    form.get_by_role("button", name="Show password").click()
    expect(password).to_have_attribute("type", "text")
    password.fill("long enough")
    expect(password).to_have_attribute("aria-invalid", "false")


def test_theme_choice_is_kept(page: Page) -> None:
    page.emulate_media(color_scheme="light")
    page.goto("/")
    root = page.locator("html")
    toggle = page.get_by_role("button", name="Dark theme")
    expect(root).to_have_attribute("data-theme", "light")
    page.emulate_media(color_scheme="dark")
    expect(root).to_have_attribute("data-theme", "dark")

    toggle.click()
    expect(root).to_have_attribute("data-theme", "light")
    expect(toggle).to_have_attribute("aria-pressed", "false")
    page.reload()
    expect(root).to_have_attribute("data-theme", "light")


def test_upload_story_plays_and_stops(page: Page) -> None:
    page.goto("/")
    steps = page.locator(".trace-steps li")
    page.locator("#trace").scroll_into_view_if_needed()
    expect(steps.nth(1)).to_have_class("on")
    page.get_by_role("button", name="Pause").click()
    expect(page.get_by_role("button", name="Play", exact=True)).to_be_visible()

    page.get_by_role("button", name="The matches appear").click()
    expect(steps.nth(5)).to_have_class("on")
    expect(page.locator('[data-node="B"]')).to_have_class("on end")
    expect(page.locator('[data-node="Q"]')).not_to_have_class("on")


def test_every_requirement_is_shown(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Open the demo").click()
    item = page.locator(".rank-item").filter(has_text="Ferro Systems")
    expect(item.locator(".gaps")).to_be_hidden()
    item.get_by_role("button", name="Requirements of Ferro Systems").click()
    expect(item.locator(".gaps li")).to_have_count(5)


def test_an_application_can_be_edited(page: Page) -> None:
    register(page)
    add_posting(page)
    page.get_by_role("button", name=re.compile("Edit Acme")).click()
    dialog = page.get_by_role("dialog", name="Edit application")
    expect(dialog.get_by_label("Job description")).to_have_value(POSTING)
    dialog.get_by_label("Company").fill("Acme Europe")
    dialog.get_by_role("button", name="Save changes").click()
    expect(page.locator("#app-rows")).to_contain_text("Acme Europe")
    expect(page.locator("#app-rows tr")).to_have_count(1)


def test_a_double_click_saves_once(page: Page) -> None:
    register(page)
    open_view(page, "Applications")
    page.get_by_role("button", name="Add application").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Company").fill("Acme")
    dialog.get_by_label("Position").fill("Developer")
    dialog.get_by_role("button", name="Add application").dblclick()
    expect(dialog).to_be_hidden()
    expect(page.locator("#stat-total")).to_have_text("1")


def test_a_failed_change_is_not_shown_as_saved(page: Page, problems: list[str]) -> None:
    register(page)
    add_posting(page)
    status = page.locator("#app-rows tr").get_by_role("combobox")
    page.route("**/applications/*", lambda route: route.abort())
    status.select_option("offer")
    expect(page.locator("#toast")).to_contain_text("The server cannot be reached")
    expect(status).to_have_value("applied")
    problems.clear()  # the browser logs the request this test aborts

    page.unroute("**/applications/*")
    status.select_option("offer")
    expect(page.locator("#stat-offer")).to_have_text("1")
    expect(status).to_be_focused()


def test_an_ended_session_is_explained(page: Page) -> None:
    register(page)
    page.evaluate("localStorage.setItem('ilanuyum_token', 'expired')")
    page.reload()
    expect(page.locator("#login-form")).to_be_visible()
    expect(page.locator("#login-notice")).to_contain_text("your session ended")


def test_closing_a_message_returns_the_focus(page: Page) -> None:
    register(page)
    add_posting(page)
    expect(page.locator("#toast")).to_contain_text("Acme was added.")
    page.get_by_role("button", name="Close message").click()
    expect(page.locator("#toast-message")).to_be_empty()
    assert page.evaluate("document.activeElement !== document.body")
