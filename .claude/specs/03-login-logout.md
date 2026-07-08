# Spec: Login and Logout

## Overview
This step implements session-based authentication for Spendly. `GET /login` already renders the sign-in form, but there is no handler for the submission, and the current `/logout` route is a placeholder string. This step adds real session establishment on login (verifying email/password against the `users` table), a working logout that clears the session, and route protection so `/profile` and the `/expenses/*` stub routes require a signed-in user. On successful login the user is redirected to `/profile` (still a Step 4 stub, but the target route already exists). On logout the user is redirected to the landing page.

## Depends on
- Step 1 — Database Setup (`database/db.py` fully implemented: `get_db()`, `users` table)
- Step 2 — Registration (`create_user()` exists, so real accounts exist to sign in with)

## Routes
- `POST /login` — validate submitted email/password against `users`, establish a session on success, redirect to `/profile`; re-render `login.html` with an error on invalid credentials — public
- `GET /logout` — clear the session and redirect to `/` — logged-in (no-ops safely if already logged out)

Existing routes affected by session protection (behavior change, not new routes):
- `GET /profile`, `GET /expenses/add`, `GET /expenses/<id>/edit`, `GET /expenses/<id>/delete` — now redirect to `/login` if no user is signed in (the stub response itself is unchanged for signed-in users; these routes remain stubs per the roadmap)

## Database changes
No database changes. The existing `users` table (`id`, `name`, `email` UNIQUE, `password_hash`, `created_at`) already supports this feature.

## Templates
- **Create:** none
- **Modify:** `templates/login.html` — change the form's `action="/login"` to `action="{{ url_for('login') }}"`

## Files to change
- `app.py`:
  - Set `app.secret_key` (required for Flask sessions) — read from an environment variable with a hardcoded local-dev fallback, since there is no secrets/config system yet
  - Add `POST` handling to `/login`: look up user by email, verify password with `check_password_hash`, store `user_id` in `session` on success, redirect to `/profile`
  - Rewrite `/logout` to clear the session (`session.clear()`) and redirect to `/`
  - Add a `login_required` decorator (defined in `app.py`, since there are no blueprints) and apply it to `/profile`, `/expenses/add`, `/expenses/<id>/edit`, `/expenses/<id>/delete`
  - Import `session` from `flask` and `get_user_by_email` from `database.db`
- `database/db.py` — add `get_user_by_email(email)` returning the full user row (or `None`), used by the login handler to fetch the password hash

## Files to create
None

## New dependencies
No new dependencies

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug — verify with `check_password_hash`, never compare plaintext
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB queries (the email lookup) live in `database/db.py`, never inline in the route
- Route functions stay single-responsibility: parse form → call DB helper → render/redirect
- Never hardcode URLs in templates — always use `url_for()`
- Invalid email or password must re-render `login.html` with a single generic error (e.g. "Invalid email or password") — never reveal whether the email exists
- `login_required` must redirect unauthenticated users to `/login`, not `abort(401)` — this is a normal user flow, not an HTTP error condition
- Session must only ever store the user's `id`, never the password hash or other sensitive fields

## Definition of done
- [ ] Submitting the login form with the seeded demo user (`demo@spendly.com` / `demo123`) redirects to `/profile` and the stub page loads
- [ ] Submitting the login form with a wrong password re-renders `login.html` with a visible error and does not establish a session
- [ ] Submitting the login form with a non-existent email re-renders `login.html` with the same generic error (no distinguishable behavior from a wrong password)
- [ ] Visiting `/profile` without logging in redirects to `/login`
- [ ] Visiting `/expenses/add`, `/expenses/<id>/edit`, or `/expenses/<id>/delete` without logging in redirects to `/login`
- [ ] After logging in, visiting `/logout` clears the session and redirects to `/`
- [ ] After logging out, visiting `/profile` again redirects to `/login`
- [ ] No inline SQL exists in `app.py` — all queries live in `database/db.py`
- [ ] `python app.py` starts without errors on port 5001
