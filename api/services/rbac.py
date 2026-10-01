"""RBAC service — Role extraction and permission checking.

Educational implementation using X-Employee-ID header.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

# Add api directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from app import get_db


VALID_ROLES = {"employee", "hr_manager", "recruiter"}

# Role hierarchy: what each role can access
ROLE_PERMISSIONS = {
    "employee": {
        "vacancies:read",
        "applications:read_own",
    },
    "recruiter": {
        "vacancies:read",
        "vacancies:write",
        "vacancies:publish",
        "vacancies:close",
        "applications:read",
        "applications:process",
        "screening:trigger",
    },
    "hr_manager": {
        "vacancies:read",
        "vacancies:write",
        "vacancies:publish",
        "vacancies:close",
        "applications:read",
        "applications:process",
        "employees:onboard",
        "employees:contract",
        "diia:verify",
        "screening:trigger",
    },
}


def extract_employee_id(environ: dict[str, Any]) -> Optional[int]:
    """Extract employee ID from X-Employee-ID header.

    Returns:
        Employee ID if header present and valid, None if not provided
    """
    emp_id_header = environ.get("HTTP_X_EMPLOYEE_ID")
    if not emp_id_header:
        return None
    try:
        return int(emp_id_header)
    except ValueError:
        raise ValueError("Invalid X-Employee-ID header (must be integer)")


def get_employee_role(employee_id: int) -> Optional[str]:
    """Fetch employee role from database."""
    with get_db() as conn, conn.cursor() as cur:
        cur.execute("SELECT role FROM employees WHERE id = %s", (employee_id,))
        row = cur.fetchone()
    return row["role"] if row else None


def check_permission(environ: dict[str, Any], permission: str) -> int:
    """Check if current request has a specific permission.

    Args:
        environ: WSGI environ dict
        permission: Permission string (e.g., "vacancies:write")

    Returns:
        Employee ID if authorized

    Raises:
        ValueError: If not authenticated or not authorized
    """
    emp_id = extract_employee_id(environ)
    if emp_id is None:
        raise ValueError("Authentication required: X-Employee-ID header missing")

    role = get_employee_role(emp_id)
    if not role:
        raise ValueError("Employee not found")

    if permission not in ROLE_PERMISSIONS.get(role, set()):
        raise ValueError(f"Role '{role}' lacks permission '{permission}'")

    return emp_id


def require_role(environ: dict[str, Any], allowed_roles: set[str]) -> int:
    """Convenience: check if role is in allowed set.

    Args:
        environ: WSGI environ dict
        allowed_roles: Set of role strings (e.g., {"recruiter", "hr_manager"})

    Returns:
        Employee ID if authorized

    Raises:
        ValueError: If not authenticated or role not allowed
    """
    emp_id = extract_employee_id(environ)
    if emp_id is None:
        raise ValueError("Authentication required: X-Employee-ID header missing")

    role = get_employee_role(emp_id)
    if not role:
        raise ValueError("Employee not found")

    if role not in allowed_roles:
        raise ValueError(f"Role '{role}' not authorized. Allowed: {', '.join(allowed_roles)}")

    return emp_id


# Decorator for route handlers (optional, for future modularization)
def require_permission(permission: str):
    """Decorator factory for permission checking.

    Usage:
        @require_permission("vacancies:write")
        def handle_create_vacancy(environ, start_response):
            ...
    """
    def decorator(handler):
        def wrapper(environ, start_response):
            try:
                check_permission(environ, permission)
            except ValueError as e:
                from ..app import json_response, respond
                return respond(start_response, *json_response("403 Forbidden", {"error": str(e)}))
            return handler(environ, start_response)
        return wrapper
    return decorator


# Backward compatibility
def check_rbac(environ: dict[str, Any], allowed_roles: set[str]) -> Optional[int]:
    """Legacy function for backward compatibility with app.py.

    Returns employee_id if authorized, None if not authenticated,
    raises ValueError if forbidden.
    """
    try:
        return require_role(environ, allowed_roles)
    except ValueError as e:
        if "Authentication required" in str(e):
            return None
        raise