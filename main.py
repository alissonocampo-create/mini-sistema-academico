from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Annotated

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("ACADEMICO_DB_PATH", BASE_DIR / "academico.db"))
STATIC_DIR = BASE_DIR / "static"
TOKEN_DURATION_SECONDS = 8 * 60 * 60

app = FastAPI(
    title="Mini API Académica",
    description="API didáctica con login, SQLite y tres tablas académicas.",
    version="1.0.0",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

security = HTTPBearer(auto_error=False)
active_tokens: dict[str, dict[str, object]] = {}


class LoginRequest(BaseModel):
    usuario: str = Field(min_length=3, max_length=30)
    contrasena: str = Field(min_length=4, max_length=100)


class EstudianteCreate(BaseModel):
    cuenta: str = Field(min_length=4, max_length=20)
    nombre: str = Field(min_length=3, max_length=100)
    correo: str = Field(min_length=5, max_length=120)


class AsignaturaCreate(BaseModel):
    codigo: str = Field(min_length=3, max_length=20)
    nombre: str = Field(min_length=3, max_length=100)
    unidades_valorativas: int = Field(ge=1, le=10)


class MatriculaCreate(BaseModel):
    estudiante_id: int = Field(gt=0)
    asignatura_id: int = Field(gt=0)
    periodo: str = Field(min_length=3, max_length=30)
    nota: float = Field(ge=0, le=100)


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def hash_password(password: str, salt: str | None = None) -> str:
    salt_value = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_value), 200_000
    ).hex()
    return f"{salt_value}${digest}"


def verify_password(password: str, stored_value: str) -> bool:
    try:
        salt, expected_digest = stored_value.split("$", 1)
    except ValueError:
        return False
    actual_digest = hash_password(password, salt).split("$", 1)[1]
    return secrets.compare_digest(actual_digest, expected_digest)


def init_database() -> None:
    with get_connection() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario TEXT NOT NULL UNIQUE,
                contrasena_hash TEXT NOT NULL,
                nombre TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS estudiantes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cuenta TEXT NOT NULL UNIQUE,
                nombre TEXT NOT NULL,
                correo TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS asignaturas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codigo TEXT NOT NULL UNIQUE,
                nombre TEXT NOT NULL,
                unidades_valorativas INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS matriculas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                estudiante_id INTEGER NOT NULL,
                asignatura_id INTEGER NOT NULL,
                periodo TEXT NOT NULL,
                nota REAL NOT NULL CHECK (nota BETWEEN 0 AND 100),
                FOREIGN KEY (estudiante_id) REFERENCES estudiantes(id),
                FOREIGN KEY (asignatura_id) REFERENCES asignaturas(id),
                UNIQUE (estudiante_id, asignatura_id, periodo)
            );
            """
        )

        user_count = connection.execute(
            "SELECT COUNT(*) AS total FROM usuarios"
        ).fetchone()["total"]
        if user_count == 0:
            connection.execute(
                "INSERT INTO usuarios (usuario, contrasena_hash, nombre) VALUES (?, ?, ?)",
                ("admin", hash_password("admin123"), "Administrador académico"),
            )

        student_count = connection.execute(
            "SELECT COUNT(*) AS total FROM estudiantes"
        ).fetchone()["total"]
        if student_count == 0:
            connection.executemany(
                "INSERT INTO estudiantes (cuenta, nombre, correo) VALUES (?, ?, ?)",
                [
                    ("20260001", "Ana Martínez", "ana@ejemplo.edu"),
                    ("20260002", "Carlos López", "carlos@ejemplo.edu"),
                    ("20260003", "Diana Mejía", "diana@ejemplo.edu"),
                ],
            )

        subject_count = connection.execute(
            "SELECT COUNT(*) AS total FROM asignaturas"
        ).fetchone()["total"]
        if subject_count == 0:
            connection.executemany(
                "INSERT INTO asignaturas (codigo, nombre, unidades_valorativas) VALUES (?, ?, ?)",
                [
                    ("IS-210", "Programación II", 4),
                    ("IS-211", "Estructura de Datos", 4),
                    ("IS-310", "Base de Datos I", 4),
                ],
            )

        enrollment_count = connection.execute(
            "SELECT COUNT(*) AS total FROM matriculas"
        ).fetchone()["total"]
        if enrollment_count == 0:
            connection.executemany(
                """
                INSERT INTO matriculas
                    (estudiante_id, asignatura_id, periodo, nota)
                VALUES (?, ?, ?, ?)
                """,
                [
                    (1, 1, "III PAC 2026", 88),
                    (1, 2, "III PAC 2026", 92),
                    (2, 1, "III PAC 2026", 79),
                    (3, 3, "III PAC 2026", 95),
                ],
            )


def require_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(security)
    ],
) -> dict[str, object]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Debe iniciar sesión.",
        )

    session = active_tokens.get(credentials.credentials)
    if session is None or float(session["expires_at"]) < time.time():
        active_tokens.pop(credentials.credentials, None)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La sesión no es válida o ha vencido.",
        )
    return session


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, object]]:
    return [dict(row) for row in rows]


@app.get("/", include_in_schema=False)
def frontend() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/salud")
def health_check() -> dict[str, str]:
    return {"estado": "ok", "mensaje": "Mini API Académica funcionando"}


@app.post("/api/login")
def login(data: LoginRequest) -> dict[str, object]:
    with get_connection() as connection:
        user = connection.execute(
            "SELECT * FROM usuarios WHERE usuario = ?", (data.usuario,)
        ).fetchone()

    if user is None or not verify_password(data.contrasena, user["contrasena_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos.",
        )

    token = secrets.token_urlsafe(32)
    active_tokens[token] = {
        "id": user["id"],
        "usuario": user["usuario"],
        "nombre": user["nombre"],
        "expires_at": time.time() + TOKEN_DURATION_SECONDS,
    }
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": {"id": user["id"], "nombre": user["nombre"]},
    }


@app.post("/api/logout")
def logout(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(security)
    ],
) -> dict[str, str]:
    if credentials:
        active_tokens.pop(credentials.credentials, None)
    return {"mensaje": "Sesión cerrada."}


@app.get("/api/estudiantes")
def list_students(_: Annotated[dict[str, object], Depends(require_user)]):
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT id, cuenta, nombre, correo FROM estudiantes ORDER BY id"
        ).fetchall()
    return rows_to_dicts(rows)


@app.post("/api/estudiantes", status_code=status.HTTP_201_CREATED)
def create_student(
    data: EstudianteCreate,
    _: Annotated[dict[str, object], Depends(require_user)],
):
    try:
        with get_connection() as connection:
            cursor = connection.execute(
                "INSERT INTO estudiantes (cuenta, nombre, correo) VALUES (?, ?, ?)",
                (data.cuenta, data.nombre, data.correo),
            )
            new_id = cursor.lastrowid
            row = connection.execute(
                "SELECT id, cuenta, nombre, correo FROM estudiantes WHERE id = ?",
                (new_id,),
            ).fetchone()
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="Cuenta o correo duplicado.") from error
    return dict(row)


@app.get("/api/asignaturas")
def list_subjects(_: Annotated[dict[str, object], Depends(require_user)]):
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, codigo, nombre, unidades_valorativas
            FROM asignaturas ORDER BY id
            """
        ).fetchall()
    return rows_to_dicts(rows)


@app.post("/api/asignaturas", status_code=status.HTTP_201_CREATED)
def create_subject(
    data: AsignaturaCreate,
    _: Annotated[dict[str, object], Depends(require_user)],
):
    try:
        with get_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO asignaturas (codigo, nombre, unidades_valorativas)
                VALUES (?, ?, ?)
                """,
                (data.codigo, data.nombre, data.unidades_valorativas),
            )
            new_id = cursor.lastrowid
            row = connection.execute(
                """
                SELECT id, codigo, nombre, unidades_valorativas
                FROM asignaturas WHERE id = ?
                """,
                (new_id,),
            ).fetchone()
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="Código de asignatura duplicado.") from error
    return dict(row)


@app.get("/api/matriculas")
def list_enrollments(_: Annotated[dict[str, object], Depends(require_user)]):
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT
                m.id,
                e.cuenta,
                e.nombre AS estudiante,
                a.codigo,
                a.nombre AS asignatura,
                m.periodo,
                m.nota
            FROM matriculas AS m
            INNER JOIN estudiantes AS e ON e.id = m.estudiante_id
            INNER JOIN asignaturas AS a ON a.id = m.asignatura_id
            ORDER BY m.id
            """
        ).fetchall()
    return rows_to_dicts(rows)


@app.post("/api/matriculas", status_code=status.HTTP_201_CREATED)
def create_enrollment(
    data: MatriculaCreate,
    _: Annotated[dict[str, object], Depends(require_user)],
):
    try:
        with get_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO matriculas
                    (estudiante_id, asignatura_id, periodo, nota)
                VALUES (?, ?, ?, ?)
                """,
                (
                    data.estudiante_id,
                    data.asignatura_id,
                    data.periodo,
                    data.nota,
                ),
            )
            new_id = cursor.lastrowid
    except sqlite3.IntegrityError as error:
        raise HTTPException(
            status_code=409,
            detail="Revise los identificadores o evite una matrícula duplicada.",
        ) from error
    return {"id": new_id, **data.model_dump()}


init_database()


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=False)
