"""
Tests for Step 6: the date-range filter on GET /profile.

Spec: .claude/specs/06-date-filter-profile.md

These tests are written strictly against the spec's stated behavior, not
against the implementation. Where the spec text is genuinely ambiguous
(see notes below), the tests are written to be robust to any reasonable
interpretation rather than encoding one specific implementation choice.

Ambiguity note: the spec says "Last 3 Months" / "Last 6 Months" are a
"window ending today" but never states whether that window is measured in
exact days (e.g. 90/180 days) or calendar months (e.g. first-of-month,
2/5 months back). To stay implementation-agnostic, test data is placed far
enough inside/outside each window (40 / 140 / 220 days ago) that the
expected inclusion/exclusion holds true under either interpretation.

Testing strategy for HTML assertions: since the exact markup of the filter
bar (CSS class names, layout) is a template/CSS concern not pinned down by
the spec beyond "visually highlighted" / "active state", assertions look
for a generic "active" marker in the nearest `class="..."` attribute
preceding a preset's link text, rather than a specific literal class name.
Similarly, currency assertions look for the amount following a "₹"
character rather than assuming a specific number-formatting style (comma
grouping etc.), since the spec only requires the ₹ symbol to be present.
"""
import html as html_lib
import re
import uuid
from datetime import date, timedelta

from database.db import get_db


# --------------------------------------------------------------------- #
# Helpers                                                                #
# --------------------------------------------------------------------- #

def _unique_email():
    return f"user_{uuid.uuid4().hex}@example.com"


def register_and_login(client):
    """Registers a brand-new, isolated user and logs them in.

    Returns (client, user_id). Using a fresh user per test keeps each
    test's expense data isolated even though the suite shares one real
    SQLite file across tests (see conftest.py).
    """
    email = _unique_email()
    password = "testpass123"

    resp = client.post(
        "/register",
        data={"name": "Filter Tester", "email": email, "password": password},
        follow_redirects=True,
    )
    assert resp.status_code == 200, "Registration with a fresh email should succeed"
    # A failed registration re-renders register.html (also a 200), so also
    # confirm we actually landed on /login rather than staying on /register.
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
    # A failed login re-renders login.html (also a 200), so also confirm we
    # actually landed on /profile rather than staying on the login page.
    assert resp.request.path == "/profile", (
        "Login should redirect to /profile on success; landing elsewhere "
        "suggests the login attempt actually failed"
    )

    conn = get_db()
    row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()
    assert row is not None, "The newly registered user should exist in the database"

    return client, row["id"]


def insert_expense(user_id, amount, category, expense_date, description):
    """Directly inserts an expense row for a user with a specific date.

    Uses a parameterized query (per project rules) so we can fully control
    dates for deterministic filter testing without depending on seed_db()'s
    fixed "current month" demo data.
    """
    date_str = expense_date.isoformat() if hasattr(expense_date, "isoformat") else expense_date
    conn = get_db()
    conn.execute(
        "INSERT INTO expenses (user_id, amount, category, date, description) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, category, date_str, description),
    )
    conn.commit()
    conn.close()


CURRENCY_RE = re.compile(r"₹\s*([\d][\d,]*\.\d{2})")  # ₹ == "₹"


def extract_currency_amounts(page_html):
    return [float(m.replace(",", "")) for m in CURRENCY_RE.findall(page_html)]


def assert_amount_present(page_html, expected, msg=""):
    amounts = extract_currency_amounts(page_html)
    assert any(abs(a - expected) < 0.005 for a in amounts), (
        f"{msg} Expected an amount ~{expected:.2f} preceded by the rupee symbol; "
        f"found amounts on page: {amounts}"
    )


def _anchor_window(page_html, label, before=400):
    """Returns the chunk of HTML immediately preceding a link's visible
    text, on the assumption (true of any reasonable <a> markup) that the
    href/class attributes for that link appear in its own opening tag,
    shortly before the text node."""
    idx = page_html.find(label)
    assert idx != -1, f"Expected to find preset/link text {label!r} on the profile page"
    start = max(0, idx - before)
    return page_html[start:idx]


def find_preset_href(page_html, label):
    """Finds the href of the link whose visible text is `label`."""
    window = _anchor_window(page_html, label)
    hrefs = re.findall(r'href="([^"]*)"', window)
    assert hrefs, f"Expected an <a href=...> immediately before the {label!r} preset label"
    return html_lib.unescape(hrefs[-1])


def preset_is_active(page_html, label):
    """Generic 'is this preset visually marked active' check: looks for the
    word 'active' inside the class attribute closest to the label's text,
    without assuming any specific class name."""
    window = _anchor_window(page_html, label)
    class_matches = re.findall(r'class="([^"]*)"', window)
    assert class_matches, f"Expected a class attribute near the {label!r} preset label"
    return "active" in class_matches[-1].lower()


TODAY = date.today()


# --------------------------------------------------------------------- #
# Auth guard                                                             #
# --------------------------------------------------------------------- #

class TestAuthGuard:
    def test_profile_requires_login_redirects(self, client):
        response = client.get("/profile")
        assert response.status_code == 302, (
            "Unauthenticated GET /profile must redirect rather than return data"
        )
        assert "/login" in response.headers.get("Location", ""), (
            "Unauthenticated GET /profile should redirect to the login page"
        )

    def test_profile_with_filter_params_still_requires_login(self, client):
        response = client.get(
            "/profile", query_string={"date_from": "2026-01-01", "date_to": "2026-01-31"}
        )
        assert response.status_code == 302, (
            "The auth guard must apply even when date filter query params are present"
        )


# --------------------------------------------------------------------- #
# No filter -> same as Step 5 (unfiltered)                               #
# --------------------------------------------------------------------- #

class TestUnfilteredDefault:
    def test_no_query_params_shows_all_expenses_regardless_of_age(self, client):
        client, user_id = register_and_login(client)
        marker_recent = f"recent-{uuid.uuid4().hex[:8]}"
        marker_old = f"old-{uuid.uuid4().hex[:8]}"
        insert_expense(user_id, 100.00, "Food", TODAY, marker_recent)
        insert_expense(user_id, 50.00, "Transport", TODAY - timedelta(days=400), marker_old)

        response = client.get("/profile")
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert marker_recent in page, "Recent expense should show with no filter applied"
        assert marker_old in page, "A very old expense should still show with no filter applied"
        assert_amount_present(
            page, 150.00, "With no filter, total spent should sum ALL of the user's expenses."
        )

    def test_no_query_params_active_preset_is_all_time(self, client):
        client, user_id = register_and_login(client)
        insert_expense(user_id, 10.00, "Food", TODAY, "baseline")

        page = client.get("/profile").get_data(as_text=True)
        assert preset_is_active(page, "All Time"), (
            "With no query params at all, 'All Time' should be the active preset"
        )


# --------------------------------------------------------------------- #
# Preset filters                                                         #
# --------------------------------------------------------------------- #

class TestPresetFilters:
    def test_this_month_includes_today_excludes_last_month(self, client):
        client, user_id = register_and_login(client)
        first_of_month = TODAY.replace(day=1)
        last_day_prev_month = first_of_month - timedelta(days=1)

        marker_this_month = f"thismonth-{uuid.uuid4().hex[:8]}"
        marker_prev_month = f"prevmonth-{uuid.uuid4().hex[:8]}"
        insert_expense(user_id, 20.00, "Food", TODAY, marker_this_month)
        insert_expense(user_id, 999.00, "Bills", last_day_prev_month, marker_prev_month)

        page = client.get("/profile").get_data(as_text=True)
        href = find_preset_href(page, "This Month")

        filtered = client.get(href)
        filtered_page = filtered.get_data(as_text=True)

        assert filtered.status_code == 200
        assert marker_this_month in filtered_page, "Today's expense belongs in the current calendar month"
        assert marker_prev_month not in filtered_page, "Last month's expense must be excluded from 'This Month'"
        assert preset_is_active(filtered_page, "This Month"), (
            "'This Month' should be visually marked active once applied"
        )

    def test_last_3_months_includes_recent_excludes_far_older(self, client):
        client, user_id = register_and_login(client)
        marker_in = f"in3-{uuid.uuid4().hex[:8]}"
        marker_out = f"out3-{uuid.uuid4().hex[:8]}"
        # ~1.3 months ago: inside any reasonable "last 3 months" window.
        insert_expense(user_id, 15.00, "Food", TODAY - timedelta(days=40), marker_in)
        # ~7.3 months ago: outside any reasonable "last 3 months" window.
        insert_expense(user_id, 15.00, "Food", TODAY - timedelta(days=220), marker_out)

        page = client.get("/profile").get_data(as_text=True)
        href = find_preset_href(page, "Last 3 Months")
        filtered = client.get(href)
        filtered_page = filtered.get_data(as_text=True)

        assert filtered.status_code == 200
        assert marker_in in filtered_page, "An expense ~40 days old should be inside 'Last 3 Months'"
        assert marker_out not in filtered_page, "An expense ~220 days old must be outside 'Last 3 Months'"
        assert preset_is_active(filtered_page, "Last 3 Months")

    def test_last_6_months_includes_mid_range_excludes_far_older(self, client):
        client, user_id = register_and_login(client)
        marker_in = f"in6-{uuid.uuid4().hex[:8]}"
        marker_out = f"out6-{uuid.uuid4().hex[:8]}"
        # ~4.6 months ago: inside any reasonable "last 6 months" window.
        insert_expense(user_id, 15.00, "Food", TODAY - timedelta(days=140), marker_in)
        # ~7.3 months ago: outside any reasonable "last 6 months" window.
        insert_expense(user_id, 15.00, "Food", TODAY - timedelta(days=220), marker_out)

        page = client.get("/profile").get_data(as_text=True)
        href = find_preset_href(page, "Last 6 Months")
        filtered = client.get(href)
        filtered_page = filtered.get_data(as_text=True)

        assert filtered.status_code == 200
        assert marker_in in filtered_page, "An expense ~140 days old should be inside 'Last 6 Months'"
        assert marker_out not in filtered_page, "An expense ~220 days old must be outside 'Last 6 Months'"
        assert preset_is_active(filtered_page, "Last 6 Months")

    def test_all_time_link_has_no_query_params_even_while_filtered(self, client):
        client, user_id = register_and_login(client)
        marker_recent = f"allrecent-{uuid.uuid4().hex[:8]}"
        marker_old = f"allold-{uuid.uuid4().hex[:8]}"
        insert_expense(user_id, 10.00, "Food", TODAY, marker_recent)
        insert_expense(user_id, 10.00, "Food", TODAY - timedelta(days=400), marker_old)

        # Render the page while a real filter is active, and confirm the
        # "All Time" link still points at a clean, param-free /profile URL.
        filtered_response = client.get(
            "/profile", query_string={"date_from": TODAY.isoformat(), "date_to": TODAY.isoformat()}
        )
        page = filtered_response.get_data(as_text=True)
        href = find_preset_href(page, "All Time")

        assert "date_from" not in href and "date_to" not in href, (
            "'All Time' must link to a clean /profile URL with no filter query params"
        )

        cleared = client.get(href)
        cleared_page = cleared.get_data(as_text=True)
        assert cleared.status_code == 200
        assert marker_recent in cleared_page
        assert marker_old in cleared_page, "'All Time' must remove any active filter and show everything again"
        assert preset_is_active(cleared_page, "All Time")


# --------------------------------------------------------------------- #
# Custom date range                                                      #
# --------------------------------------------------------------------- #

class TestCustomRange:
    def test_custom_range_includes_only_expenses_within_bounds(self, client):
        client, user_id = register_and_login(client)
        date_from = TODAY - timedelta(days=30)
        date_to = TODAY - timedelta(days=20)

        marker_in = f"custin-{uuid.uuid4().hex[:8]}"
        marker_before = f"custbefore-{uuid.uuid4().hex[:8]}"
        marker_after = f"custafter-{uuid.uuid4().hex[:8]}"

        insert_expense(user_id, 42.00, "Food", TODAY - timedelta(days=25), marker_in)
        insert_expense(user_id, 999.00, "Bills", TODAY - timedelta(days=60), marker_before)
        insert_expense(user_id, 999.00, "Bills", TODAY - timedelta(days=5), marker_after)

        response = client.get(
            "/profile",
            query_string={"date_from": date_from.isoformat(), "date_to": date_to.isoformat()},
        )
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert marker_in in page, "The expense inside the custom range should appear"
        assert marker_before not in page, "An expense before the custom range must be excluded"
        assert marker_after not in page, "An expense after the custom range must be excluded"
        assert_amount_present(
            page, 42.00, "The custom range's total spent should only include the in-range expense."
        )

    def test_custom_range_bounds_are_inclusive(self, client):
        client, user_id = register_and_login(client)
        date_from = TODAY - timedelta(days=10)
        date_to = TODAY - timedelta(days=5)

        marker_on_from = f"onfrom-{uuid.uuid4().hex[:8]}"
        marker_on_to = f"onto-{uuid.uuid4().hex[:8]}"
        marker_just_before = f"justbefore-{uuid.uuid4().hex[:8]}"
        marker_just_after = f"justafter-{uuid.uuid4().hex[:8]}"

        insert_expense(user_id, 11.00, "Food", date_from, marker_on_from)
        insert_expense(user_id, 12.00, "Food", date_to, marker_on_to)
        insert_expense(user_id, 999.00, "Bills", date_from - timedelta(days=1), marker_just_before)
        insert_expense(user_id, 999.00, "Bills", date_to + timedelta(days=1), marker_just_after)

        page = client.get(
            "/profile",
            query_string={"date_from": date_from.isoformat(), "date_to": date_to.isoformat()},
        ).get_data(as_text=True)

        assert marker_on_from in page, "date_from is documented as an inclusive lower bound"
        assert marker_on_to in page, "date_to is documented as an inclusive upper bound"
        assert marker_just_before not in page, "A day before date_from must be excluded"
        assert marker_just_after not in page, "A day after date_to must be excluded"

    def test_custom_range_is_echoed_back_in_the_filter_form(self, client):
        client, user_id = register_and_login(client)
        date_from = TODAY - timedelta(days=10)
        date_to = TODAY - timedelta(days=5)
        insert_expense(user_id, 5.00, "Food", TODAY - timedelta(days=7), "irrelevant-marker")

        page = client.get(
            "/profile",
            query_string={"date_from": date_from.isoformat(), "date_to": date_to.isoformat()},
        ).get_data(as_text=True)

        assert f'value="{date_from.isoformat()}"' in page, (
            "The custom range's From field should echo the applied date_from"
        )
        assert f'value="{date_to.isoformat()}"' in page, (
            "The custom range's To field should echo the applied date_to"
        )


# --------------------------------------------------------------------- #
# Validation / graceful fallback                                         #
# --------------------------------------------------------------------- #

class TestValidationFallback:
    def test_date_from_after_date_to_flashes_error_and_falls_back_to_unfiltered(self, client):
        client, user_id = register_and_login(client)
        marker_old = f"invrange-{uuid.uuid4().hex[:8]}"
        insert_expense(user_id, 10.00, "Food", TODAY - timedelta(days=400), marker_old)

        response = client.get(
            "/profile",
            query_string={
                "date_from": TODAY.isoformat(),
                "date_to": (TODAY - timedelta(days=1)).isoformat(),
            },
        )
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert "Start date must be before end date." in page, (
            "Spec requires this exact flash message when date_from > date_to"
        )
        assert marker_old in page, (
            "An invalid range must fall back to the unfiltered view, so old expenses still show"
        )

    def test_malformed_date_from_falls_back_to_unfiltered_without_crashing(self, client):
        client, user_id = register_and_login(client)
        marker_old = f"malformed-{uuid.uuid4().hex[:8]}"
        insert_expense(user_id, 10.00, "Food", TODAY - timedelta(days=400), marker_old)

        response = client.get(
            "/profile",
            query_string={"date_from": "not-a-date", "date_to": TODAY.isoformat()},
        )

        assert response.status_code == 200, "A malformed date_from must not crash the app"
        assert marker_old in response.get_data(as_text=True), (
            "A malformed date_from should fall back to unfiltered, so old expenses still show"
        )

    def test_missing_one_of_the_two_params_falls_back_to_unfiltered(self, client):
        client, user_id = register_and_login(client)
        marker_old = f"onemissing-{uuid.uuid4().hex[:8]}"
        insert_expense(user_id, 10.00, "Food", TODAY - timedelta(days=400), marker_old)

        response = client.get("/profile", query_string={"date_from": TODAY.isoformat()})

        assert response.status_code == 200
        assert marker_old in response.get_data(as_text=True), (
            "Providing only date_from (date_to absent) must fall back to the unfiltered view"
        )

    def test_sql_injection_style_payload_does_not_crash_and_falls_back(self, client):
        client, user_id = register_and_login(client)
        marker_old = f"injection-{uuid.uuid4().hex[:8]}"
        insert_expense(user_id, 10.00, "Food", TODAY - timedelta(days=400), marker_old)

        malicious = "'; DROP TABLE expenses;--"
        response = client.get(
            "/profile",
            query_string={"date_from": malicious, "date_to": TODAY.isoformat()},
        )

        assert response.status_code == 200, "A malicious date_from must not crash or 500 the app"
        assert marker_old in response.get_data(as_text=True), (
            "Malicious/malformed date_from should fall back to unfiltered rather than error"
        )

        # Prove the table truly wasn't dropped: a later, ordinary request
        # still works and still finds the same data.
        follow_up = client.get("/profile")
        assert follow_up.status_code == 200
        assert marker_old in follow_up.get_data(as_text=True), (
            "The expenses table must be intact after the malicious request"
        )


# --------------------------------------------------------------------- #
# Empty result set                                                       #
# --------------------------------------------------------------------- #

class TestEmptyRange:
    def test_user_with_no_expenses_sees_zero_total_and_no_errors(self, client):
        client, user_id = register_and_login(client)

        response = client.get("/profile")
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert_amount_present(
            page, 0.00, "A user with zero expenses should see a total spent of exactly ₹0.00."
        )

    def test_filtered_range_with_no_matching_expenses_shows_zero(self, client):
        client, user_id = register_and_login(client)
        marker_outside = f"outsiderange-{uuid.uuid4().hex[:8]}"
        insert_expense(user_id, 500.00, "Food", TODAY - timedelta(days=400), marker_outside)

        response = client.get(
            "/profile",
            query_string={
                "date_from": (TODAY - timedelta(days=5)).isoformat(),
                "date_to": TODAY.isoformat(),
            },
        )
        page = response.get_data(as_text=True)

        assert response.status_code == 200
        assert marker_outside not in page, "The out-of-range expense must not appear in the transaction list"
        assert_amount_present(
            page, 0.00, "An empty filtered range should show a total spent of exactly ₹0.00."
        )


# --------------------------------------------------------------------- #
# Currency formatting                                                    #
# --------------------------------------------------------------------- #

class TestCurrencyFormatting:
    def test_rupee_symbol_present_when_unfiltered(self, client):
        client, user_id = register_and_login(client)
        insert_expense(user_id, 25.00, "Food", TODAY, "rupee-check-unfiltered")
        page = client.get("/profile").get_data(as_text=True)
        assert "₹" in page, "Amounts must display the rupee symbol"

    def test_rupee_symbol_present_when_filtered(self, client):
        client, user_id = register_and_login(client)
        insert_expense(user_id, 25.00, "Food", TODAY, "rupee-check-filtered")
        page = client.get(
            "/profile",
            query_string={"date_from": TODAY.isoformat(), "date_to": TODAY.isoformat()},
        ).get_data(as_text=True)
        assert "₹" in page, "Amounts must display the rupee symbol even when a filter is active"

    def test_rupee_symbol_present_when_result_set_is_empty(self, client):
        client, user_id = register_and_login(client)
        page = client.get("/profile").get_data(as_text=True)
        assert "₹" in page, "The rupee symbol must still display for a ₹0.00 total"
