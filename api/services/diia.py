"""DiiaIntegrationService — <<boundary>> adapter for Diia.gov.ua API.

Educational stub. In production, replace with real HTTP calls to Diia API.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# Add api directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from app import get_db


class DiiaIntegrationService:
    """Boundary service for Diia.gov.ua identity verification.

    Stereotype: <<boundary>> — isolates external API dependency.
    """

    def __init__(self):
        self.api_endpoint = os.environ.get("DIIA_API_ENDPOINT", "https://api.diia.gov.ua/v1")
        self.api_key = os.environ.get("DIIA_API_KEY", "mock-key")

    def verify_and_fetch_data(self, identity_number: str) -> dict[str, Any]:
        """Verify identity number via Diia and return verified data.

        Args:
            identity_number: Ukrainian RNOKPP (tax ID) — 10 digits

        Returns:
            Dict with verified data: full_name, identity_number, birth_date, address, etc.

        Raises:
            ValueError: If identity_number invalid or verification fails
        """
        # Validate format (10 digits)
        if not identity_number or not identity_number.isdigit() or len(identity_number) != 10:
            raise ValueError("Invalid identity_number format (must be 10 digits)")

        # MOCK: Simulate Diia API response
        # In production: make HTTP call to self.api_endpoint with auth
        mock_verified_data = {
            "identity_number": identity_number,
            "full_name": self._generate_mock_name(identity_number),
            "birth_date": "1990-01-01",
            "address": "м. Київ, вул. Хрещатик, 1",
            "citizenship": "Україна",
            "document_type": "ID_CARD",
            "verified_at": datetime.utcnow().isoformat() + "Z",
        }

        # Log verification attempt
        self._log_verification(identity_number, True, mock_verified_data, None)

        return mock_verified_data

    def _generate_mock_name(self, identity_number: str) -> str:
        """Generate deterministic mock name from identity number."""
        # Simple hash for consistency
        seed = sum(int(d) for d in identity_number)
        first_names = ["Олександр", "Марія", "Андрій", "Олена", "Дмитро", "Наталія", "Сергій", "Тетяна"]
        last_names = ["Шевченко", "Коваленко", "Бойко", "Мельник", "Шевчук", "Ковальчук", "Петренко", "Бондаренко"]
        return f"{first_names[seed % len(first_names)]} {last_names[(seed * 3) % len(last_names)]}"

    def _log_verification(
        self,
        identity_number: str,
        success: bool,
        verified_data: Optional[dict],
        error_message: Optional[str]
    ) -> None:
        """Log Diia verification to audit table."""
        try:
            # Find candidate by identity_number (if exists)
            with get_db() as conn, conn.cursor() as cur:
                cur.execute("SELECT id FROM candidates WHERE identity_number = %s", (identity_number,))
                candidate = cur.fetchone()
                candidate_id = candidate["id"] if candidate else None

                cur.execute(
                    """
                    INSERT INTO diia_verifications
                        (candidate_id, identity_number, request_payload, response_payload, success, error_message, verified_data)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        candidate_id,
                        identity_number,
                        json.dumps({"identity_number": identity_number}),
                        json.dumps(verified_data) if verified_data else None,
                        success,
                        error_message,
                        json.dumps(verified_data) if verified_data else None,
                    )
                )
        except Exception:
            # Don't let logging break the main flow
            pass


# Singleton instance for easy import
diia_service = DiiaIntegrationService()