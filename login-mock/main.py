"""Simulador de la API del login institucional (contrato en docs/05-api.md).

Solo para la entrega con datos sintéticos. La contraseña de demo sale de LOGIN_MOCK_PASSWORD.
"""

import hmac
import os

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Login institucional (mock)")

USUARIOS = {
    "operador1": ("Operador Uno", "OPERADOR"),
    "operador2": ("Operador Dos", "OPERADOR"),
    "supervisor1": ("Supervisora Uno", "SUPERVISOR"),
    "referente1": ("Referente SIA", "REFERENTE"),
    "admin1": ("Administración", "ADMIN"),
    "auditor1": ("Auditoría", "AUDITOR"),
}


class Credenciales(BaseModel):
    usuario: str
    password: str


@app.post("/auth/login")
def login(c: Credenciales):
    password = os.environ.get("LOGIN_MOCK_PASSWORD")
    if (
        not password
        or c.usuario not in USUARIOS
        or not hmac.compare_digest(c.password.encode(), password.encode())
    ):
        raise HTTPException(status_code=401, detail="Credenciales inválidas")
    nombre, rol = USUARIOS[c.usuario]
    return {"id_login": c.usuario, "nombre": nombre, "rol": rol}


@app.get("/auth/usuarios/{id_login}/estado")
def estado(id_login: str):
    return {"activo": id_login in USUARIOS}
