"""SQLite database helpers for Emergency Blood Donor Finder."""

from contextlib import closing
import math
import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "blood_donor.db"

VALID_BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
VALID_AVAILABILITY = ("Available", "Not Available")
VALID_VERIFICATION_STATUSES = ("Pending", "Verified", "Rejected")
VALID_URGENCY_LEVELS = ("Normal", "Urgent", "Critical")
VALID_REQUEST_STATUSES = ("Open", "Partially Fulfilled", "Fulfilled", "Cancelled")
HOSPITAL_UPDATABLE_STATUSES = ("Fulfilled", "Cancelled")
VALID_NOTIFICATION_STATUSES = ("Pending", "Accepted", "Rejected")


def get_connection(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with row mapping, foreign keys, and busy timeout."""
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Initialize or extend the SQLite schema without deleting existing records."""
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    with closing(get_connection(db_file)) as conn:
        with conn:
            # Donors table (Phase 3/4 + optional coordinates for Phase 6 distance ranking)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS donors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    phone TEXT NOT NULL,
                    blood_group TEXT NOT NULL CHECK(blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')),
                    city TEXT NOT NULL,
                    area TEXT NOT NULL,
                    latitude REAL,
                    longitude REAL,
                    availability TEXT NOT NULL CHECK(availability IN ('Available','Not Available')),
                    password_hash TEXT NOT NULL,
                    contact_consent INTEGER NOT NULL CHECK(contact_consent IN (0, 1)),
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            existing_donor_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(donors)").fetchall()
            }
            if "latitude" not in existing_donor_cols:
                conn.execute("ALTER TABLE donors ADD COLUMN latitude REAL")
            if "longitude" not in existing_donor_cols:
                conn.execute("ALTER TABLE donors ADD COLUMN longitude REAL")

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_donors_blood_city ON donors(blood_group, city)"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_donors_email_lower ON donors(LOWER(email))"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_donors_availability_consent ON donors(availability, contact_consent)"
            )

            # Hospitals table (Phase 5 + optional coordinates for Phase 6 distance ranking)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hospitals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    hospital_name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    phone TEXT NOT NULL,
                    city TEXT NOT NULL,
                    area TEXT NOT NULL,
                    latitude REAL,
                    longitude REAL,
                    password_hash TEXT NOT NULL,
                    verification_status TEXT NOT NULL DEFAULT 'Pending'
                        CHECK(verification_status IN ('Pending','Verified','Rejected')),
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            existing_hosp_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(hospitals)").fetchall()
            }
            if "latitude" not in existing_hosp_cols:
                conn.execute("ALTER TABLE hospitals ADD COLUMN latitude REAL")
            if "longitude" not in existing_hosp_cols:
                conn.execute("ALTER TABLE hospitals ADD COLUMN longitude REAL")

            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_hospitals_email_lower ON hospitals(LOWER(email))"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_hospitals_verification ON hospitals(verification_status)"
            )

            # Donation requests table (Phase 4/5)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS donation_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    hospital_id INTEGER,
                    hospital_name TEXT NOT NULL,
                    contact_person TEXT NOT NULL,
                    contact_phone TEXT NOT NULL,
                    contact_email TEXT,
                    patient_reference TEXT,
                    blood_group TEXT NOT NULL CHECK(blood_group IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')),
                    units_needed INTEGER NOT NULL CHECK(units_needed > 0 AND units_needed <= 20),
                    urgency_level TEXT NOT NULL CHECK(urgency_level IN ('Normal','Urgent','Critical')),
                    city TEXT NOT NULL,
                    area TEXT NOT NULL,
                    hospital_location TEXT,
                    notes TEXT,
                    status TEXT NOT NULL DEFAULT 'Open' CHECK(status IN ('Open','Partially Fulfilled','Fulfilled','Cancelled')),
                    matched_donor_id INTEGER,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE SET NULL,
                    FOREIGN KEY (matched_donor_id) REFERENCES donors(id) ON DELETE SET NULL
                )
                """
            )

            existing_req_cols = {
                row[1]
                for row in conn.execute("PRAGMA table_info(donation_requests)").fetchall()
            }
            if "hospital_id" not in existing_req_cols:
                conn.execute(
                    "ALTER TABLE donation_requests ADD COLUMN hospital_id INTEGER REFERENCES hospitals(id) ON DELETE SET NULL"
                )
            if "hospital_location" not in existing_req_cols:
                conn.execute(
                    "ALTER TABLE donation_requests ADD COLUMN hospital_location TEXT"
                )

            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_requests_status_blood_city
                ON donation_requests(status, blood_group, city)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_requests_urgency_status
                ON donation_requests(urgency_level, status)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_requests_hospital_status
                ON donation_requests(hospital_id, status)
                """
            )

            # Emergency request notifications table (Phase 6)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS request_notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id INTEGER NOT NULL,
                    hospital_id INTEGER NOT NULL,
                    donor_id INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Pending'
                        CHECK(status IN ('Pending','Accepted','Rejected')),
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    responded_at TIMESTAMP,
                    FOREIGN KEY (request_id) REFERENCES donation_requests(id) ON DELETE CASCADE,
                    FOREIGN KEY (hospital_id) REFERENCES hospitals(id) ON DELETE CASCADE,
                    FOREIGN KEY (donor_id) REFERENCES donors(id) ON DELETE CASCADE,
                    UNIQUE(request_id, donor_id)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_notifications_donor_status
                ON request_notifications(donor_id, status)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_notifications_request_status
                ON request_notifications(request_id, status)
                """
            )


# ============================================================================
# Distance Helper
# ============================================================================

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers between two coordinates."""
    radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(radius_km * c, 2)


# ============================================================================
# Donor Data Helpers
# ============================================================================

def create_donor(
    db_path: str | Path,
    *,
    full_name: str,
    email: str,
    phone: str,
    blood_group: str,
    city: str,
    area: str,
    availability: str,
    password_hash: str,
    contact_consent: bool,
    latitude: float | None = None,
    longitude: float | None = None,
) -> int:
    """Insert a new donor record and return its primary key ID."""
    normalized_email = email.strip().lower()
    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO donors (
                    full_name, email, phone, blood_group,
                    city, area, latitude, longitude,
                    availability, password_hash, contact_consent
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    full_name.strip(),
                    normalized_email,
                    phone.strip(),
                    blood_group.strip().upper(),
                    city.strip(),
                    area.strip(),
                    latitude,
                    longitude,
                    availability.strip(),
                    password_hash,
                    1 if contact_consent else 0,
                ),
            )
            return int(cursor.lastrowid)


def get_donor_by_email(db_path: str | Path, email: str) -> sqlite3.Row | None:
    """Fetch a single donor record by case-insensitive normalized email address."""
    normalized_email = email.strip().lower()
    with closing(get_connection(db_path)) as conn:
        return conn.execute(
            "SELECT * FROM donors WHERE LOWER(email) = ?",
            (normalized_email,),
        ).fetchone()


def get_donor_by_id(db_path: str | Path, donor_id: int) -> sqlite3.Row | None:
    """Fetch a single donor record by ID without exposing password hash."""
    with closing(get_connection(db_path)) as conn:
        return conn.execute(
            """
            SELECT id, full_name, email, phone, blood_group,
                   city, area, latitude, longitude,
                   availability, contact_consent,
                   created_at, updated_at
            FROM donors
            WHERE id = ?
            """,
            (donor_id,),
        ).fetchone()


def update_donor_preferences(
    db_path: str | Path,
    donor_id: int,
    *,
    availability: str,
    contact_consent: bool,
) -> bool:
    """Update a donor's availability status and contact consent timestamped in SQLite."""
    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                UPDATE donors
                SET availability = ?,
                    contact_consent = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (availability.strip(), 1 if contact_consent else 0, donor_id),
            )
            return cursor.rowcount > 0


# ============================================================================
# Hospital & Emergency Request Data Helpers (Phase 5 & Phase 6)
# ============================================================================

def create_hospital(
    db_path: str | Path,
    *,
    hospital_name: str,
    email: str,
    phone: str,
    city: str,
    area: str,
    password_hash: str,
    latitude: float | None = None,
    longitude: float | None = None,
) -> int:
    """Insert a new hospital account defaulting to 'Pending' admin verification."""
    normalized_email = email.strip().lower()
    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO hospitals (
                    hospital_name, email, phone, city, area,
                    latitude, longitude, password_hash, verification_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Pending')
                """,
                (
                    hospital_name.strip(),
                    normalized_email,
                    phone.strip(),
                    city.strip(),
                    area.strip(),
                    latitude,
                    longitude,
                    password_hash,
                ),
            )
            return int(cursor.lastrowid)


def get_hospital_by_email(db_path: str | Path, email: str) -> sqlite3.Row | None:
    """Fetch a hospital account by case-insensitive normalized email address."""
    normalized_email = email.strip().lower()
    with closing(get_connection(db_path)) as conn:
        return conn.execute(
            "SELECT * FROM hospitals WHERE LOWER(email) = ?",
            (normalized_email,),
        ).fetchone()


def get_hospital_by_id(db_path: str | Path, hospital_id: int) -> sqlite3.Row | None:
    """Fetch a hospital account by ID without exposing password hash."""
    with closing(get_connection(db_path)) as conn:
        return conn.execute(
            """
            SELECT id, hospital_name, email, phone, city, area,
                   latitude, longitude, verification_status,
                   created_at, updated_at
            FROM hospitals
            WHERE id = ?
            """,
            (hospital_id,),
        ).fetchone()


def set_hospital_verification_status(
    db_path: str | Path,
    hospital_id: int,
    status: str,
) -> bool:
    """Update a hospital's admin approval status (data-layer helper for admin/testing)."""
    if status not in VALID_VERIFICATION_STATUSES:
        raise ValueError(f"Invalid verification status: {status}")
    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                UPDATE hospitals
                SET verification_status = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (status, hospital_id),
            )
            return cursor.rowcount > 0


def has_duplicate_open_request(
    db_path: str | Path,
    *,
    hospital_id: int,
    blood_group: str,
    units_needed: int,
    hospital_location: str,
    urgency_level: str,
) -> bool:
    """Check if the hospital already has an identical open request."""
    with closing(get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT id
            FROM donation_requests
            WHERE hospital_id = ?
              AND blood_group = ?
              AND units_needed = ?
              AND LOWER(TRIM(COALESCE(hospital_location, ''))) = LOWER(?)
              AND urgency_level = ?
              AND status IN ('Open', 'Partially Fulfilled')
            LIMIT 1
            """,
            (
                hospital_id,
                blood_group.strip().upper(),
                int(units_needed),
                hospital_location.strip(),
                urgency_level.strip(),
            ),
        ).fetchone()
        return row is not None


def create_hospital_request(
    db_path: str | Path,
    *,
    hospital_id: int,
    hospital_name: str,
    contact_phone: str,
    contact_email: str,
    city: str,
    area: str,
    hospital_location: str,
    blood_group: str,
    units_needed: int,
    urgency_level: str,
    notes: str | None = None,
) -> int:
    """Save an emergency blood request without storing unnecessary patient PII."""
    clean_notes = notes.strip() if notes else None
    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO donation_requests (
                    hospital_id, hospital_name, contact_person, contact_phone,
                    contact_email, patient_reference, blood_group, units_needed,
                    urgency_level, city, area, hospital_location, notes, status
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, 'Open')
                """,
                (
                    hospital_id,
                    hospital_name.strip(),
                    f"{hospital_name.strip()} Blood Bank Desk",
                    contact_phone.strip(),
                    contact_email.strip().lower(),
                    blood_group.strip().upper(),
                    int(units_needed),
                    urgency_level.strip(),
                    city.strip(),
                    area.strip(),
                    hospital_location.strip(),
                    clean_notes,
                ),
            )
            return int(cursor.lastrowid)


def get_hospital_request_by_id(
    db_path: str | Path,
    request_id: int,
    hospital_id: int,
) -> sqlite3.Row | None:
    """Fetch a single blood request strictly owned by the given hospital."""
    with closing(get_connection(db_path)) as conn:
        return conn.execute(
            """
            SELECT id, hospital_id, blood_group, units_needed, urgency_level,
                   hospital_location, city, area, notes, status,
                   created_at, updated_at
            FROM donation_requests
            WHERE id = ? AND hospital_id = ?
            """,
            (request_id, hospital_id),
        ).fetchone()


def get_hospital_requests(db_path: str | Path, hospital_id: int) -> list[sqlite3.Row]:
    """Return all emergency blood requests belonging to a specific hospital with notification counts."""
    with closing(get_connection(db_path)) as conn:
        return conn.execute(
            """
            SELECT dr.id, dr.blood_group, dr.units_needed, dr.urgency_level,
                   dr.hospital_location, dr.city, dr.area, dr.notes, dr.status,
                   dr.created_at, dr.updated_at,
                   COUNT(rn.id) AS notified_count,
                   SUM(CASE WHEN rn.status = 'Accepted' THEN 1 ELSE 0 END) AS accepted_count,
                   SUM(CASE WHEN rn.status = 'Pending' THEN 1 ELSE 0 END) AS pending_response_count,
                   SUM(CASE WHEN rn.status = 'Rejected' THEN 1 ELSE 0 END) AS rejected_count
            FROM donation_requests dr
            LEFT JOIN request_notifications rn ON rn.request_id = dr.id
            WHERE dr.hospital_id = ?
            GROUP BY dr.id
            ORDER BY dr.created_at DESC, dr.id DESC
            """,
            (hospital_id,),
        ).fetchall()


def get_hospital_request_stats(db_path: str | Path, hospital_id: int) -> dict[str, int]:
    """Compute total, pending, and completed request counts for a hospital."""
    with closing(get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status IN ('Open', 'Partially Fulfilled') THEN 1 ELSE 0 END) AS pending,
                SUM(CASE WHEN status = 'Fulfilled' THEN 1 ELSE 0 END) AS completed
            FROM donation_requests
            WHERE hospital_id = ?
            """,
            (hospital_id,),
        ).fetchone()
        return {
            "total": int(row["total"] or 0),
            "pending": int(row["pending"] or 0),
            "completed": int(row["completed"] or 0),
        }


def update_hospital_request_status(
    db_path: str | Path,
    *,
    request_id: int,
    hospital_id: int,
    new_status: str,
) -> bool:
    """Update status of a request strictly owned by the authenticated hospital."""
    if new_status not in HOSPITAL_UPDATABLE_STATUSES:
        raise ValueError(f"Invalid status transition target: {new_status}")
    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                UPDATE donation_requests
                SET status = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                  AND hospital_id = ?
                  AND status IN ('Open', 'Partially Fulfilled')
                """,
                (new_status, request_id, hospital_id),
            )
            return cursor.rowcount > 0


# ============================================================================
# Donor Matching & Request Notification Helpers (Phase 6)
# ============================================================================

def search_matching_donors(
    db_path: str | Path,
    *,
    blood_group: str,
    city: str,
    area: str = "",
    hospital_lat: float | None = None,
    hospital_lon: float | None = None,
    request_id: int | None = None,
) -> list[dict]:
    """
    Find available, consented donors matching exact blood group and city/area.
    Protects private donor contact information (email/phone/full name are never returned).
    Ranks by Haversine distance when coordinates exist on both sides; otherwise ranks
    exact area + city matches before city-only matches without inventing distances.
    """
    norm_blood = blood_group.strip().upper()
    norm_city = city.strip().lower()
    norm_area = area.strip().lower()

    with closing(get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT id, blood_group, city, area, latitude, longitude,
                   availability, updated_at
            FROM donors
            WHERE blood_group = ?
              AND LOWER(TRIM(city)) = ?
              AND availability = 'Available'
              AND contact_consent = 1
            ORDER BY updated_at DESC, id ASC
            """,
            (norm_blood, norm_city),
        ).fetchall()

        already_notified_statuses: dict[int, str] = {}
        if request_id is not None:
            notif_rows = conn.execute(
                """
                SELECT donor_id, status
                FROM request_notifications
                WHERE request_id = ?
                """,
                (request_id,),
            ).fetchall()
            already_notified_statuses = {
                int(nr["donor_id"]): nr["status"] for nr in notif_rows
            }

    matches: list[dict] = []
    has_hospital_coords = hospital_lat is not None and hospital_lon is not None

    for row in rows:
        donor_lat = row["latitude"]
        donor_lon = row["longitude"]
        distance_km: float | None = None
        if has_hospital_coords and donor_lat is not None and donor_lon is not None:
            distance_km = haversine_km(
                float(hospital_lat),
                float(hospital_lon),
                float(donor_lat),
                float(donor_lon),
            )

        area_exact = bool(norm_area and row["area"].strip().lower() == norm_area)
        if area_exact:
            location_match_label = "Exact Area & City Match"
        else:
            location_match_label = "Same City Match"

        donor_id = int(row["id"])
        matches.append(
            {
                "id": donor_id,
                "donor_code": f"Donor #{donor_id}",
                "blood_group": row["blood_group"],
                "city": row["city"],
                "area": row["area"],
                "availability": row["availability"],
                "distance_km": distance_km,
                "area_exact": area_exact,
                "location_match_label": location_match_label,
                "notification_status": already_notified_statuses.get(donor_id),
            }
        )

    # Sort: donors with real computed distance come first (closest first),
    # followed by coordinate-less donors ranked by exact area match then ID.
    matches.sort(
        key=lambda m: (
            0 if m["distance_km"] is not None else 1,
            m["distance_km"] if m["distance_km"] is not None else float("inf"),
            0 if m["area_exact"] else 1,
            m["id"],
        )
    )
    return matches


def create_request_notification(
    db_path: str | Path,
    *,
    request_id: int,
    hospital_id: int,
    donor_id: int,
) -> tuple[bool, str]:
    """
    Send an in-app emergency request notification to an eligible, consented donor.
    Prevents duplicates and verifies donor availability & consent before inserting.
    """
    with closing(get_connection(db_path)) as conn:
        req = conn.execute(
            """
            SELECT id, blood_group, status
            FROM donation_requests
            WHERE id = ? AND hospital_id = ?
            """,
            (request_id, hospital_id),
        ).fetchone()
        if req is None:
            return False, "Request not found for your hospital."
        if req["status"] not in ("Open", "Partially Fulfilled"):
            return False, "Notifications can only be sent for open blood requests."

        donor = conn.execute(
            """
            SELECT id, blood_group, availability, contact_consent
            FROM donors
            WHERE id = ?
            """,
            (donor_id,),
        ).fetchone()
        if donor is None:
            return False, "Selected donor could not be found."
        if donor["blood_group"] != req["blood_group"]:
            return False, "Donor blood group does not match the request."
        if donor["availability"] != "Available" or donor["contact_consent"] != 1:
            return False, "Donor is no longer available or has paused contact consent."

        existing = conn.execute(
            """
            SELECT id, status
            FROM request_notifications
            WHERE request_id = ? AND donor_id = ?
            """,
            (request_id, donor_id),
        ).fetchone()
        if existing is not None:
            return False, f"Notification already sent to Donor #{donor_id} (Status: {existing['status']})."

        with conn:
            conn.execute(
                """
                INSERT INTO request_notifications (request_id, hospital_id, donor_id, status)
                VALUES (?, ?, ?, 'Pending')
                """,
                (request_id, hospital_id, donor_id),
            )
        return True, f"Emergency request notification sent to Donor #{donor_id}."


def get_hospital_notifications(
    db_path: str | Path,
    hospital_id: int,
) -> list[sqlite3.Row]:
    """
    Return notifications sent by a hospital, protecting private donor contact info.
    """
    with closing(get_connection(db_path)) as conn:
        return conn.execute(
            """
            SELECT rn.id, rn.request_id, rn.donor_id, rn.status,
                   rn.created_at, rn.responded_at,
                   dr.blood_group, dr.units_needed, dr.urgency_level, dr.status AS request_status,
                   d.city AS donor_city, d.area AS donor_area
            FROM request_notifications rn
            JOIN donation_requests dr ON dr.id = rn.request_id
            JOIN donors d ON d.id = rn.donor_id
            WHERE rn.hospital_id = ?
            ORDER BY rn.created_at DESC, rn.id DESC
            """,
            (hospital_id,),
        ).fetchall()


def get_donor_notifications(
    db_path: str | Path,
    donor_id: int,
) -> list[sqlite3.Row]:
    """Fetch emergency request notifications targeted to a specific authenticated donor."""
    with closing(get_connection(db_path)) as conn:
        return conn.execute(
            """
            SELECT rn.id, rn.request_id, rn.status AS notification_status,
                   rn.created_at, rn.responded_at,
                   dr.blood_group, dr.units_needed, dr.urgency_level,
                   dr.hospital_location, dr.notes, dr.status AS request_status,
                   h.hospital_name, h.city AS hospital_city, h.area AS hospital_area,
                   h.phone AS hospital_phone
            FROM request_notifications rn
            JOIN donation_requests dr ON dr.id = rn.request_id
            JOIN hospitals h ON h.id = rn.hospital_id
            WHERE rn.donor_id = ?
            ORDER BY
                CASE WHEN rn.status = 'Pending' THEN 0 ELSE 1 END,
                rn.created_at DESC,
                rn.id DESC
            """,
            (donor_id,),
        ).fetchall()


def respond_to_donor_notification(
    db_path: str | Path,
    *,
    notification_id: int,
    donor_id: int,
    decision: str,
) -> tuple[bool, str]:
    """Allow an authenticated donor to accept or reject a pending request notification."""
    if decision not in ("Accepted", "Rejected"):
        return False, "Invalid response choice."

    with closing(get_connection(db_path)) as conn:
        notif = conn.execute(
            """
            SELECT rn.id, rn.status, rn.request_id, dr.status AS request_status
            FROM request_notifications rn
            JOIN donation_requests dr ON dr.id = rn.request_id
            WHERE rn.id = ? AND rn.donor_id = ?
            """,
            (notification_id, donor_id),
        ).fetchone()

        if notif is None:
            return False, "Notification not found."
        if notif["status"] != "Pending":
            return False, f"This notification has already been {notif['status'].lower()}."
        if notif["request_status"] not in ("Open", "Partially Fulfilled"):
            return False, "This blood request is no longer active."

        with conn:
            conn.execute(
                """
                UPDATE request_notifications
                SET status = ?,
                    responded_at = CURRENT_TIMESTAMP
                WHERE id = ? AND donor_id = ? AND status = 'Pending'
                """,
                (decision, notification_id, donor_id),
            )
            if decision == "Accepted":
                conn.execute(
                    """
                    UPDATE donation_requests
                    SET matched_donor_id = COALESCE(matched_donor_id, ?),
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND status IN ('Open', 'Partially Fulfilled')
                    """,
                    (donor_id, notif["request_id"]),
                )
        return True, f"You have {decision.lower()} the emergency blood request."


# ============================================================================
# Futuristic Dashboard Stats & Privacy-Safe Search Helpers (Redesign)
# ============================================================================

def get_platform_stats(db_path: str | Path) -> dict:
    """Return real-time database counts for the main dashboard and blood group cards."""
    with closing(get_connection(db_path)) as conn:
        donor_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_donors,
                SUM(CASE WHEN availability = 'Available' THEN 1 ELSE 0 END) AS available_donors
            FROM donors
            """
        ).fetchone()

        req_row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN status IN ('Open', 'Partially Fulfilled') THEN 1 ELSE 0 END) AS active_requests,
                SUM(CASE WHEN status = 'Fulfilled' THEN 1 ELSE 0 END) AS successful_donations
            FROM donation_requests
            """
        ).fetchone()

        group_rows = conn.execute(
            """
            SELECT blood_group, COUNT(*) AS cnt
            FROM donors
            WHERE availability = 'Available' AND contact_consent = 1
            GROUP BY blood_group
            """
        ).fetchall()

    blood_group_counts = {bg: 0 for bg in VALID_BLOOD_GROUPS}
    for row in group_rows:
        if row["blood_group"] in blood_group_counts:
            blood_group_counts[row["blood_group"]] = int(row["cnt"] or 0)

    return {
        "total_donors": int(donor_row["total_donors"] or 0),
        "available_donors": int(donor_row["available_donors"] or 0),
        "active_requests": int(req_row["active_requests"] or 0),
        "successful_donations": int(req_row["successful_donations"] or 0),
        "blood_group_counts": blood_group_counts,
    }


def search_public_donors_safe(
    db_path: str | Path,
    *,
    blood_group: str = "",
    location: str = "",
    radius_km: float | None = None,
    center_lat: float | None = None,
    center_lon: float | None = None,
) -> list[dict]:
    """
    Search consented donors for the dashboard/find-donors view without exposing
    any private contact information (email, phone, or full name are never selected).
    """
    norm_bg = blood_group.strip().upper()
    norm_loc = location.strip().lower()

    query = """
        SELECT id, blood_group, city, area, latitude, longitude,
               availability, updated_at
        FROM donors
        WHERE contact_consent = 1
    """
    params: list = []

    if norm_bg and norm_bg in VALID_BLOOD_GROUPS:
        query += " AND blood_group = ?"
        params.append(norm_bg)

    if norm_loc:
        query += " AND (LOWER(city) LIKE ? OR LOWER(area) LIKE ?)"
        like_term = f"%{norm_loc}%"
        params.extend([like_term, like_term])

    query += " ORDER BY CASE WHEN availability = 'Available' THEN 0 ELSE 1 END, updated_at DESC, id ASC"

    with closing(get_connection(db_path)) as conn:
        rows = conn.execute(query, params).fetchall()

    results: list[dict] = []
    has_center = center_lat is not None and center_lon is not None

    for row in rows:
        dist: float | None = None
        if has_center and row["latitude"] is not None and row["longitude"] is not None:
            dist = haversine_km(
                float(center_lat),
                float(center_lon),
                float(row["latitude"]),
                float(row["longitude"]),
            )
            if radius_km is not None and dist > radius_km:
                continue

        donor_id = int(row["id"])
        results.append(
            {
                "id": donor_id,
                "donor_code": f"Donor #{donor_id}",
                "blood_group": row["blood_group"],
                "city": row["city"],
                "area": row["area"],
                "availability": row["availability"],
                "latitude": row["latitude"],
                "longitude": row["longitude"],
                "distance_km": dist,
            }
        )

    return results


def create_public_emergency_request(
    db_path: str | Path,
    *,
    hospital_id: int | None,
    hospital_name: str,
    blood_group: str,
    location: str,
    units_needed: int,
    contact_phone: str,
    urgency_level: str,
    notes: str | None = None,
) -> int:
    """Save an emergency blood request from the Emergency Request page into SQLite."""
    parts = [p.strip() for p in location.split(",") if p.strip()]
    area = parts[0] if parts else location.strip()
    city = parts[-1] if len(parts) > 1 else location.strip()
    clean_notes = notes.strip() if notes else None

    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                """
                INSERT INTO donation_requests (
                    hospital_id, hospital_name, contact_person, contact_phone,
                    contact_email, patient_reference, blood_group, units_needed,
                    urgency_level, city, area, hospital_location, notes, status
                ) VALUES (?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, 'Open')
                """,
                (
                    hospital_id,
                    hospital_name.strip(),
                    f"{hospital_name.strip()} Emergency Desk",
                    contact_phone.strip(),
                    blood_group.strip().upper(),
                    int(units_needed),
                    urgency_level.strip(),
                    city,
                    area,
                    location.strip(),
                    clean_notes,
                ),
            )
            return int(cursor.lastrowid)


def get_recent_activity(db_path: str | Path, limit: int = 4) -> list[dict]:
    """Return recent emergency request & donation activity without exposing patient PII."""
    with closing(get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT id, hospital_name, blood_group, units_needed,
                   urgency_level, city, area, status, created_at
            FROM donation_requests
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    return [dict(r) for r in rows]
