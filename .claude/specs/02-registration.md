# Spec: Registration

## Overview
This step implements real account creation for Spendly. `GET /register` already renders the sign-up form, but there is no handler for the submission — the form currently posts to `/register` with no route accepting `POST`. This step adds that handler: validating input, hashing the password, inserting the new user into the `users` table, and surfacing errors back to the same form. Login/session establishment and logout are out of scope (Step 3); on success the user is redirected to the login page.

## Depends on
- Step 1 — Database Setup (`database/db.py` fully implemented: `get_db()`, `init_db()`, `users` table with unique `email`)

## Routes
- `POST /register` — validate submitted name/email/password, hash password, insert user, redirect to `/login` on success or re-render `register.html` with an error on failure — public

## Database changes
No database changes. The existing `users` table (`id`, `name`, `email` UNIQUE, `password_hash`, `created_at`) already supports this feature.

## Templates
- **Create:** none
- **Modify:** `templates/register.html` — change the form's `action="/register"` to `action="{{ url_for('register') }}"`; ensure the `error` variable already wired into `{% if error %}` continues to work for validation/duplicate-email messages

## Files to change
- `app.py` — add `POST` to the `/register` route, implement validation + insert logic, import the new DB helper
- `database/db.py` — add a `cre@
## Files to create
None

## New dependencies
No new dependencies

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (`generate_password_hash`)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic (the insert, duplicate-email check) lives in `database/db.py`, never inline in the route
- Route function stays single-responsibility: parse form → call DB helper → render/redirect
- Never hardcode URLs in templates — always use `url_for()`
- Reject empty name/email/password and passwords under 8 characters server-side (the form already enforces this client-side via `required`/placeholder, but server-side validation must not be skipped)
- Duplicate email must re-render `register.html` with a clear `error` message, not a raw error page or `abort()` (this is expected user input, not an HTTP error condition)

## Definition of done
- [ ] Submitting the register form with valid, unique details creates a row in `users` with a hashed (not plaintext) password
- [ ] After successful registration, the browser is redirected to `/login`
- [ ] Submitting with an email that already exists re-renders the registration form with a visible error and does not create a duplicate row
- [ ] Submitting with a missing field or a password under 8 characters re-renders the form with a visible error and does not hit the database
- [ ] Refreshing the register page after a failed submit still shows the form correctly (no broken state)
- [ ] No inline SQL exists in `app.py` — all queries live in `database/db.py`
- [ ] `python app.py` starts without errors on port 5001
