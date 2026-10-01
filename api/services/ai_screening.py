"""AIScreeningModule — <<control>> for resume-vacancy match scoring.

Educational stub using keyword overlap. In production, integrate ML model.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# Add api directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))
from app import get_db


class AIScreeningModule:
    """Control service for AI-powered resume screening.

    Stereotype: <<control>> — encapsulates business logic for match scoring.
    """

    def __init__(self):
        self.model_version = os.environ.get("AI_MODEL_VERSION", "lab01-keyword-v1")

    def analyze_match(self, resume_id: int, vacancy_id: int) -> float:
        """Analyze match between resume and vacancy.

        Args:
            resume_id: Resume primary key
            vacancy_id: Vacancy primary key

        Returns:
            Match score between 0.0 and 1.0

        Raises:
            ValueError: If resume or vacancy not found
        """
        with get_db() as conn, conn.cursor() as cur:
            # Fetch resume skills and vacancy requirements
            cur.execute("SELECT skills_text FROM resumes WHERE id = %s", (resume_id,))
            resume = cur.fetchone()
            if not resume:
                raise ValueError(f"Resume {resume_id} not found")

            cur.execute("SELECT requirements FROM vacancies WHERE id = %s", (vacancy_id,))
            vacancy = cur.fetchone()
            if not vacancy:
                raise ValueError(f"Vacancy {vacancy_id} not found")

            skills_text = resume["skills_text"] or ""
            requirements = vacancy["requirements"] or ""

            # Calculate keyword overlap score
            score, details = self._calculate_keyword_overlap(skills_text, requirements)

            # Update resume with score
            cur.execute(
                """
                UPDATE resumes
                SET match_score = %s, review_status = 'screening', scored_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (score, resume_id)
            )

            # Log screening
            cur.execute(
                """
                INSERT INTO ai_screenings (resume_id, vacancy_id, model_version, match_score, details)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (resume_id, vacancy_id, self.model_version, score, json.dumps(details))
            )

        return score

    def _calculate_keyword_overlap(self, skills_text: str, requirements: str) -> tuple[float, dict]:
        """Calculate match score based on keyword overlap.

        Simple algorithm: extract keywords from both texts, compute Jaccard similarity.
        """
        # Normalize and extract keywords (alphanumeric sequences, 2+ chars)
        def extract_keywords(text: str) -> set[str]:
            words = re.findall(r"\b[a-zA-Zа-яА-Я0-9]{2,}\b", text.lower())
            # Filter out common stop words
            stop_words = {"and", "or", "with", "the", "for", "from", "with", "і", "та", "або", "з", "для", "в", "на", "по", "до", "від", "про", "як", "що", "це", "є", "бути", "мати", "робити", "здатний", "досвід", "робота", "праця", "досвіду"}
            return {w for w in words if w not in stop_words and len(w) > 2}

        skills_keywords = extract_keywords(skills_text)
        req_keywords = extract_keywords(requirements)

        if not req_keywords:
            return 0.5, {"method": "keyword_overlap", "skills_keywords": list(skills_keywords), "req_keywords": list(req_keywords), "note": "no_requirements"}

        # Jaccard similarity: intersection / union
        intersection = skills_keywords & req_keywords
        union = skills_keywords | req_keywords
        jaccard = len(intersection) / len(union) if union else 0.0

        # Boost score slightly for educational demo (0.0-1.0)
        score = min(1.0, jaccard + 0.15)

        details = {
            "method": "keyword_overlap_jaccard",
            "skills_keywords_count": len(skills_keywords),
            "requirements_keywords_count": len(req_keywords),
            "intersection_count": len(intersection),
            "union_count": len(union),
            "jaccard_similarity": round(jaccard, 3),
            "boosted_score": round(score, 3),
            "matched_keywords": sorted(list(intersection)),
        }

        return score, details

    def batch_screen(self, vacancy_id: int) -> list[dict]:
        """Screen all pending resumes for a vacancy.

        Returns list of {resume_id, candidate_id, match_score, details}
        """
        results = []
        with get_db() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.id, r.candidate_id FROM resumes r
                JOIN applications a ON r.id = a.resume_id
                WHERE r.vacancy_id = %s AND r.review_status = 'pending'
                """,
                (vacancy_id,)
            )
            resumes = cur.fetchall()

        for resume in resumes:
            try:
                score = self.analyze_match(resume["id"], vacancy_id)
                results.append({
                    "resume_id": resume["id"],
                    "candidate_id": resume["candidate_id"],
                    "match_score": score,
                })
            except Exception as e:
                results.append({
                    "resume_id": resume["id"],
                    "candidate_id": resume["candidate_id"],
                    "error": str(e),
                })

        return results


# Singleton instance
ai_screening = AIScreeningModule()