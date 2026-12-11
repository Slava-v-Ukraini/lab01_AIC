import os
import socket
import time
from contextlib import asynccontextmanager, closing

import psycopg2
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

DATABASE_URL = os.environ["DATABASE_URL"]

# ЛР3: ім'я репліки з hostname контейнера + версія релізу для /health і k6.
RELEASE = os.environ.get("RELEASE", "v1")
INSTANCE_ID = os.environ.get("INSTANCE_ID") or os.environ.get("HOSTNAME") or socket.gethostname()


class VacancyIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)


def get_conn():
    # connect_timeout: щоб запит не висів, якщо БД недоступна
    return psycopg2.connect(DATABASE_URL, connect_timeout=2)


def query(sql, params=(), fetch="one"):
    """Одне з'єднання на запит; commit/rollback + гарантоване закриття."""
    with closing(get_conn()) as conn:
        with conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                if fetch == "one":
                    return cur.fetchone()
                if fetch == "all":
                    return cur.fetchall()


def init_db(retries=15):
    """Чекаємо на PostgreSQL (у docker compose він стартує не миттєво)."""
    for _ in range(retries):
        try:
            query(
                "CREATE TABLE IF NOT EXISTS vacancies ("
                "id SERIAL PRIMARY KEY, title VARCHAR(255) NOT NULL)",
                fetch=None,
            )
            return
        except psycopg2.OperationalError:
            time.sleep(1)
    raise RuntimeError("PostgreSQL недоступний")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Vacancies API", lifespan=lifespan)


# ЛР3: заголовок X-Instance-ID на КОЖНІЙ відповіді (якій репліці обробила запит).
@app.middleware("http")
async def add_instance_id_header(request, call_next):
    response = await call_next(request)
    response.headers["X-Instance-ID"] = INSTANCE_ID
    return response


@app.exception_handler(psycopg2.OperationalError)
async def db_unavailable(request, exc):
    return JSONResponse(status_code=503, content={"error": "database_unavailable"})


def to_dict(row):
    return {"id": row[0], "title": row[1]}


@app.get("/health")
def health():
    """ЛР3: liveness — 200 без звернення до БД; status/instance/release для k6."""
    return {"status": "ok", "instance": INSTANCE_ID, "release": RELEASE}


@app.get("/ready")
def ready():
    """ЛР3: readiness — 200, якщо БД доступна; 503, якщо ні."""
    try:
        query("SELECT 1")
        return {"status": "ok", "db": "up"}
    except psycopg2.Error:
        return JSONResponse(status_code=503, content={"status": "degraded", "db": "down"})


@app.post("/api/v1/vacancies", status_code=201)
def create_vacancy(vacancy: VacancyIn):
    row = query(
        "INSERT INTO vacancies (title) VALUES (%s) RETURNING id, title",
        (vacancy.title,),
    )
    return to_dict(row)


@app.get("/api/v1/vacancies/{vacancy_id}")
def get_vacancy(vacancy_id: int):
    row = query("SELECT id, title FROM vacancies WHERE id = %s", (vacancy_id,))
    if row is None:
        raise HTTPException(status_code=404, detail="vacancy_not_found")
    return to_dict(row)


@app.put("/api/v1/vacancies/{vacancy_id}")
def update_vacancy(vacancy_id: int, vacancy: VacancyIn):
    row = query(
        "UPDATE vacancies SET title = %s WHERE id = %s RETURNING id, title",
        (vacancy.title, vacancy_id),
    )
    if row is None:
        raise HTTPException(status_code=404, detail="vacancy_not_found")
    return to_dict(row)


@app.get("/api/v1/vacancies")
def search_vacancies(q: str = Query("", max_length=100), limit: int = Query(20, ge=1, le=100)):
    """Пошук ?q=слово — регістронезалежний підрядок у title (ILIKE)."""
    rows = query(
        "SELECT id, title FROM vacancies WHERE title ILIKE %s ORDER BY id DESC LIMIT %s",
        (f"%{q}%", limit),
        fetch="all",
    )
    return [to_dict(r) for r in rows]