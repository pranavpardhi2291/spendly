import math
import os
from datetime import datetime, date
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

from database.db import (
    init_db, seed_db, create_user, get_user_by_email,
    get_user_by_id, get_expenses_for_user, get_total_spent,
    get_transaction_count, get_top_category, get_category_breakdown,
    CATEGORIES,
)
from database.queries import insert_expense

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")


def _format_currency(amount):
    return f"₹{amount:,.2f}"


def _format_txn_date(date_str):
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return f"{dt.strftime('%b')} {dt.day}, {dt.year}"


def _format_member_since(created_at):
    dt = datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S")
    return dt.strftime("%B %Y")


def _initials(name):
    parts = name.split()
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_amount(value):
    try:
        amount = float(value)
    except ValueError:
        return None
    if not math.isfinite(amount) or amount <= 0:
        return None
    return amount


DESCRIPTION_MAX_LENGTH = 200


def _months_ago(base, months):
    """First day of the month that is `months` months before base's month."""
    total_months = base.year * 12 + (base.month - 1) - months
    year, month = divmod(total_months, 12)
    return date(year, month + 1, 1)


def _build_presets(today):
    return {
        "month": {
            "date_from": date(today.year, today.month, 1).isoformat(),
            "date_to": today.isoformat(),
        },
        "three_months": {
            "date_from": _months_ago(today, 2).isoformat(),
            "date_to": today.isoformat(),
        },
        "six_months": {
            "date_from": _months_ago(today, 5).isoformat(),
            "date_to": today.isoformat(),
        },
    }


def _detect_active_preset(current_range, presets):
    if current_range == (None, None):
        return "all"
    for name, bounds in presets.items():
        if (bounds["date_from"], bounds["date_to"]) == current_range:
            return name
    return "custom"


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)
    return wrapped


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    if not name or not email or not password:
        return render_template("register.html", error="All fields are required.")

    if len(password) < 8:
        return render_template(
            "register.html", error="Password must be at least 8 characters."
        )

    password_hash = generate_password_hash(password)
    user_id = create_user(name, email, password_hash)

    if user_id is None:
        return render_template(
            "register.html", error="An account with that email already exists."
        )

    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    user = get_user_by_email(email)

    if user is None or not check_password_hash(user["password_hash"], password):
        return render_template("login.html", error="Invalid email or password.")

    session.clear()
    session["user_id"] = user["id"]
    session["username"] = user["name"]
    return redirect(url_for("profile"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/profile")
@login_required
def profile():
    user_row = get_user_by_id(session["user_id"])

    user = {
        "name": user_row["name"],
        "email": user_row["email"],
        "initials": _initials(user_row["name"]),
        "member_since": _format_member_since(user_row["created_at"]),
    }

    date_from = _parse_date(request.args.get("date_from"))
    date_to = _parse_date(request.args.get("date_to"))

    if date_from and date_to and date_from > date_to:
        flash("Start date must be before end date.")
        date_from = None
        date_to = None

    # Only filter when both sides parsed; a lone valid date with the other
    # missing/malformed falls back to unfiltered per spec.
    effective_from = date_from.isoformat() if date_from and date_to else None
    effective_to = date_to.isoformat() if date_from and date_to else None

    presets = _build_presets(date.today())
    active_preset = _detect_active_preset((effective_from, effective_to), presets)

    total_spent = get_total_spent(user_row["id"], effective_from, effective_to)
    transaction_count = get_transaction_count(user_row["id"], effective_from, effective_to)
    top_category = get_top_category(user_row["id"], effective_from, effective_to)
    stats = [
        {"label": "Total Spent", "value": _format_currency(total_spent)},
        {"label": "Transactions", "value": str(transaction_count)},
        {"label": "Top Category", "value": top_category or "—"},
    ]

    transactions = [
        {
            "date": _format_txn_date(row["date"]),
            "description": row["description"] or "",
            "category": row["category"],
            "amount": _format_currency(row["amount"]),
        }
        for row in get_expenses_for_user(user_row["id"], effective_from, effective_to)
    ]

    categories = [
        {"name": item["category"], "amount": _format_currency(item["total"]), "percent": item["percent"]}
        for item in get_category_breakdown(user_row["id"], effective_from, effective_to)
    ]

    return render_template(
        "profile.html", user=user, stats=stats,
        transactions=transactions, categories=categories,
        presets=presets, active_preset=active_preset,
        filter_date_from=date_from.isoformat() if date_from else "",
        filter_date_to=date_to.isoformat() if date_to else "",
    )


@app.route("/analytics")
@login_required
def analytics():
    return render_template("analytics.html")


@app.route("/expenses/add", methods=["GET", "POST"])
@login_required
def add_expense():
    if request.method == "GET":
        return render_template(
            "add_expense.html", categories=CATEGORIES,
            today=date.today().isoformat(),
        )

    amount_raw = request.form.get("amount", "").strip()
    category = request.form.get("category", "").strip()
    date_raw = request.form.get("date", "").strip()
    description = request.form.get("description", "").strip()

    amount = _parse_amount(amount_raw)
    expense_date = _parse_date(date_raw)

    error = None
    if not amount_raw or not category or not date_raw:
        error = "Amount, category, and date are required."
    elif amount is None:
        error = "Amount must be a valid number greater than zero."
    elif category not in CATEGORIES:
        error = "Please select a valid category."
    elif expense_date is None:
        error = "Please enter a valid date."
    elif len(description) > DESCRIPTION_MAX_LENGTH:
        error = f"Description must be {DESCRIPTION_MAX_LENGTH} characters or fewer."

    if error:
        return render_template("add_expense.html", categories=CATEGORIES, error=error)

    insert_expense(session["user_id"], amount, category, expense_date.isoformat(), description or None)
    return redirect(url_for("profile"))


@app.route("/expenses/<int:id>/edit")
@login_required
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
@login_required
def delete_expense(id):
    return "Delete expense — coming in Step 9"


with app.app_context():
    init_db()
    seed_db()


if __name__ == "__main__":
    app.run(debug=True, port=5001)
