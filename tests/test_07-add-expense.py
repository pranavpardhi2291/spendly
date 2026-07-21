"""
Tests for Step 7: the Add Expense feature (GET/POST /expenses/add).

Spec: .claude/specs/07-add-expense.md

These tests are written strictly against the spec's stated behavior (routes,
validation rules, and Definition of Done), not against the implementation.
Where the exact wording/markup of an error message isn't pinned down by the
spec, assertions use a generic detector (any element whose class attribute
contains "error", mirroring the approach already used for filter tests in
tests/test_06-date-filter-profile.py) rather than a hardcoded string.

Field-name note: the spec states the DB columns backing this feature are
`amount`, `category`, `date`, `description`, and requires the form to expose
"amount, category (select) ... date, and description fields". Tests submit
form data using those same field names, since they are the natural HTML
contract implied by the spec's own column list -- this is not a derivation
from route/validation logic.
"""
import re
import uuid
from datetime import date, timedelta

from database.db import get_db, CATEGORIES


# --------------------------------------------------------------------- #
# Helpers                                                                #
# --------------------------------------------------------------------- #

def _unique_email():
    return f"user_{uuid.uuid4().hex}@example.com"


def register_and_login(client, name="Add Expense Tester"):
    """Registers a brand-new, isolated user and logs them in.

    Returns (client, user_id). A fresh user per test keeps each test's
    expense data isolated even though the suite shares one real SQLite
    file across tests (see conftest.py).
    """
    email = _unique_email()
    password = "testpass123"

    resp = client.post(
        "/register",
        data={"name": name, "email": email, "password": password},
        follow_redirects=True,
    )
    assert resp.status_code == 200, "Registration with a fresh email should succeed"
    assert resp.request.path == "/login", (
        "Registration should redirect to /login on success; landing "
        "elsewhere suggests the registration attempt actually failed"
    )

    resp = client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )
    assert resp.status_code == 200, "Login with just-registered credentials should succeed"
    assert resp.request.path == "/profile", (
        "Login should redirect to /profile on success; landing elsewhere "
        "suggests the login attempt actually failed"
    )

    conn = get_db()
    row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()
    assert row is not None, "The newly registered user should exist in the database"

    return client, row["id"]


def count_expenses_for_user(user_id):
    conn = get_db()
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM expenses WHERE user_id = ?", (user_id,)
    ).fetchone()
    conn.close()
    return row["n"]


def get_expenses_for_user(user_id):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM expenses WHERE user_id = ? ORDER BY id DESC", (user_id,)
    ).fetchall()
    conn.close()
    return rows


def valid_expense_form(**overrides):
    form = {
        "amount": "25.50",
        "category": CATEGORIES[0],
        "date": date.today().isoformat(),
        "description": "Test expense",
    }
    form.update(overrides)
    return form


ERROR_RE = re.compile(r'class="[^"]*error[^"]*"[^>]*>\s*([^<]+?)\s*<', re.IGNORECASE)


def extract_error_message(page_html):
    """Generic 'was an error shown' detector: looks for any element whose
    class attribute contains the substring 'error', without assuming a
    specific literal class name (mirrors the generic-marker approach used
    for the date-filter tests)."""
    match = ERROR_RE.search(page_html)
    return match.group(1).strip() if match else None


def stat_value(page_html, label):
    """Extracts a profile stat's displayed value by its label, per the
    profile-stat-label / profile-stat-value markup pairing established by
    the profile page (Step 5/6 tests already rely on similar structural
    assumptions)."""
    match = re.search(
        r'class="profile-stat-label">' + re.escape(label) +
        r'</span>\s*<span class="profile-stat-value">([^<]*)</span>',
        page_html,
    )
    assert match, f"Expected to find a stat labeled {label!r} on the profile page"
    return match.group(1).strip()


def form_is_rendered(page_html):
    """Confirms the add-expense form (not some other page) was rendered."""
    return (
        'name="amount"' in page_html
        and 'name="category"' in page_html
        and 'name="date"' in page_html
        and 'name="description"' in page_html
    )


# --------------------------------------------------------------------- #
# Auth guard                                                             #
# --------------------------------------------------------------------- #

class TestAuthGuard:
    def test_get_add_expense_redirects_to_login_when_logged_out(self, client):
        response = client.get("/expenses/add")
        assert response.status_code == 302, (
            "Unauthenticated GET /expenses/add must redirect rather than return data"
        )
        assert "/login" in response.headers.get("Location", ""), (
            "Unauthenticated GET /expenses/add should redirect to the login page"
        )

    def test_post_add_expense_redirects_to_login_when_logged_out(self, client):
        response = client.post("/expenses/add", data=valid_expense_form())
        assert response.status_code == 302, (
            "Unauthenticated POST /expenses/add must redirect rather than process the form"
        )
        assert "/login" in response.headers.get("Location", ""), (
            "Unauthenticated POST /expenses/add should redirect to the login page"
        )


# --------------------------------------------------------------------- #
# GET renders the form                                                   #
# --------------------------------------------------------------------- #

class TestGetForm:
    def test_get_add_expense_renders_all_required_fields_when_logged_in(self, client):
        client, user_id = register_and_login(client)
        response = client.get("/expenses/add")
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert form_is_rendered(page), (
            "The add-expense form must expose amount, category, date, and "
            "description fields"
        )

    def test_get_add_expense_category_select_includes_all_known_categories(self, client):
        client, user_id = register_and_login(client)
        page = client.get("/expenses/add").get_data(as_text=True)

        select_match = re.search(
            r'<select[^>]*name="category"[^>]*>(.*?)</select>', page, re.DOTALL
        )
        assert select_match, "Expected a <select name=\"category\"> element on the form"
        options_html = select_match.group(1)
        option_values = re.findall(r'<option[^>]*value="([^"]*)"', options_html)

        for cat in CATEGORIES:
            assert cat in option_values, (
                f"Category {cat!r} from database.db's CATEGORIES list should "
                f"appear as an option in the category dropdown"
            )


# --------------------------------------------------------------------- #
# POST happy path                                                        #
# --------------------------------------------------------------------- #

class TestPostHappyPath:
    def test_valid_submission_redirects_to_profile(self, client):
        client, user_id = register_and_login(client)
        response = client.post("/expenses/add", data=valid_expense_form())

        assert response.status_code == 302, (
            "A valid expense submission should redirect (not re-render the form)"
        )
        assert "/profile" in response.headers.get("Location", ""), (
            "A valid expense submission should redirect to /profile"
        )

    def test_valid_submission_inserts_a_row_for_the_current_user(self, client):
        client, user_id = register_and_login(client)
        marker = f"marker-{uuid.uuid4().hex[:8]}"

        before = count_expenses_for_user(user_id)
        client.post(
            "/expenses/add",
            data=valid_expense_form(amount="42.75", category=CATEGORIES[1], description=marker),
        )
        after = count_expenses_for_user(user_id)

        assert after == before + 1, "A valid submission should insert exactly one new row"

        rows = get_expenses_for_user(user_id)
        newest = rows[0]
        assert newest["user_id"] == user_id
        assert abs(newest["amount"] - 42.75) < 0.001
        assert newest["category"] == CATEGORIES[1]
        assert newest["description"] == marker

    def test_new_expense_appears_in_profile_transaction_list(self, client):
        client, user_id = register_and_login(client)
        marker = f"txn-{uuid.uuid4().hex[:8]}"

        client.post(
            "/expenses/add",
            data=valid_expense_form(amount="10.00", description=marker),
            follow_redirects=True,
        )
        page = client.get("/profile").get_data(as_text=True)

        assert marker in page, (
            "A newly-added expense's description should appear in the "
            "profile page's transaction list"
        )

    def test_new_expense_updates_total_spent_and_transactions_stats(self, client):
        client, user_id = register_and_login(client)

        before_page = client.get("/profile").get_data(as_text=True)
        before_count = stat_value(before_page, "Transactions")

        client.post("/expenses/add", data=valid_expense_form(amount="33.00"))

        after_page = client.get("/profile").get_data(as_text=True)
        after_count = stat_value(after_page, "Transactions")

        assert int(after_count) == int(before_count) + 1, (
            "The 'Transactions' stat should increment by 1 after adding an expense"
        )
        assert "33.00" in stat_value(after_page, "Total Spent") or "33" in stat_value(
            after_page, "Total Spent"
        ), "The 'Total Spent' stat should reflect the newly added amount"

    def test_description_is_optional_and_submission_still_succeeds(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        data = valid_expense_form()
        data.pop("description")
        response = client.post("/expenses/add", data=data)

        assert response.status_code == 302, (
            "Omitting the optional description field should not block a valid submission"
        )
        assert "/profile" in response.headers.get("Location", "")
        assert count_expenses_for_user(user_id) == before + 1, (
            "A row should still be inserted when description is omitted"
        )

    def test_empty_description_string_also_succeeds(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(description=""))

        assert response.status_code == 302
        assert count_expenses_for_user(user_id) == before + 1, (
            "An empty (but present) description should still succeed, since it's optional"
        )


# --------------------------------------------------------------------- #
# Validation: amount                                                     #
# --------------------------------------------------------------------- #

class TestAmountValidation:
    def test_missing_amount_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        data = valid_expense_form()
        data.pop("amount")
        response = client.post("/expenses/add", data=data)
        page = response.get_data(as_text=True)

        assert response.status_code == 200, "Invalid input should re-render the form, not redirect"
        assert form_is_rendered(page)
        assert extract_error_message(page), "An error message should be shown for a missing amount"
        assert count_expenses_for_user(user_id) == before, "No row should be inserted"

    def test_empty_string_amount_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(amount=""))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for an empty amount"
        assert count_expenses_for_user(user_id) == before

    def test_zero_amount_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(amount="0"))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for a zero amount"
        assert count_expenses_for_user(user_id) == before

    def test_negative_amount_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(amount="-15.00"))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for a negative amount"
        assert count_expenses_for_user(user_id) == before

    def test_non_numeric_amount_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(amount="not-a-number"))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for a non-numeric amount"
        assert count_expenses_for_user(user_id) == before


# --------------------------------------------------------------------- #
# Validation: category                                                   #
# --------------------------------------------------------------------- #

class TestCategoryValidation:
    def test_missing_category_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        data = valid_expense_form()
        data.pop("category")
        response = client.post("/expenses/add", data=data)
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for a missing category"
        assert count_expenses_for_user(user_id) == before

    def test_empty_string_category_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(category=""))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for an empty category"
        assert count_expenses_for_user(user_id) == before

    def test_invalid_category_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post(
            "/expenses/add", data=valid_expense_form(category="NotARealCategory")
        )
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for an unknown category"
        assert count_expenses_for_user(user_id) == before


# --------------------------------------------------------------------- #
# Validation: date                                                       #
# --------------------------------------------------------------------- #

class TestDateValidation:
    def test_missing_date_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        data = valid_expense_form()
        data.pop("date")
        response = client.post("/expenses/add", data=data)
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for a missing date"
        assert count_expenses_for_user(user_id) == before

    def test_empty_string_date_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(date=""))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for an empty date"
        assert count_expenses_for_user(user_id) == before

    def test_malformed_date_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(date="not-a-date"))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), "An error message should be shown for a malformed date"
        assert count_expenses_for_user(user_id) == before

    def test_wrong_format_date_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        # DD/MM/YYYY instead of the required YYYY-MM-DD
        response = client.post("/expenses/add", data=valid_expense_form(date="21/07/2026"))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), (
            "An error message should be shown for a date not in YYYY-MM-DD format"
        )
        assert count_expenses_for_user(user_id) == before

    def test_impossible_calendar_date_rerenders_form_with_error_and_does_not_insert(self, client):
        client, user_id = register_and_login(client)
        before = count_expenses_for_user(user_id)

        response = client.post("/expenses/add", data=valid_expense_form(date="2026-02-30"))
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert extract_error_message(page), (
            "An error message should be shown for a calendar-invalid date like Feb 30"
        )
        assert count_expenses_for_user(user_id) == before


# --------------------------------------------------------------------- #
# Security: never trust a user id supplied by the form                   #
# --------------------------------------------------------------------- #

class TestUserIdTamperGuard:
    def test_tampered_user_id_in_form_is_ignored_expense_belongs_to_session_user(self, client):
        # Victim account, created first so it has a real, guessable id.
        victim_client = client.application.test_client()
        _, victim_id = register_and_login(victim_client, name="Victim")

        # Attacker logs in as themselves, then tries to attribute the new
        # expense to the victim by tampering with a `user_id` form field.
        client, attacker_id = register_and_login(client, name="Attacker")
        assert attacker_id != victim_id

        marker = f"tamper-{uuid.uuid4().hex[:8]}"
        victim_before = count_expenses_for_user(victim_id)
        attacker_before = count_expenses_for_user(attacker_id)

        response = client.post(
            "/expenses/add",
            data=valid_expense_form(user_id=victim_id, description=marker),
        )

        assert count_expenses_for_user(victim_id) == victim_before, (
            "A tampered user_id in the POST body must never cause an expense "
            "to be attributed to another user"
        )
        assert count_expenses_for_user(attacker_id) == attacker_before + 1, (
            "The expense must be attributed to the logged-in session user "
            "regardless of what user_id was submitted in the form"
        )

        attacker_rows = get_expenses_for_user(attacker_id)
        assert attacker_rows[0]["description"] == marker
        assert attacker_rows[0]["user_id"] == attacker_id

        # The redirect must succeed as normal -- tampering shouldn't error out.
        assert response.status_code == 302
        assert "/profile" in response.headers.get("Location", "")
