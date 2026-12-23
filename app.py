"""Emergency Blood Donor Finder - Flask Application."""

import hmac
import logging
import os
import re
import secrets
import sqlite3
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from database import (
    DEFAULT_DB_PATH,
    HOSPITAL_UPDATABLE_STATUSES,
    VALID_AVAILABILITY,
    VALID_BLOOD_GROUPS,
    VALID_URGENCY_LEVELS,
    create_donor,
    create_hospital,
    create_hospital_request,
    create_public_emergency_request,
    create_request_notification,
    get_donor_by_email,
    get_donor_by_id,
    get_donor_notifications,
    get_hospital_by_email,
    get_hospital_by_id,
    get_hospital_notifications,
    get_hospital_request_by_id,
    get_hospital_request_stats,
    get_hospital_requests,
    get_platform_stats,
    get_recent_activity,
    has_duplicate_open_request,
    init_db,
    respond_to_donor_notification,
    search_matching_donors,
    search_public_donors_safe,
    update_donor_preferences,
    update_hospital_request_status,
)

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_ALLOWED_REGEX = re.compile(r"^[0-9+\-\s()]+$")
LETTER_REGEX = re.compile(r"[A-Za-z]")
DIGIT_REGEX = re.compile(r"[0-9]")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["DATABASE"] = os.environ.get("DATABASE_PATH") or str(DEFAULT_DB_PATH)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

logger = logging.getLogger(__name__)

# Ensure the SQLite schema exists on startup without deleting existing records
init_db(app.config["DATABASE"])


def get_csrf_token() -> str:
    """Return the current session CSRF token, generating one if absent."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def verify_csrf_token() -> None:
    """Reject POST requests with a missing or invalid CSRF token."""
    expected = session.get("csrf_token", "")
    submitted = request.form.get("csrf_token", "")
    if not expected or not submitted or not hmac.compare_digest(expected, submitted):
        abort(400, description="Invalid or missing security token. Please refresh and try again.")


@app.context_processor
def inject_template_globals():
    """Expose CSRF token, select choices, and navbar session context to all templates."""
    nav_role = None
    nav_name = "Guest"
    nav_profile_url = url_for("donor_login")
    nav_notif_url = url_for("donor_login")
    nav_notif_count = 0

    try:
        if session.get("donor_id"):
            donor = get_donor_by_id(app.config["DATABASE"], int(session["donor_id"]))
            if donor is not None:
                nav_role = "donor"
                nav_name = donor["full_name"]
                nav_profile_url = url_for("donor_dashboard")
                nav_notif_url = url_for("donor_dashboard") + "#notifications"
                notifs = get_donor_notifications(app.config["DATABASE"], int(donor["id"]))
                nav_notif_count = sum(1 for n in notifs if n["notification_status"] == "Pending")
        elif session.get("hospital_id"):
            hosp = get_hospital_by_id(app.config["DATABASE"], int(session["hospital_id"]))
            if hosp is not None:
                nav_role = "hospital"
                nav_name = hosp["hospital_name"]
                nav_profile_url = url_for("hospital_dashboard")
                nav_notif_url = url_for("hospital_dashboard") + "#donor-matching"
                notifs = get_hospital_notifications(app.config["DATABASE"], int(hosp["id"]))
                nav_notif_count = sum(1 for n in notifs if n["status"] == "Accepted")
    except (TypeError, ValueError, sqlite3.Error):
        pass

    return {
        "csrf_token": get_csrf_token,
        "blood_groups": VALID_BLOOD_GROUPS,
        "availability_options": VALID_AVAILABILITY,
        "urgency_levels": VALID_URGENCY_LEVELS,
        "nav_role": nav_role,
        "nav_name": nav_name,
        "nav_profile_url": nav_profile_url,
        "nav_notif_url": nav_notif_url,
        "nav_notif_count": nav_notif_count,
    }


@app.errorhandler(400)
def handle_bad_request(error):
    """Render a clean error page for invalid requests."""
    return (
        render_template(
            "error.html",
            status_code=400,
            title="Bad Request",
            message=getattr(error, "description", "The request could not be processed."),
        ),
        400,
    )


@app.errorhandler(404)
def handle_not_found(_error):
    """Render a clean error page for missing routes."""
    return (
        render_template(
            "error.html",
            status_code=404,
            title="Page Not Found",
            message="The page you requested could not be found.",
        ),
        404,
    )


@app.errorhandler(500)
def handle_server_error(_error):
    """Render a generic error page without exposing internal details."""
    return (
        render_template(
            "error.html",
            status_code=500,
            title="Something Went Wrong",
            message="An unexpected server error occurred. Please try again shortly.",
        ),
        500,
    )


def _no_store_response(html: str):
    """Return an HTML response with anti-caching headers for private dashboards."""
    response = app.make_response(html)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


# ============================================================================
# Auth Decorators
# ============================================================================

def donor_login_required(view):
    """Ensure only an authenticated donor can access protected donor views."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        donor_id = session.get("donor_id")
        if not donor_id:
            flash("Please log in to access your donor dashboard.", "error")
            return redirect(url_for("donor_login"))

        try:
            donor = get_donor_by_id(app.config["DATABASE"], int(donor_id))
        except (TypeError, ValueError):
            session.clear()
            flash("Your session is no longer valid. Please log in again.", "error")
            return redirect(url_for("donor_login"))
        except sqlite3.Error:
            logger.exception("Database error while verifying authenticated donor session")
            flash("Unable to load your profile right now. Please try again shortly.", "error")
            return redirect(url_for("donor_login"))

        if donor is None:
            session.clear()
            flash("Your session is no longer valid. Please log in again.", "error")
            return redirect(url_for("donor_login"))

        return view(donor=donor, *args, **kwargs)

    return wrapped_view


def hospital_login_required(view):
    """Ensure only an authenticated hospital account can access protected hospital views."""

    @wraps(view)
    def wrapped_view(*args, **kwargs):
        hospital_id = session.get("hospital_id")
        if not hospital_id:
            flash("Please log in with a hospital account to access the hospital dashboard.", "error")
            return redirect(url_for("hospital_login"))

        try:
            hospital = get_hospital_by_id(app.config["DATABASE"], int(hospital_id))
        except (TypeError, ValueError):
            session.clear()
            flash("Your session is no longer valid. Please log in again.", "error")
            return redirect(url_for("hospital_login"))
        except sqlite3.Error:
            logger.exception("Database error while verifying authenticated hospital session")
            flash("Unable to load your hospital account right now. Please try again shortly.", "error")
            return redirect(url_for("hospital_login"))

        if hospital is None:
            session.clear()
            flash("Your session is no longer valid. Please log in again.", "error")
            return redirect(url_for("hospital_login"))

        return view(hospital=hospital, *args, **kwargs)

    return wrapped_view


# ============================================================================
# Shared Validation Helpers
# ============================================================================

def _validate_common_account_fields(values: dict, password: str, confirm_password: str, errors: dict) -> None:
    """Validate email, phone, city, area, and password rules shared across accounts."""
    if not values["email"] or not EMAIL_REGEX.match(values["email"]):
        errors["email"] = "Please enter a valid email address."
    elif len(values["email"]) > 150:
        errors["email"] = "Email address must be 150 characters or fewer."

    digits_only = re.sub(r"\D", "", values["phone"])
    if (
        not values["phone"]
        or not PHONE_ALLOWED_REGEX.match(values["phone"])
        or len(digits_only) < 7
        or len(digits_only) > 15
    ):
        errors["phone"] = "Please enter a valid phone number (7 to 15 digits)."

    if not values["city"] or len(values["city"]) < 2:
        errors["city"] = "Please enter your city (at least 2 characters)."
    elif len(values["city"]) > 80:
        errors["city"] = "City must be 80 characters or fewer."

    if not values["area"] or len(values["area"]) < 2:
        errors["area"] = "Please enter your area or neighborhood (at least 2 characters)."
    elif len(values["area"]) > 100:
        errors["area"] = "Area must be 100 characters or fewer."

    if len(password) < 8:
        errors["password"] = "Password must be at least 8 characters long."
    elif not LETTER_REGEX.search(password) or not DIGIT_REGEX.search(password):
        errors["password"] = "Password must include at least one letter and one number."

    if not confirm_password:
        errors["confirm_password"] = "Please confirm your password."
    elif password != confirm_password:
        errors["confirm_password"] = "Passwords do not match."


def validate_registration_form(form) -> tuple[dict, dict]:
    """Validate donor registration fields server-side."""
    values = {
        "full_name": form.get("full_name", "").strip(),
        "email": form.get("email", "").strip().lower(),
        "phone": form.get("phone", "").strip(),
        "blood_group": form.get("blood_group", "").strip().upper(),
        "city": form.get("city", "").strip(),
        "area": form.get("area", "").strip(),
        "availability": form.get("availability", "").strip(),
        "contact_consent": form.get("contact_consent") in ("on", "1", "true", "yes"),
    }
    password = form.get("password", "")
    confirm_password = form.get("confirm_password", "")
    errors: dict[str, str] = {}

    if not values["full_name"] or len(values["full_name"]) < 2:
        errors["full_name"] = "Please enter your full name (at least 2 characters)."
    elif len(values["full_name"]) > 100:
        errors["full_name"] = "Full name must be 100 characters or fewer."

    _validate_common_account_fields(values, password, confirm_password, errors)

    if values["blood_group"] not in VALID_BLOOD_GROUPS:
        errors["blood_group"] = "Please select a valid blood group."

    if values["availability"] not in VALID_AVAILABILITY:
        errors["availability"] = "Please select your current availability status."

    if not values["contact_consent"]:
        errors["contact_consent"] = (
            "You must consent to receive emergency donation requests to register."
        )

    return values, errors


def validate_hospital_registration_form(form) -> tuple[dict, dict]:
    """Validate hospital registration fields server-side."""
    values = {
        "hospital_name": form.get("hospital_name", "").strip(),
        "email": form.get("email", "").strip().lower(),
        "phone": form.get("phone", "").strip(),
        "city": form.get("city", "").strip(),
        "area": form.get("area", "").strip(),
    }
    password = form.get("password", "")
    confirm_password = form.get("confirm_password", "")
    errors: dict[str, str] = {}

    if not values["hospital_name"] or len(values["hospital_name"]) < 3:
        errors["hospital_name"] = "Please enter the hospital name (at least 3 characters)."
    elif len(values["hospital_name"]) > 150:
        errors["hospital_name"] = "Hospital name must be 150 characters or fewer."

    _validate_common_account_fields(values, password, confirm_password, errors)
    return values, errors


def validate_blood_request_form(form) -> tuple[dict, dict]:
    """Validate emergency blood request fields server-side (no patient PII collected)."""
    raw_units = form.get("units_needed", "").strip()
    values = {
        "blood_group": form.get("blood_group", "").strip().upper(),
        "units_needed": raw_units,
        "hospital_location": form.get("hospital_location", "").strip(),
        "urgency_level": form.get("urgency_level", "").strip(),
        "notes": form.get("notes", "").strip(),
    }
    errors: dict[str, str] = {}

    if values["blood_group"] not in VALID_BLOOD_GROUPS:
        errors["blood_group"] = "Please select a valid required blood group."

    try:
        units_int = int(raw_units)
    except ValueError:
        units_int = 0
    if not raw_units or units_int < 1 or units_int > 20:
        errors["units_needed"] = "Number of units must be a whole number between 1 and 20."
    else:
        values["units_int"] = units_int

    if not values["hospital_location"] or len(values["hospital_location"]) < 3:
        errors["hospital_location"] = "Please enter the hospital location (at least 3 characters)."
    elif len(values["hospital_location"]) > 200:
        errors["hospital_location"] = "Hospital location must be 200 characters or fewer."

    if values["urgency_level"] not in VALID_URGENCY_LEVELS:
        errors["urgency_level"] = "Please select a valid urgency level."

    if len(values["notes"]) > 500:
        errors["notes"] = "Additional notes must be 500 characters or fewer."

    return values, errors


# ============================================================================
# Public & Donor Routes (Phases 2-4 + Phase 6 Notifications)
# ============================================================================

@app.route("/")
def home():
    """Render the futuristic BloodLink 3D Healthcare Dashboard."""
    try:
        stats = get_platform_stats(app.config["DATABASE"])
        initial_donors = search_public_donors_safe(app.config["DATABASE"])
        recent_activity = get_recent_activity(app.config["DATABASE"], limit=4)
    except sqlite3.Error:
        logger.exception("Database error while loading homepage stats")
        stats = {
            "total_donors": 0,
            "available_donors": 0,
            "active_requests": 0,
            "successful_donations": 0,
            "blood_group_counts": {bg: 0 for bg in VALID_BLOOD_GROUPS},
        }
        initial_donors = []
        recent_activity = []

    return render_template(
        "index.html",
        stats=stats,
        initial_donors=initial_donors,
        recent_activity=recent_activity,
    )


@app.route("/find-donors")
def find_donors():
    """Render the dedicated futuristic Donor Search & Interactive Map page."""
    blood_group = request.args.get("blood_group", "").strip().upper()
    location = request.args.get("location", "").strip()
    radius_raw = request.args.get("radius", "").strip()
    radius_km = None
    if radius_raw.isdigit() and int(radius_raw) > 0:
        radius_km = float(radius_raw)

    try:
        stats = get_platform_stats(app.config["DATABASE"])
        donors = search_public_donors_safe(
            app.config["DATABASE"],
            blood_group=blood_group,
            location=location,
            radius_km=radius_km,
        )
    except sqlite3.Error:
        logger.exception("Database error during donor search")
        stats = {
            "total_donors": 0,
            "available_donors": 0,
            "active_requests": 0,
            "successful_donations": 0,
            "blood_group_counts": {bg: 0 for bg in VALID_BLOOD_GROUPS},
        }
        donors = []

    return render_template(
        "find_donors.html",
        stats=stats,
        donors=donors,
        search_blood_group=blood_group,
        search_location=location,
        search_radius=radius_raw,
    )


@app.route("/api/donors/search")
def api_donors_search():
    """JSON endpoint for live AJAX donor search (strictly anonymized, no PII)."""
    blood_group = request.args.get("blood_group", "").strip().upper()
    location = request.args.get("location", "").strip()
    radius_raw = request.args.get("radius", "").strip()
    radius_km = float(radius_raw) if radius_raw.isdigit() and int(radius_raw) > 0 else None

    try:
        donors = search_public_donors_safe(
            app.config["DATABASE"],
            blood_group=blood_group,
            location=location,
            radius_km=radius_km,
        )
    except sqlite3.Error:
        logger.exception("Database error in /api/donors/search")
        return jsonify({"error": "Unable to search donors right now."}), 500

    return jsonify({"count": len(donors), "donors": donors})


@app.route("/emergency-request", methods=["GET", "POST"])
def emergency_request():
    """Render and handle the standalone Emergency Request glassmorphism form."""
    prefill = {
        "hospital_name": "",
        "blood_group": request.args.get("blood_group", "").strip().upper(),
        "location": "",
        "units_needed": "1",
        "contact_phone": "",
        "urgency_level": "Urgent",
        "notes": "",
    }
    logged_hospital_id = session.get("hospital_id")
    if logged_hospital_id:
        hosp = get_hospital_by_id(app.config["DATABASE"], int(logged_hospital_id))
        if hosp is not None:
            prefill["hospital_name"] = hosp["hospital_name"]
            prefill["location"] = f"{hosp['area']}, {hosp['city']}"
            prefill["contact_phone"] = hosp["phone"]

    if request.method == "POST":
        verify_csrf_token()
        raw_units = request.form.get("units_needed", "").strip()
        values = {
            "hospital_name": request.form.get("hospital_name", "").strip(),
            "blood_group": request.form.get("blood_group", "").strip().upper(),
            "location": request.form.get("location", "").strip(),
            "units_needed": raw_units,
            "contact_phone": request.form.get("contact_phone", "").strip(),
            "urgency_level": request.form.get("urgency_level", "").strip(),
            "notes": request.form.get("notes", "").strip(),
        }
        errors: dict[str, str] = {}

        if not values["hospital_name"] or len(values["hospital_name"]) < 3:
            errors["hospital_name"] = "Please enter the hospital name (at least 3 characters)."
        elif len(values["hospital_name"]) > 150:
            errors["hospital_name"] = "Hospital name must be 150 characters or fewer."

        if values["blood_group"] not in VALID_BLOOD_GROUPS:
            errors["blood_group"] = "Please select a valid blood group."

        if not values["location"] or len(values["location"]) < 3:
            errors["location"] = "Please enter the hospital location (at least 3 characters)."
        elif len(values["location"]) > 200:
            errors["location"] = "Location must be 200 characters or fewer."

        try:
            units_int = int(raw_units)
        except ValueError:
            units_int = 0
        if not raw_units or units_int < 1 or units_int > 20:
            errors["units_needed"] = "Units required must be a whole number between 1 and 20."

        digits_only = re.sub(r"\D", "", values["contact_phone"])
        if (
            not values["contact_phone"]
            or not PHONE_ALLOWED_REGEX.match(values["contact_phone"])
            or len(digits_only) < 7
            or len(digits_only) > 15
        ):
            errors["contact_phone"] = "Please enter a valid contact number (7 to 15 digits)."

        if values["urgency_level"] not in VALID_URGENCY_LEVELS:
            errors["urgency_level"] = "Please select a valid urgency level."

        if len(values["notes"]) > 500:
            errors["notes"] = "Additional notes must be 500 characters or fewer."

        if errors:
            flash("Please correct the highlighted fields and try again.", "error")
            return render_template(
                "emergency_request.html",
                form_data=values,
                errors=errors,
            ), 400

        try:
            create_public_emergency_request(
                app.config["DATABASE"],
                hospital_id=int(logged_hospital_id) if logged_hospital_id else None,
                hospital_name=values["hospital_name"],
                blood_group=values["blood_group"],
                location=values["location"],
                units_needed=units_int,
                contact_phone=values["contact_phone"],
                urgency_level=values["urgency_level"],
                notes=values["notes"] or None,
            )
        except sqlite3.Error:
            logger.exception("Database error while saving emergency request")
            flash("Unable to submit the emergency request right now. Please try again.", "error")
            return render_template(
                "emergency_request.html",
                form_data=values,
                errors={},
            ), 500

        flash("Emergency blood request submitted successfully!", "success")
        if logged_hospital_id:
            return redirect(url_for("hospital_dashboard"))
        return redirect(
            url_for(
                "find_donors",
                blood_group=values["blood_group"],
                location=values["location"].split(",")[-1].strip(),
            )
        )

    return render_template(
        "emergency_request.html",
        form_data=prefill,
        errors={},
    )


@app.route("/donor/register", methods=["GET", "POST"])
def donor_register():
    """Render and handle donor registration."""
    if session.get("donor_id"):
        return redirect(url_for("donor_dashboard"))

    if request.method == "POST":
        verify_csrf_token()
        values, errors = validate_registration_form(request.form)

        if not errors:
            try:
                existing = get_donor_by_email(app.config["DATABASE"], values["email"])
            except sqlite3.Error:
                logger.exception("Database error while checking existing donor email")
                flash("Unable to complete registration right now. Please try again shortly.", "error")
                return render_template(
                    "donor_register.html",
                    form_data=values,
                    errors={},
                ), 500
            if existing is not None:
                errors["email"] = "An account with this email address already exists."

        if errors:
            flash("Please correct the highlighted fields and try again.", "error")
            return render_template(
                "donor_register.html",
                form_data=values,
                errors=errors,
            ), 400

        password_hash = generate_password_hash(request.form.get("password", ""))
        try:
            create_donor(
                app.config["DATABASE"],
                full_name=values["full_name"],
                email=values["email"],
                phone=values["phone"],
                blood_group=values["blood_group"],
                city=values["city"],
                area=values["area"],
                availability=values["availability"],
                password_hash=password_hash,
                contact_consent=values["contact_consent"],
            )
        except sqlite3.IntegrityError:
            errors["email"] = "An account with this email address already exists."
            flash("Please correct the highlighted fields and try again.", "error")
            return render_template(
                "donor_register.html",
                form_data=values,
                errors=errors,
            ), 400
        except sqlite3.Error:
            logger.exception("Database error while creating donor account")
            flash("Unable to save your registration right now. Please try again shortly.", "error")
            return render_template(
                "donor_register.html",
                form_data=values,
                errors={},
            ), 500

        flash("Registration successful! Please log in with your email and password.", "success")
        return redirect(url_for("donor_login"))

    return render_template(
        "donor_register.html",
        form_data={"availability": "Available", "contact_consent": False},
        errors={},
    )


@app.route("/donor/login", methods=["GET", "POST"])
def donor_login():
    """Render and handle donor login."""
    if session.get("donor_id"):
        return redirect(url_for("donor_dashboard"))

    if request.method == "POST":
        verify_csrf_token()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        errors: dict[str, str] = {}

        if not email or not EMAIL_REGEX.match(email):
            errors["email"] = "Please enter a valid email address."
        if not password:
            errors["password"] = "Please enter your password."

        if errors:
            return render_template(
                "donor_login.html",
                email=email,
                errors=errors,
            ), 400

        try:
            donor = get_donor_by_email(app.config["DATABASE"], email)
        except sqlite3.Error:
            logger.exception("Database error while fetching donor during login")
            flash("Unable to process login right now. Please try again shortly.", "error")
            return render_template(
                "donor_login.html",
                email=email,
                errors={},
            ), 500

        if donor is None or not check_password_hash(donor["password_hash"], password):
            flash("Invalid email or password.", "error")
            return render_template(
                "donor_login.html",
                email=email,
                errors={},
            ), 401

        session.clear()
        session["donor_id"] = int(donor["id"])
        session["csrf_token"] = secrets.token_urlsafe(32)
        flash(f"Welcome back, {donor['full_name']}!", "success")
        return redirect(url_for("donor_dashboard"))

    return render_template("donor_login.html", email="", errors={})


@app.route("/donor/dashboard")
@donor_login_required
def donor_dashboard(donor):
    """Render the authenticated donor's private dashboard with emergency notifications."""
    try:
        notifications = get_donor_notifications(app.config["DATABASE"], int(donor["id"]))
    except sqlite3.Error:
        logger.exception("Database error while loading donor notifications")
        notifications = []
        flash("Unable to load emergency notifications right now.", "error")

    pending_notif_count = sum(1 for n in notifications if n["notification_status"] == "Pending")
    return _no_store_response(
        render_template(
            "donor_dashboard.html",
            donor=donor,
            notifications=notifications,
            pending_notif_count=pending_notif_count,
        )
    )


@app.route("/donor/preferences", methods=["POST"])
@donor_login_required
def donor_update_preferences(donor):
    """Update the authenticated donor's availability and contact consent."""
    verify_csrf_token()
    availability = request.form.get("availability", "").strip()
    contact_consent = request.form.get("contact_consent") in ("on", "1", "true", "yes")

    if availability not in VALID_AVAILABILITY:
        flash("Please choose a valid availability status.", "error")
        return redirect(url_for("donor_dashboard"))

    try:
        updated = update_donor_preferences(
            app.config["DATABASE"],
            int(donor["id"]),
            availability=availability,
            contact_consent=contact_consent,
        )
    except sqlite3.Error:
        logger.exception("Database error while updating donor preferences")
        flash("Unable to save your preferences right now. Please try again shortly.", "error")
        return redirect(url_for("donor_dashboard"))

    if not updated:
        session.clear()
        flash("Your session is no longer valid. Please log in again.", "error")
        return redirect(url_for("donor_login"))

    flash("Your availability and contact consent preferences have been updated.", "success")
    return redirect(url_for("donor_dashboard"))


@app.route("/donor/notifications/<int:notification_id>/respond", methods=["POST"])
@donor_login_required
def donor_respond_notification(donor, notification_id: int):
    """Allow an authenticated donor to accept or reject an emergency request notification."""
    verify_csrf_token()
    decision = request.form.get("decision", "").strip()

    if decision not in ("Accepted", "Rejected"):
        flash("Invalid notification response.", "error")
        return redirect(url_for("donor_dashboard"))

    try:
        ok, message = respond_to_donor_notification(
            app.config["DATABASE"],
            notification_id=notification_id,
            donor_id=int(donor["id"]),
            decision=decision,
        )
    except sqlite3.Error:
        logger.exception("Database error while responding to donor notification")
        flash("Unable to record your response right now. Please try again shortly.", "error")
        return redirect(url_for("donor_dashboard"))

    flash(message, "success" if ok else "error")
    return redirect(url_for("donor_dashboard"))


@app.route("/donor/logout", methods=["POST"])
def donor_logout():
    """Log out the current donor and clear the session."""
    verify_csrf_token()
    session.clear()
    flash("You have been logged out securely.", "success")
    return redirect(url_for("donor_login"))


# ============================================================================
# Hospital Routes (Phase 5 + Phase 6 Donor Matching & Notifications)
# ============================================================================

@app.route("/hospital/register", methods=["GET", "POST"])
def hospital_register():
    """Render and handle hospital registration (defaults to Pending verification)."""
    if session.get("hospital_id"):
        return redirect(url_for("hospital_dashboard"))

    if request.method == "POST":
        verify_csrf_token()
        values, errors = validate_hospital_registration_form(request.form)

        if not errors:
            try:
                existing = get_hospital_by_email(app.config["DATABASE"], values["email"])
            except sqlite3.Error:
                logger.exception("Database error while checking existing hospital email")
                flash("Unable to complete registration right now. Please try again shortly.", "error")
                return render_template(
                    "hospital_register.html",
                    form_data=values,
                    errors={},
                ), 500
            if existing is not None:
                errors["email"] = "A hospital account with this email address already exists."

        if errors:
            flash("Please correct the highlighted fields and try again.", "error")
            return render_template(
                "hospital_register.html",
                form_data=values,
                errors=errors,
            ), 400

        password_hash = generate_password_hash(request.form.get("password", ""))
        try:
            create_hospital(
                app.config["DATABASE"],
                hospital_name=values["hospital_name"],
                email=values["email"],
                phone=values["phone"],
                city=values["city"],
                area=values["area"],
                password_hash=password_hash,
            )
        except sqlite3.IntegrityError:
            errors["email"] = "A hospital account with this email address already exists."
            flash("Please correct the highlighted fields and try again.", "error")
            return render_template(
                "hospital_register.html",
                form_data=values,
                errors=errors,
            ), 400
        except sqlite3.Error:
            logger.exception("Database error while creating hospital account")
            flash("Unable to save your hospital registration right now. Please try again shortly.", "error")
            return render_template(
                "hospital_register.html",
                form_data=values,
                errors={},
            ), 500

        flash(
            "Hospital registration submitted! Your account is pending admin verification before you can submit blood requests.",
            "success",
        )
        return redirect(url_for("hospital_login"))

    return render_template("hospital_register.html", form_data={}, errors={})


@app.route("/hospital/login", methods=["GET", "POST"])
def hospital_login():
    """Render and handle hospital login."""
    if session.get("hospital_id"):
        return redirect(url_for("hospital_dashboard"))

    if request.method == "POST":
        verify_csrf_token()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        errors: dict[str, str] = {}

        if not email or not EMAIL_REGEX.match(email):
            errors["email"] = "Please enter a valid email address."
        if not password:
            errors["password"] = "Please enter your password."

        if errors:
            return render_template(
                "hospital_login.html",
                email=email,
                errors=errors,
            ), 400

        try:
            hospital = get_hospital_by_email(app.config["DATABASE"], email)
        except sqlite3.Error:
            logger.exception("Database error while fetching hospital during login")
            flash("Unable to process login right now. Please try again shortly.", "error")
            return render_template(
                "hospital_login.html",
                email=email,
                errors={},
            ), 500

        if hospital is None or not check_password_hash(hospital["password_hash"], password):
            flash("Invalid email or password.", "error")
            return render_template(
                "hospital_login.html",
                email=email,
                errors={},
            ), 401

        session.clear()
        session["hospital_id"] = int(hospital["id"])
        session["csrf_token"] = secrets.token_urlsafe(32)
        flash(f"Welcome, {hospital['hospital_name']}!", "success")
        return redirect(url_for("hospital_dashboard"))

    return render_template("hospital_login.html", email="", errors={})


def _build_search_context(hospital, requests_list):
    """Run donor matching search when query parameters are provided for verified hospitals."""
    open_requests = [r for r in requests_list if r["status"] in ("Open", "Partially Fulfilled")]
    raw_req_id = request.args.get("request_id", "").strip()
    selected_request = None

    if raw_req_id.isdigit():
        selected_request = get_hospital_request_by_id(
            app.config["DATABASE"], int(raw_req_id), int(hospital["id"])
        )
        if selected_request and selected_request["status"] not in ("Open", "Partially Fulfilled"):
            selected_request = None

    search_blood = request.args.get("search_blood_group", "").strip().upper()
    search_city = request.args.get("search_city", "").strip()
    search_area = request.args.get("search_area", "").strip()

    if selected_request and not search_blood:
        search_blood = selected_request["blood_group"]
    if selected_request and not search_city:
        search_city = selected_request["city"]
    if selected_request and not search_area:
        search_area = selected_request["area"]

    search_executed = bool(search_blood or search_city)
    search_errors: dict[str, str] = {}
    matching_donors: list[dict] = []

    if search_executed and hospital["verification_status"] == "Verified":
        if search_blood not in VALID_BLOOD_GROUPS:
            search_errors["search_blood_group"] = "Please select a valid blood group."
        if len(search_city) < 2:
            search_errors["search_city"] = "Please enter a city to search."

        if not search_errors:
            matching_donors = search_matching_donors(
                app.config["DATABASE"],
                blood_group=search_blood,
                city=search_city,
                area=search_area,
                hospital_lat=hospital["latitude"],
                hospital_lon=hospital["longitude"],
                request_id=int(selected_request["id"]) if selected_request else None,
            )

    if not selected_request and open_requests:
        selected_request = open_requests[0]

    return {
        "open_requests": open_requests,
        "selected_request_id": int(selected_request["id"]) if selected_request else None,
        "search_params": {
            "blood_group": search_blood,
            "city": search_city or hospital["city"],
            "area": search_area or hospital["area"],
        },
        "search_executed": search_executed and not search_errors,
        "search_errors": search_errors,
        "matching_donors": matching_donors,
    }


def _render_hospital_dashboard(hospital, *, form_data=None, errors=None, status_code=200):
    """Helper to render the hospital dashboard with stats, requests, matching, and notifications."""
    hospital_id = int(hospital["id"])
    stats = get_hospital_request_stats(app.config["DATABASE"], hospital_id)
    requests_list = get_hospital_requests(app.config["DATABASE"], hospital_id)
    notifications_list = get_hospital_notifications(app.config["DATABASE"], hospital_id)
    search_ctx = _build_search_context(hospital, requests_list)

    default_location = f"{hospital['area']}, {hospital['city']}"
    html = render_template(
        "hospital_dashboard.html",
        hospital=hospital,
        stats=stats,
        requests_list=requests_list,
        notifications_list=notifications_list,
        form_data=form_data if form_data is not None else {"hospital_location": default_location, "urgency_level": "Urgent"},
        errors=errors if errors is not None else {},
        **search_ctx,
    )
    response = _no_store_response(html)
    response.status_code = status_code
    return response


@app.route("/hospital/dashboard")
@hospital_login_required
def hospital_dashboard(hospital):
    """Render the authenticated hospital dashboard."""
    try:
        return _render_hospital_dashboard(hospital)
    except sqlite3.Error:
        logger.exception("Database error while loading hospital dashboard")
        flash("Unable to load dashboard records right now. Please try again shortly.", "error")
        return redirect(url_for("hospital_login"))


@app.route("/hospital/requests", methods=["POST"])
@hospital_login_required
def hospital_create_request(hospital):
    """Create an emergency blood request (restricted to Verified hospitals only)."""
    verify_csrf_token()

    if hospital["verification_status"] != "Verified":
        flash(
            "Only verified hospitals can submit emergency blood requests. Please wait for admin approval.",
            "error",
        )
        return _render_hospital_dashboard(hospital, status_code=403)

    values, errors = validate_blood_request_form(request.form)
    if errors:
        flash("Please correct the highlighted request fields and try again.", "error")
        try:
            return _render_hospital_dashboard(
                hospital,
                form_data=values,
                errors=errors,
                status_code=400,
            )
        except sqlite3.Error:
            logger.exception("Database error while re-rendering request form errors")
            return redirect(url_for("hospital_dashboard"))

    try:
        if has_duplicate_open_request(
            app.config["DATABASE"],
            hospital_id=int(hospital["id"]),
            blood_group=values["blood_group"],
            units_needed=values["units_int"],
            hospital_location=values["hospital_location"],
            urgency_level=values["urgency_level"],
        ):
            flash(
                "An identical open blood request already exists for your hospital. Please use the existing request to find and notify donors.",
                "error",
            )
            return _render_hospital_dashboard(
                hospital,
                form_data=values,
                errors={},
                status_code=400,
            )

        new_request_id = create_hospital_request(
            app.config["DATABASE"],
            hospital_id=int(hospital["id"]),
            hospital_name=hospital["hospital_name"],
            contact_phone=hospital["phone"],
            contact_email=hospital["email"],
            city=hospital["city"],
            area=hospital["area"],
            hospital_location=values["hospital_location"],
            blood_group=values["blood_group"],
            units_needed=values["units_int"],
            urgency_level=values["urgency_level"],
            notes=values["notes"] or None,
        )
    except sqlite3.Error:
        logger.exception("Database error while saving emergency blood request")
        flash("Unable to submit your blood request right now. Please try again shortly.", "error")
        return redirect(url_for("hospital_dashboard"))

    flash("Emergency blood request submitted successfully. Showing matching donors below.", "success")
    return redirect(
        url_for(
            "hospital_dashboard",
            request_id=new_request_id,
            search_blood_group=values["blood_group"],
            search_city=hospital["city"],
            search_area=hospital["area"],
        )
        + "#donor-matching"
    )


@app.route("/hospital/notify", methods=["POST"])
@hospital_login_required
def hospital_notify_donor(hospital):
    """Send an emergency request notification to an eligible, consented donor."""
    verify_csrf_token()

    if hospital["verification_status"] != "Verified":
        flash("Only verified hospitals can send donor notifications.", "error")
        return _render_hospital_dashboard(hospital, status_code=403)

    raw_request_id = request.form.get("request_id", "").strip()
    raw_donor_id = request.form.get("donor_id", "").strip()
    search_blood = request.form.get("search_blood_group", "").strip().upper()
    search_city = request.form.get("search_city", "").strip()
    search_area = request.form.get("search_area", "").strip()

    if not raw_request_id.isdigit() or not raw_donor_id.isdigit():
        flash("Please select a valid blood request and donor.", "error")
        return redirect(url_for("hospital_dashboard"))

    req_id = int(raw_request_id)
    donor_id = int(raw_donor_id)

    try:
        ok, message = create_request_notification(
            app.config["DATABASE"],
            request_id=req_id,
            hospital_id=int(hospital["id"]),
            donor_id=donor_id,
        )
    except sqlite3.IntegrityError:
        ok = False
        message = f"Notification already sent to Donor #{donor_id} for Request #{req_id}."
    except sqlite3.Error:
        logger.exception("Database error while creating donor notification")
        flash("Unable to send notification right now. Please try again shortly.", "error")
        return redirect(url_for("hospital_dashboard"))

    flash(message, "success" if ok else "error")
    return redirect(
        url_for(
            "hospital_dashboard",
            request_id=req_id,
            search_blood_group=search_blood,
            search_city=search_city,
            search_area=search_area,
        )
        + "#donor-matching"
    )


@app.route("/hospital/requests/<int:request_id>/status", methods=["POST"])
@hospital_login_required
def hospital_update_request_status(hospital, request_id: int):
    """Allow a hospital to mark its own open request as Fulfilled or Cancelled."""
    verify_csrf_token()
    new_status = request.form.get("status", "").strip()

    if new_status not in HOSPITAL_UPDATABLE_STATUSES:
        flash("Invalid request status update.", "error")
        return redirect(url_for("hospital_dashboard"))

    try:
        updated = update_hospital_request_status(
            app.config["DATABASE"],
            request_id=request_id,
            hospital_id=int(hospital["id"]),
            new_status=new_status,
        )
    except sqlite3.Error:
        logger.exception("Database error while updating blood request status")
        flash("Unable to update request status right now. Please try again shortly.", "error")
        return redirect(url_for("hospital_dashboard"))

    if not updated:
        flash("Request could not be updated or does not belong to your hospital.", "error")
        return redirect(url_for("hospital_dashboard"))

    flash(f"Request #{request_id} marked as {new_status}.", "success")
    return redirect(url_for("hospital_dashboard"))


@app.route("/hospital/logout", methods=["POST"])
def hospital_logout():
    """Log out the current hospital account and clear the session."""
    verify_csrf_token()
    session.clear()
    flash("Hospital account logged out securely.", "success")
    return redirect(url_for("hospital_login"))


if __name__ == "__main__":
    app.run(debug=True)
