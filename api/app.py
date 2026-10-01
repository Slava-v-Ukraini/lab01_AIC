"""Minimal educational WSGI API for HR Management System (HCM) - LAB01."""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from typing import Any, Callable, Optional

import psycopg
from psycopg.rows import dict_row

# Service imports
from services.diia import diia_service
from services.ai_screening import ai_screening
from services.rbac import check_rbac


# Database connection
DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is required")


def get_db():
    """Open a new database connection for each request."""
    return psycopg.connect(DATABASE_URL, autocommit=True, row_factory=dict_row)


# JSON response helper
def json_response(status: str, payload: dict[str, Any], extra_headers: tuple = ()) -> tuple:
    body = json.dumps(payload, default=json_default).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        *extra_headers,
    ]
    return status, headers, [body]


def json_default(value: Any) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"Cannot encode {type(value)!r}")


def get_json_body(environ: dict[str, Any]) -> dict:
    """Parse and validate JSON request body."""
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
    except ValueError as e:
        raise ValueError("Invalid Content-Length") from e

    if length > 4096:
        raise ValueError("Request body exceeds 4096 bytes")

    raw = environ["wsgi.input"].read(length)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError("Expected JSON object") from e

    if not isinstance(payload, dict):
        raise ValueError("Expected JSON object")

    return payload


# Route patterns
VACANCY_PATH = re.compile(r"^/api/v1/vacancies/([1-9][0-9]*)$")
VACANCY_ACTION_PATH = re.compile(r"^/api/v1/vacancies/([1-9][0-9]*)/(publish|close)$")
APPLICATION_PATH = re.compile(r"^/api/v1/applications/([1-9][0-9]*)$")
APPLICATION_ACTION_PATH = re.compile(r"^/api/v1/applications/([1-9][0-9]*)/process$")
EMPLOYEE_ACTION_PATH = re.compile(r"^/api/v1/employees/([1-9][0-9]*)/(onboard|contract)$")
DIIA_PATH = re.compile(r"^/api/v1/diia/verify$")
SCREENING_PATH = re.compile(r"^/api/v1/screening$")


def application(environ: dict[str, Any], start_response: Callable):
    method = environ["REQUEST_METHOD"]
    path = environ.get("PATH_INFO", "/")

    # Health check - actually pings PostgreSQL
    if path == "/health":
        if method != "GET":
            return respond(start_response, *json_response(
                "405 Method Not Allowed",
                {"error": "method_not_allowed"},
                (("Allow", "GET"),)
            ))

        try:
            with get_db() as conn, conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
            return respond(start_response, *json_response("200 OK", {"status": "ok", "database": "connected"}))
        except Exception as e:
            return respond(start_response, *json_response(
                "503 Service Unavailable",
                {"status": "error", "database": "disconnected", "error": str(e)}
            ))

    # POST /api/v1/vacancies - Create vacancy (Recruiter only)
    if path == "/api/v1/vacancies" and method == "POST":
        try:
            recruiter_id = check_rbac(environ, {"recruiter"})
            if recruiter_id is None:
                return respond(start_response, *json_response(
                    "401 Unauthorized",
                    {"error": "authentication_required"}
                ))
        except ValueError as e:
            return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))

        try:
            data = get_json_body(environ)
        except ValueError as e:
            return respond(start_response, *json_response("400 Bad Request", {"error": str(e)}))

        # Validate required fields
        required = ["title", "budget", "department_id"]
        for field in required:
            if field not in data:
                return respond(start_response, *json_response(
                    "400 Bad Request", {"error": f"Missing required field: {field}"}
                ))

        title = data["title"]
        description = data.get("description", "")
        requirements = data.get("requirements", "")
        budget = data["budget"]
        currency = data.get("currency", "UAH")
        department_id = data["department_id"]

        # Validate budget
        try:
            budget = float(budget)
            if budget < 0:
                raise ValueError()
        except (ValueError, TypeError):
            return respond(start_response, *json_response(
                "400 Bad Request", {"error": "budget must be a non-negative number"}
            ))

        # Validate department_id
        try:
            department_id = int(department_id)
        except (ValueError, TypeError):
            return respond(start_response, *json_response(
                "400 Bad Request", {"error": "department_id must be an integer"}
            ))

        # Insert vacancy
        with get_db() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO vacancies (title, description, requirements, budget, currency, recruiter_id, department_id, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'draft')
                RETURNING id, title, description, requirements, status, budget, currency, recruiter_id, department_id, created_at, updated_at
                """,
                (title, description, requirements, budget, currency, recruiter_id, department_id)
            )
            row = cur.fetchone()

        return respond(start_response, *json_response(
            "201 Created",
            dict(row),
            (("Location", f"/api/v1/vacancies/{row['id']}"),)
        ))

    # GET /api/v1/vacancies - List vacancies (Recruiter or HR Manager)
    if path == "/api/v1/vacancies" and method == "GET":
        try:
            emp_id = check_rbac(environ, {"recruiter", "hr_manager"})
            if emp_id is None:
                return respond(start_response, *json_response(
                    "401 Unauthorized", {"error": "authentication_required"}
                ))
        except ValueError as e:
            return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))

        # Parse query string for optional search
        query_string = environ.get("QUERY_STRING", "")
        search_term = ""
        if query_string:
            for param in query_string.split("&"):
                if param.startswith("q="):
                    search_term = param[2:]
                    break

        with get_db() as conn, conn.cursor() as cur:
            if search_term:
                cur.execute(
                    """
                    SELECT id, title, description, requirements, status, budget, currency,
                           recruiter_id, department_id, published_at, closed_at, created_at, updated_at
                    FROM vacancies
                    WHERE title ILIKE %s
                    ORDER BY created_at DESC
                    """,
                    (f"%{search_term}%",)
                )
            else:
                cur.execute(
                    """
                    SELECT id, title, description, requirements, status, budget, currency,
                           recruiter_id, department_id, published_at, closed_at, created_at, updated_at
                    FROM vacancies
                    ORDER BY created_at DESC
                    """
                )
            rows = cur.fetchall()

        return respond(start_response, *json_response("200 OK", {"vacancies": [dict(r) for r in rows]}))

    # PUT /api/v1/vacancies/{id}/publish and /api/v1/vacancies/{id}/close
    match = VACANCY_ACTION_PATH.fullmatch(path)
    if match and method == "PUT":
        try:
            emp_id = check_rbac(environ, {"recruiter", "hr_manager"})
            if emp_id is None:
                return respond(start_response, *json_response(
                    "401 Unauthorized", {"error": "authentication_required"}
                ))
        except ValueError as e:
            return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))

        vacancy_id = int(match.group(1))
        action = match.group(2)

        if action == "publish":
            new_status = "published"
            timestamp_field = "published_at"
        elif action == "close":
            new_status = "closed"
            timestamp_field = "closed_at"
        else:
            return respond(start_response, *json_response("400 Bad Request", {"error": "Invalid action"}))

        with get_db() as conn, conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE vacancies
                SET status = %s, {timestamp_field} = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                RETURNING id, title, description, requirements, status, budget, currency,
                          recruiter_id, department_id, published_at, closed_at, created_at, updated_at
                """,
                (new_status, vacancy_id)
            )
            row = cur.fetchone()

        if row is None:
            return respond(start_response, *json_response("404 Not Found", {"error": "vacancy_not_found"}))

        return respond(start_response, *json_response("200 OK", dict(row)))

    # POST /api/v1/applications - Candidate applies (triggers AI screening)
    if path == "/api/v1/applications" and method == "POST":
        # No RBAC required for candidates applying (they don't have employee IDs)
        # They provide their info in the request body

        try:
            data = get_json_body(environ)
        except ValueError as e:
            return respond(start_response, *json_response("400 Bad Request", {"error": str(e)}))

        required = ["vacancy_id", "full_name", "email", "skills_text"]
        for field in required:
            if field not in data:
                return respond(start_response, *json_response(
                    "400 Bad Request", {"error": f"Missing required field: {field}"}
                ))

        vacancy_id = data["vacancy_id"]
        full_name = data["full_name"]
        email = data["email"]
        phone = data.get("phone", "")
        skills_text = data["skills_text"]
        identity_number = data.get("identity_number")

        # Validate vacancy_id
        try:
            vacancy_id = int(vacancy_id)
        except (ValueError, TypeError):
            return respond(start_response, *json_response(
                "400 Bad Request", {"error": "vacancy_id must be an integer"}
            ))

        with get_db() as conn, conn.cursor() as cur:
            # Check vacancy exists and is published
            cur.execute("SELECT id, status FROM vacancies WHERE id = %s", (vacancy_id,))
            vacancy = cur.fetchone()
            if not vacancy:
                return respond(start_response, *json_response("404 Not Found", {"error": "vacancy_not_found"}))
            if vacancy["status"] != "published":
                return respond(start_response, *json_response("400 Bad Request", {"error": "vacancy_not_published"}))

            # Get or create candidate
            cur.execute("SELECT id FROM candidates WHERE email = %s", (email,))
            candidate = cur.fetchone()
            if candidate:
                candidate_id = candidate["id"]
                # Update candidate info
                cur.execute(
                    "UPDATE candidates SET full_name = %s, phone = %s, identity_number = %s, updated_at = CURRENT_TIMESTAMP WHERE id = %s",
                    (full_name, phone, identity_number, candidate_id)
                )
            else:
                cur.execute(
                    "INSERT INTO candidates (full_name, email, phone, identity_number) VALUES (%s, %s, %s, %s) RETURNING id",
                    (full_name, email, phone, identity_number)
                )
                candidate_id = cur.fetchone()["id"]

            # Create resume (pending screening)
            cur.execute(
                """
                INSERT INTO resumes (candidate_id, vacancy_id, skills_text, review_status, parsed_at)
                VALUES (%s, %s, %s, 'pending', CURRENT_TIMESTAMP)
                RETURNING id
                """,
                (candidate_id, vacancy_id, skills_text)
            )
            resume_id = cur.fetchone()["id"]

            # Trigger AI screening via service (<<include>> from Submit Application use case)
            try:
                match_score = ai_screening.analyze_match(resume_id, vacancy_id)
            except Exception as e:
                match_score = 0.0
                # Log error but don't fail application creation
                with get_db() as conn2, conn2.cursor() as cur2:
                    cur2.execute(
                        "INSERT INTO ai_screenings (resume_id, vacancy_id, model_version, match_score, details) VALUES (%s, %s, %s, %s, %s)",
                        (resume_id, vacancy_id, "lab01-keyword-v1", 0.0, json.dumps({"error": str(e)}))
                    )

            # Create application
            cur.execute(
                """
                INSERT INTO applications (candidate_id, vacancy_id, resume_id, status)
                VALUES (%s, %s, %s, 'submitted')
                RETURNING id, candidate_id, vacancy_id, resume_id, status, created_at, updated_at
                """,
                (candidate_id, vacancy_id, resume_id)
            )
            application_row = cur.fetchone()

        return respond(start_response, *json_response(
            "201 Created",
            dict(application_row),
            (("Location", f"/api/v1/applications/{application_row['id']}"),)
        ))

    # GET /api/v1/applications/{id} - Check application status
    match = APPLICATION_PATH.fullmatch(path)
    if match and method == "GET":
        application_id = int(match.group(1))

        with get_db() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.id, a.candidate_id, a.vacancy_id, a.resume_id, a.status,
                       a.screened_at, a.reviewed_at, a.decided_at, a.recruiter_notes,
                       a.created_at, a.updated_at,
                       c.full_name as candidate_name, c.email as candidate_email,
                       v.title as vacancy_title
                FROM applications a
                JOIN candidates c ON a.candidate_id = c.id
                JOIN vacancies v ON a.vacancy_id = v.id
                WHERE a.id = %s
                """,
                (application_id,)
            )
            row = cur.fetchone()

        if row is None:
            return respond(start_response, *json_response("404 Not Found", {"error": "application_not_found"}))

        return respond(start_response, *json_response("200 OK", dict(row)))

    # PUT /api/v1/applications/{id}/process - Recruiter processes application
    match = APPLICATION_ACTION_PATH.fullmatch(path)
    if match and method == "PUT":
        try:
            emp_id = check_rbac(environ, {"recruiter", "hr_manager"})
            if emp_id is None:
                return respond(start_response, *json_response(
                    "401 Unauthorized", {"error": "authentication_required"}
                ))
        except ValueError as e:
            return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))

        try:
            data = get_json_body(environ)
        except ValueError as e:
            return respond(start_response, *json_response("400 Bad Request", {"error": str(e)}))

        application_id = int(match.group(1))
        new_status = data.get("status")
        recruiter_notes = data.get("recruiter_notes", "")

        valid_statuses = ["under_review", "interview", "offer", "hired", "rejected"]
        if new_status not in valid_statuses:
            return respond(start_response, *json_response(
                "400 Bad Request", {"error": f"Invalid status. Must be one of: {', '.join(valid_statuses)}"}
            ))

        with get_db() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE applications
                SET status = %s,
                    recruiter_notes = %s,
                    reviewed_at = CASE WHEN %s IN ('under_review', 'interview', 'offer', 'hired', 'rejected') THEN CURRENT_TIMESTAMP ELSE reviewed_at END,
                    decided_at = CASE WHEN %s IN ('hired', 'rejected') THEN CURRENT_TIMESTAMP ELSE decided_at END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                RETURNING id, candidate_id, vacancy_id, resume_id, status, screened_at, reviewed_at, decided_at, recruiter_notes, created_at, updated_at
                """,
                (new_status, recruiter_notes, new_status, new_status, application_id)
            )
            row = cur.fetchone()

        if row is None:
            return respond(start_response, *json_response("404 Not Found", {"error": "application_not_found"}))

        return respond(start_response, *json_response("200 OK", dict(row)))

    # POST /api/v1/diia/verify - HRManager verifies candidate identity via Diia
    if path == "/api/v1/diia/verify" and method == "POST":
        try:
            emp_id = check_rbac(environ, {"hr_manager"})
            if emp_id is None:
                return respond(start_response, *json_response(
                    "401 Unauthorized", {"error": "authentication_required"}
                ))
        except ValueError as e:
            return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))

        try:
            data = get_json_body(environ)
        except ValueError as e:
            return respond(start_response, *json_response("400 Bad Request", {"error": str(e)}))

        identity_number = data.get("identity_number")
        candidate_id = data.get("candidate_id")

        if not identity_number:
            return respond(start_response, *json_response("400 Bad Request", {"error": "identity_number required"}))

        try:
            verified_data = diia_service.verify_and_fetch_data(identity_number)
        except ValueError as e:
            return respond(start_response, *json_response("400 Bad Request", {"error": str(e)}))

        # If candidate_id provided, update candidate with verified data
        if candidate_id:
            try:
                candidate_id = int(candidate_id)
                with get_db() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE candidates
                        SET full_name = %s, identity_number = %s, diia_verified = TRUE, diia_verified_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        RETURNING id, full_name, email, diia_verified, diia_verified_at
                        """,
                        (verified_data["full_name"], verified_data["identity_number"], candidate_id)
                    )
                    updated = cur.fetchone()
                    if not updated:
                        return respond(start_response, *json_response("404 Not Found", {"error": "candidate_not_found"}))
            except ValueError:
                return respond(start_response, *json_response("400 Bad Request", {"error": "candidate_id must be integer"}))

        return respond(start_response, *json_response("200 OK", {
            "verified": True,
            "data": verified_data
        }))

    # POST /api/v1/employees/{id}/onboard - HRManager onboards candidate
    match = EMPLOYEE_ACTION_PATH.fullmatch(path)
    if match and method == "POST" and match.group(2) == "onboard":
        try:
            emp_id = check_rbac(environ, {"hr_manager"})
            if emp_id is None:
                return respond(start_response, *json_response(
                    "401 Unauthorized", {"error": "authentication_required"}
                ))
        except ValueError as e:
            return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))

        hr_manager_id = int(match.group(1))

        try:
            data = get_json_body(environ)
        except ValueError as e:
            return respond(start_response, *json_response("400 Bad Request", {"error": str(e)}))

        candidate_id = data.get("candidate_id")
        identity_number = data.get("identity_number")

        if not candidate_id or not identity_number:
            return respond(start_response, *json_response("400 Bad Request", {"error": "candidate_id and identity_number required"}))

        try:
            candidate_id = int(candidate_id)
        except ValueError:
            return respond(start_response, *json_response("400 Bad Request", {"error": "candidate_id must be integer"}))

        with get_db() as conn, conn.cursor() as cur:
            # Get candidate
            cur.execute("SELECT id, full_name, email, identity_number, diia_verified FROM candidates WHERE id = %s", (candidate_id,))
            candidate = cur.fetchone()
            if not candidate:
                return respond(start_response, *json_response("404 Not Found", {"error": "candidate_not_found"}))

            # Verify identity via Diia (<<include>> from Onboard Employee use case)
            if candidate["identity_number"] != identity_number:
                return respond(start_response, *json_response("400 Bad Request", {"error": "identity_number mismatch"}))

            try:
                verified_data = diia_service.verify_and_fetch_data(identity_number)
            except ValueError as e:
                return respond(start_response, *json_response("400 Bad Request", {"error": f"Diia verification failed: {e}"}))

            # Update candidate with verified data
            cur.execute(
                """
                UPDATE candidates
                SET full_name = %s, diia_verified = TRUE, diia_verified_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (verified_data["full_name"], candidate_id)
            )

            # Create employee record (onboard)
            cur.execute(
                """
                INSERT INTO employees (full_name, identity_number, position, department_id, role)
                VALUES (%s, %s, %s, %s, 'employee')
                RETURNING id
                """,
                (verified_data["full_name"], verified_data["identity_number"], data.get("position", "Junior"), data.get("department_id", 1))
            )
            employee_id = cur.fetchone()["id"]

        return respond(start_response, *json_response("201 Created", {
            "employee_id": employee_id,
            "candidate_id": candidate_id,
            "verified_data": verified_data,
            "onboarded_by": hr_manager_id
        }))

    # POST /api/v1/employees/{id}/contract - HRManager generates work contract (<<extend>>)
    match = EMPLOYEE_ACTION_PATH.fullmatch(path)
    if match and method == "POST" and match.group(2) == "contract":
        try:
            emp_id = check_rbac(environ, {"hr_manager"})
            if emp_id is None:
                return respond(start_response, *json_response(
                    "401 Unauthorized", {"error": "authentication_required"}
                ))
        except ValueError as e:
            return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))

        hr_manager_id = int(match.group(1))

        try:
            data = get_json_body(environ)
        except ValueError as e:
            return respond(start_response, *json_response("400 Bad Request", {"error": str(e)}))

        employee_id = data.get("employee_id")
        if not employee_id:
            return respond(start_response, *json_response("400 Bad Request", {"error": "employee_id required"}))

        try:
            employee_id = int(employee_id)
        except ValueError:
            return respond(start_response, *json_response("400 Bad Request", {"error": "employee_id must be integer"}))

        with get_db() as conn, conn.cursor() as cur:
            # Get employee and HR manager details
            cur.execute("SELECT full_name, identity_number, position, department_id FROM employees WHERE id = %s", (employee_id,))
            employee = cur.fetchone()
            if not employee:
                return respond(start_response, *json_response("404 Not Found", {"error": "employee_not_found"}))

            cur.execute("SELECT full_name, hr_license_key FROM employees WHERE id = %s", (hr_manager_id,))
            hr_manager = cur.fetchone()
            if not hr_manager:
                return respond(start_response, *json_response("404 Not Found", {"error": "hr_manager_not_found"}))

            # Generate contract (simple template)
            contract = f"""
WORK CONTRACT

Employer: Company LLC
HR Manager: {hr_manager['full_name']} (License: {hr_manager['hr_license_key']})

Employee: {employee['full_name']}
Identity Number: {employee['identity_number']}
Position: {employee['position']}
Department ID: {employee['department_id']}

Contract Date: {datetime.now().strftime('%Y-%m-%d')}
Status: ACTIVE

This contract is generated automatically by HCM System.
            """.strip()

        return respond(start_response, *json_response("200 OK", {
            "employee_id": employee_id,
            "contract": contract,
            "generated_by": hr_manager_id,
            "generated_at": datetime.now().isoformat()
        }))

    # POST /api/v1/screening - Standalone AI scoring endpoint
    if path == "/api/v1/screening" and method == "POST":
        try:
            emp_id = check_rbac(environ, {"recruiter", "hr_manager"})
            if emp_id is None:
                return respond(start_response, *json_response(
                    "401 Unauthorized", {"error": "authentication_required"}
                ))
        except ValueError as e:
            return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))

        try:
            data = get_json_body(environ)
        except ValueError as e:
            return respond(start_response, *json_response("400 Bad Request", {"error": str(e)}))

        resume_id = data.get("resume_id")
        vacancy_id = data.get("vacancy_id")

        if not resume_id or not vacancy_id:
            return respond(start_response, *json_response("400 Bad Request", {"error": "resume_id and vacancy_id required"}))

        try:
            resume_id = int(resume_id)
            vacancy_id = int(vacancy_id)
        except ValueError:
            return respond(start_response, *json_response("400 Bad Request", {"error": "resume_id and vacancy_id must be integers"}))

        try:
            score = ai_screening.analyze_match(resume_id, vacancy_id)
        except ValueError as e:
            return respond(start_response, *json_response("404 Not Found", {"error": str(e)}))
        except Exception as e:
            return respond(start_response, *json_response("500 Internal Server Error", {"error": f"Screening failed: {e}"}))

        return respond(start_response, *json_response("200 OK", {
            "resume_id": resume_id,
            "vacancy_id": vacancy_id,
            "match_score": score,
            "model_version": ai_screening.model_version
        }))

    # Not found
    return respond(start_response, *json_response("404 Not Found", {"error": "not_found"}))


def respond(start_response: Callable, status: str, headers: list, body: list):
    start_response(status, headers)
    return body


if __name__ == "__main__":
    from wsgiref.simple_server import make_server

    print("HCM API listening on http://0.0.0.0:8000")
    with make_server("0.0.0.0", 8000, application) as server:
        server.serve_forever()