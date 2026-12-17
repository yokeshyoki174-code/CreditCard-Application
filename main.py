from contextlib import asynccontextmanager
from datetime import date, datetime
import re
import sqlite3

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel

from database import get_config_dict, get_db, init_db


API_KEY = "secret-api-key"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Credit Card Approval API (SQLite)",
    version="1.0.0",
    lifespan=lifespan
)


def verify_api_key(x_api_key: str = Header(...)):
    if x_api_key != API_KEY:
        raise HTTPException(
            status_code=401,
            detail="Invalid API Key"
        )
    return x_api_key


class ApplicationCreate(BaseModel):
    full_name: str
    email: str
    phone: str
    dob: str
    pan: str
    employment_type: str
    annual_income: int
    state: str
    card_type: str


class ApplicationUpdate(BaseModel):
    status: str
    decision_reason: str | None = None
    credit_limit: int | None = None
    approved_by: str
    action: str


def calculate_age(dob_str: str) -> int:
    birth_date = datetime.strptime(dob_str, "%Y-%m-%d").date()
    today = date.today()

    return (
        today.year
        - birth_date.year
        - ((today.month, today.day) < (birth_date.month, birth_date.day))
    )


@app.post("/applications", status_code=status.HTTP_201_CREATED)
def create_application(
    app_data: ApplicationCreate,
    x_api_key: str = Depends(verify_api_key),
    conn: sqlite3.Connection = Depends(get_db),
):

    if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", app_data.pan):
        raise HTTPException(
            status_code=400,
            detail="Invalid PAN format"
        )

    if not re.fullmatch(r"[0-9]{10}", app_data.phone):
        raise HTTPException(
            status_code=400,
            detail="Invalid phone number (must be 10 digits)"
        )

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", app_data.email):
        raise HTTPException(
            status_code=400,
            detail="Invalid email address"
        )

    if app_data.annual_income <= 0:
        raise HTTPException(
            status_code=400,
            detail="Annual income must be greater than 0"
        )

    if app_data.card_type.lower() not in ["silver", "gold", "platinum"]:
        raise HTTPException(
            status_code=400,
            detail="Invalid card type"
        )

    try:
        datetime.strptime(app_data.dob, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid DOB format (YYYY-MM-DD required)"
        )

    cursor = conn.cursor()

    cursor.execute(
        "SELECT id FROM applications WHERE phone = ?",
        (app_data.phone,)
    )

    if cursor.fetchone():
        raise HTTPException(
            status_code=409,
            detail="This mobile number is already registered"
        )

    cursor.execute(
        "SELECT id FROM applications WHERE LOWER(email) = LOWER(?)",
        (app_data.email,)
    )

    if cursor.fetchone():
        raise HTTPException(
            status_code=409,
            detail="This email address is already registered"
        )

    cursor.execute(
        "SELECT id FROM applications WHERE pan = ?",
        (app_data.pan,)
    )

    if cursor.fetchone():
        raise HTTPException(
            status_code=409,
            detail="This PAN number is already registered"
        )

    config = get_config_dict(cursor)

    age = calculate_age(app_data.dob)

    min_age = int(config.get("min_age", 18))
    max_age = int(config.get("max_age", 60))

    cursor.execute(
        "SELECT * FROM credit_bureau WHERE pan = ?",
        (app_data.pan,)
    )

    bureau = cursor.fetchone()

    card_lower = app_data.card_type.lower()

    min_income = int(
        config.get(f"{card_lower}_min_income", 300000)
    )

    min_score = int(
        config.get(f"{card_lower}_min_score", 650)
    )

    auto_score = int(
        config.get(f"{card_lower}_auto_score", 700)
    )

    max_limit = int(
        config.get(f"{card_lower}_max_limit", 100000)
    )

    max_missed = int(
        config.get("max_missed_payments", 3)
    )

    decision = None
    reason = None
    credit_score = None

    if not (min_age <= age <= max_age):

        decision = "auto_reject"
        reason = "Age not eligible"

    elif app_data.annual_income < min_income:

        decision = "auto_reject"
        reason = "Income below minimum"

    elif not bureau:

        decision = config.get(
            "no_history_action",
            "manual_review"
        )

        reason = "No credit history"

    else:

        credit_score = bureau["credit_score"]
        missed_payments = bureau["missed_payments"]

        if credit_score < min_score:

            decision = "auto_reject"
            reason = "Credit score too low"

        elif missed_payments > max_missed:

            decision = "auto_reject"
            reason = "Too many missed payments"

        elif card_lower == "platinum":

            decision = "manual_review"
            reason = "Needs manager and senior approval"

        elif credit_score >= auto_score:

            decision = "auto_approve"
            reason = f"Meets {app_data.card_type} criteria"

        else:

            decision = "manual_review"
            reason = "Needs manager review"

    suggested_limit = (
        int(min(app_data.annual_income * 0.20, max_limit))
        if decision != "auto_reject"
        else 0
    )

    initial_status = "Under Review"

    if decision == "auto_reject":
        initial_status = "Rejected"

    elif decision == "auto_approve":
        initial_status = "Approved"

    approved_by = (
        "System"
        if initial_status != "Under Review"
        else None
    )

    cursor.execute(
        """
        INSERT INTO applications (
            full_name,
            email,
            phone,
            dob,
            pan,
            employment_type,
            annual_income,
            state,
            card_type,
            credit_score,
            decision,
            status,
            decision_reason,
            credit_limit,
            approved_by
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            app_data.full_name,
            app_data.email,
            app_data.phone,
            app_data.dob,
            app_data.pan,
            app_data.employment_type,
            app_data.annual_income,
            app_data.state,
            app_data.card_type,
            credit_score,
            decision,
            initial_status,
            reason,
            suggested_limit,
            approved_by
        )
    )

    app_id = cursor.lastrowid

    cursor.execute(
        """
        INSERT INTO audit_log (
            application_id,
            action,
            done_by,
            details
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            app_id,
            "SUBMITTED",
            "System",
            f"Application submitted with income {app_data.annual_income}"
        )
    )

    conn.commit()

    return {
        "application_id": app_id,
        "credit_score": credit_score,
        "decision": decision,
        "reason": reason,
        "suggested_limit": suggested_limit,
        "manager_emails": config.get("manager_emails"),
        "senior_email": config.get("senior_email"),
        "escalation_days": int(
            config.get("escalation_days", 2)
        ),
        "expiry_days": int(
            config.get("expiry_days", 3)
        )
    }


@app.patch("/applications/{application_id}")
def update_application(
    application_id: int,
    update_data: ApplicationUpdate,
    x_api_key: str = Depends(verify_api_key),
    conn: sqlite3.Connection = Depends(get_db),
):

    cursor = conn.cursor()

    cursor.execute(
        "SELECT id FROM applications WHERE id = ?",
        (application_id,)
    )

    if not cursor.fetchone():
        raise HTTPException(
            status_code=404,
            detail="Application not found"
        )

    cursor.execute(
        """
        UPDATE applications
        SET status = ?,
            decision_reason = COALESCE(?, decision_reason),
            credit_limit = COALESCE(?, credit_limit),
            approved_by = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            update_data.status,
            update_data.decision_reason,
            update_data.credit_limit,
            update_data.approved_by,
            application_id
        )
    )

    cursor.execute(
        """
        INSERT INTO audit_log (
            application_id,
            action,
            done_by,
            details
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            application_id,
            update_data.action.upper(),
            update_data.approved_by,
            f"Status updated to {update_data.status}"
        )
    )

    conn.commit()

    return {
        "application_id": application_id,
        "status": update_data.status
    }


@app.get("/applications")
def get_applications(
    pan: str | None = None,
    phone: str | None = None,
    status: str | None = None,
    x_api_key: str = Depends(verify_api_key),
    conn: sqlite3.Connection = Depends(get_db),
):

    cursor = conn.cursor()

    query = "SELECT * FROM applications WHERE 1=1"
    params = []

    if pan:
        query += " AND pan = ?"
        params.append(pan)

    if phone:
        query += " AND phone = ?"
        params.append(phone)

    if status:
        query += " AND status = ?"
        params.append(status)

    cursor.execute(query, params)

    rows = cursor.fetchall()

    return [dict(row) for row in rows]