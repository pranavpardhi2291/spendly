# Spec: Backend Connection for Profile Page

## Overview
This feature replaces the hardcoded context data in the `/profile` route with real queries against the SQLite database. Step 4 deliberately built the profile page UI against static Python literals to validate the design first; this step wires that same template to the logged-in user's actual account and expense records — user info, total spent, transaction count, top category, recent transactions, and category breakdown all come from the `users` and `expenses` tables instead of fixture data.

## Depends on
- Step 1: Database setup (schema must exist)
- Step 2: Registration (user accounts must be creatable)
- Step 3: Login + Logout (session must be set; `/profile` must be a protected route)
- Step 4: Profile page (template and CSS classes already exist and expect the same data shapes)

## Routes
No new routes. Modifies the existing `GET /profile` route (currently in app.py) to source its template context from the database instead of hardcoded dicts/lists. Access level unchanged: logged-in only, redirect to `/login` if not authenticated.

## Database changes
No schema changes — the existing `users` and `expenses` tables are sufficient. New read-only query helper functions are added to `database/db.py` (see Files to change), all using parameterised queries:
- `get_user_by_id(user_id)` — fetch the logged-in user's row
- `get_expenses_for_user(user_id)` — all expenses for a user, most recent first (by `date`, then `id`, descending)
- `get_total_spent(user_id)` — sum of `amount` across the user's expenses
- `get_transaction_count(user_id)` — count of the user's expenses
- `get_top_category(user_id)` — category with the highest total `amount` for the user
- `get_category_breakdown(user_id)` — per-category total and percent-of-total, across all categories the user has spent in

## Templates
- **Create:** none
- **Modify:** `templates/profile.html` — the category breakdown bar currently uses a fixed CSS class per percentage (`profile-bar-w-{{ cat.percent }}`), but only classes for 40/25/20/15 exist in `profile.css`. Real data will produce arbitrary percentages, so this must change to a CSS custom property set inline (`style="--bar-width: {{ cat.percent }}%;"`) with a single `.profile-bar { width: var(--bar-width); }` rule in `profile.css`. This is a dynamic layout value, not a color, so it does not violate the "no inline hex styles" rule. No other structural changes — the data shapes (`user`, `stats`, `transactions`, `categories`) stay the same so the rest of the template is unaffected.

## Files to change
- `database/db.py` — add the six query helper functions listed above, all parameterised, all opening/closing their own connection via `get_db()`
- `app.py` — replace the hardcoded `profile()` view body with calls to the new helper functions; format currency as `₹{amount:,.2f}` and dates for display (e.g. `Jul 5, 2026`) to match the existing template's expected string format; compute `initials` from the user's name and `member_since` from `users.created_at`
- `templates/profile.html` — switch the category breakdown bar width from a fixed CSS class to an inline `--bar-width` custom property (see Templates section)
- `static/css/profile.css` — add `.profile-bar { width: var(--bar-width); }`; add missing badge and bar color classes for `Health`, `Shopping`, and `Other` (`category-badge-health`, `category-badge-shopping`, `category-badge-other`, `profile-bar-health`, `profile-bar-shopping`, `profile-bar-other`) — currently only `Food`, `Transport`, `Bills`, and `Entertainment` have colors defined, and the seeded demo data includes `Health`, `Shopping`, and `Other` expenses that would otherwise render with no badge/bar color

## Files to create
None.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` via `get_db()` only
- Parameterised queries only — never string-format SQL, always use `?` placeholders
- Passwords hashed with werkzeug (unchanged in this step — no auth logic touched)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html` (unchanged, `profile.html` already does)
- No inline hex/color styles; the one inline `style` attribute permitted in this step is the `--bar-width` custom property, which is a numeric layout value, not a color
- DB logic lives only in `database/db.py` — no raw SQL in `app.py`
- Route function in `app.py` keeps a single responsibility: fetch data via helpers, format for display, render the template
- Handle the zero-expenses case without crashing (e.g. a new user with no transactions yet) — total spent shows ₹0.00, top category shows a sensible placeholder (e.g. "—"), transaction table and category breakdown render empty without dividing by zero

## Definition of done
- [ ] Visiting `/profile` without being logged in still redirects to `/login`
- [ ] Logging in as `demo@spendly.com` / `demo123` and visiting `/profile` shows "Demo User" and `demo@spendly.com` sourced from the `users` table, not a hardcoded literal
- [ ] Total Spent stat equals the actual sum of the demo user's 8 seeded expenses
- [ ] Transactions stat equals 8 for the demo user
- [ ] Top Category stat matches whichever category has the highest total for the demo user's seeded data
- [ ] Recent Transactions table lists the demo user's actual expense rows, most recent first
- [ ] Category Breakdown section shows real per-category totals whose percentages sum to 100 (allowing for rounding)
- [ ] Bars render at the correct width for arbitrary percentages, not just 15/20/25/40
- [ ] All 7 categories (Food, Transport, Bills, Health, Entertainment, Shopping, Other) each render with a distinct, non-blank badge and bar color
- [ ] Registering a brand-new second user with zero expenses and visiting `/profile` does not crash and shows a sensible empty state
- [ ] No hardcoded hex colors or inline color styles appear anywhere in the changed files
