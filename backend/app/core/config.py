"""Configuración de la aplicación (pydantic-settings).

Reglas:
- `SECRET_KEY` y `DATABASE_URL` no tienen valor por defecto: sin ellas la app no arranca.
- Se rechazan placeholders (`CAMBIAR`, `dev-inseguro`) y claves de menos de 32 caracteres.
- Los secretos se guardan como `SecretStr` (no aparecen en `repr`, logs ni trazas) y los errores
  de validación nunca incluyen el valor recibido (`hide_input_in_errors` + `ConfigError`).
- Los defaults de IA coinciden con `.env.example` (ADR-003).
"""

import ipaddress
import re
from functools import lru_cache
from pathlib import Path, PurePosixPath

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LONGITUD_MINIMA_SECRET_KEY = 32
# Raíz del backend (…/backend): ARCHIVOS_DIR nunca puede quedar dentro del código fuente.
_RAIZ_BACKEND = Path(__file__).resolve().parents[2]
PLACEHOLDERS_INSEGUROS = ("CAMBIAR", "dev-inseguro")

# Rate limit (T-25, ADR-017): formato `N/second|minute|hour` (como RATE_LIMIT_SUGERENCIAS=10/minute).
_LIMITE = re.compile(r"^\s*(\d{1,6})\s*/\s*(second|minute|hour)\s*$", re.IGNORECASE)
_SEGUNDOS_POR_UNIDAD = {"second": 1, "minute": 60, "hour": 3600}


def parsear_limite(valor: str) -> tuple[int, int]:
    """`"10/minute"` → `(10, 60)`: cantidad de pedidos y ventana en segundos. Inválido → ValueError."""
    m = _LIMITE.match(valor)
    if not m or int(m.group(1)) < 1:
        raise ValueError("debe tener el formato N/second, N/minute o N/hour con N ≥ 1 (p. ej. 10/minute).")
    return int(m.group(1)), _SEGUNDOS_POR_UNIDAD[m.group(2).lower()]


def parsear_redes(valor: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """Lista de IPs o redes CIDR separadas por coma (vacía = no se confía en ningún proxy)."""
    partes = [p.strip() for p in valor.split(",") if p.strip()]
    try:
        return tuple(ipaddress.ip_network(p, strict=False) for p in partes)
    except ValueError:
        raise ValueError("debe ser una lista de IPs o redes CIDR separadas por coma.") from None


class ConfigError(RuntimeError):
    """Configuración inválida al arrancar. El mensaje es apto para mostrar (no contiene valores)."""


def _contiene_placeholder(valor: str) -> str | None:
    for p in PLACEHOLDERS_INSEGUROS:
        if p.lower() in valor.lower():
            return p
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    database_url: SecretStr
    secret_key: SecretStr

    ollama_url: str = "http://ollama:11434"
    ia_modelo_llm: str = "qwen2.5:3b-instruct"
    ia_modelo_emb: str = "bge-m3"
    ia_timeout_s: float = Field(default=8.5, gt=0)
    # Mismo valor que el tope del contenedor (docker-compose): 0 = sin límite.
    ia_cpus: float = Field(default=0, ge=0)
    ia_cb_fallos: int = Field(default=3, ge=1)
    ia_cb_open_s: int = Field(default=60, ge=1)

    log_level: str = "INFO"

    # Login institucional (docs/05 "API del login institucional") y sesión (docs/07, T-08).
    login_api_url: str = "http://login-mock:8001"
    login_timeout_s: float = Field(default=3.0, gt=0, le=10)
    # Secure=false solo para desarrollo local en http://localhost; en producción siempre true.
    sesion_cookie_secure: bool = True
    sesion_inactividad_min: int = Field(default=30, ge=1, le=480)
    sesion_revalidacion_min: int = Field(default=15, ge=1, le=120)
    # Si el login institucional no responde al revalidar, la sesión sigue hasta este margen extra
    # (sin revalidación exitosa durante revalidación + gracia → 503 EX-04).
    sesion_revalidacion_gracia_min: int = Field(default=15, ge=0, le=120)

    # Originales de documentación (docs/06: ARCHIVOS_DIR/{documento_id}/{version_id}.{ext}).
    # Volumen `archivos` en docker-compose; nunca dentro del repo.
    archivos_dir: Path = Path("/data/archivos")

    # Rate limit en memoria del proceso (T-25, ADR-017; docs/07 OWASP API4/LLM10).
    rate_limit_sugerencias: str = "10/minute"  # por usuario, POST /consultas/{id}/sugerencias (docs/05)
    rate_limit_login_ip: str = "30/minute"  # por IP de origen, POST /sesion
    rate_limit_login_usuario: str = "5/minute"  # por usuario tipeado, POST /sesion (fuerza bruta)
    rate_limit_escrituras: str = "60/minute"  # por usuario, toda escritura autenticada
    # Proxies cuyo X-Forwarded-For se acepta para conocer la IP real (Caddy en la red de Compose).
    # Solo es seguro porque el backend no publica puertos: nadie más que el proxy le habla.
    proxies_confiables: str = "127.0.0.1/32,::1/128,172.16.0.0/12"

    # Swagger (/api/docs y /api/openapi.json): apagado por defecto; solo para desarrollo o evidencia.
    api_docs_habilitada: bool = False

    @field_validator("secret_key")
    @classmethod
    def _validar_secret_key(cls, v: SecretStr) -> SecretStr:
        valor = v.get_secret_value()
        if p := _contiene_placeholder(valor):
            raise ValueError(
                f"SECRET_KEY contiene el valor de ejemplo '{p}'. "
                "Generá una clave aleatoria (p. ej. `openssl rand -hex 32`) y cargala en .env."
            )
        if len(valor) < LONGITUD_MINIMA_SECRET_KEY:
            raise ValueError(
                f"SECRET_KEY debe tener al menos {LONGITUD_MINIMA_SECRET_KEY} caracteres "
                "(p. ej. `openssl rand -hex 32`)."
            )
        return v

    @field_validator("database_url")
    @classmethod
    def _validar_database_url(cls, v: SecretStr) -> SecretStr:
        valor = v.get_secret_value()
        if p := _contiene_placeholder(valor):
            raise ValueError(
                f"DATABASE_URL contiene el valor de ejemplo '{p}'. "
                "Reemplazá la contraseña por la real (debe coincidir con DB_PASSWORD)."
            )
        if not valor.startswith("postgresql"):
            raise ValueError("DATABASE_URL debe ser una URL de PostgreSQL (postgresql+psycopg://...).")
        return v

    @field_validator("archivos_dir")
    @classmethod
    def _validar_archivos_dir(cls, v: Path) -> Path:
        # Se acepta una ruta absoluta del sistema actual o una POSIX (/data/archivos en el contenedor).
        if not (v.is_absolute() or PurePosixPath(v.as_posix()).is_absolute()):
            raise ValueError("ARCHIVOS_DIR debe ser una ruta absoluta (p. ej. /data/archivos).")
        resuelta = v.resolve()
        raices = [_RAIZ_BACKEND]
        if (_RAIZ_BACKEND.parent / ".git").exists():
            raices.append(_RAIZ_BACKEND.parent)
        if any(resuelta == r or r in resuelta.parents for r in raices):
            raise ValueError(
                "ARCHIVOS_DIR no puede estar dentro del repositorio (usar el volumen /data/archivos)."
            )
        return v

    @field_validator("login_api_url")
    @classmethod
    def _validar_login_api_url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("LOGIN_API_URL debe ser una URL http(s) (p. ej. http://login-mock:8001).")
        return v.rstrip("/")

    @field_validator(
        "rate_limit_sugerencias", "rate_limit_login_ip", "rate_limit_login_usuario", "rate_limit_escrituras"
    )
    @classmethod
    def _validar_rate_limit(cls, v: str) -> str:
        parsear_limite(v)
        return v.strip().lower()

    @field_validator("proxies_confiables")
    @classmethod
    def _validar_proxies(cls, v: str) -> str:
        parsear_redes(v)
        return v

    @field_validator("log_level")
    @classmethod
    def _validar_log_level(cls, v: str) -> str:
        nivel = v.upper()
        if nivel not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL debe ser DEBUG, INFO, WARNING, ERROR o CRITICAL.")
        return nivel


def _mensaje_config(exc: ValidationError) -> str:
    """Arma un mensaje en español sin incluir los valores recibidos."""
    lineas = []
    for err in exc.errors(include_input=False, include_url=False):
        campo = ".".join(str(p) for p in err.get("loc", ())).upper() or "CONFIGURACIÓN"
        if err.get("type") == "missing":
            lineas.append(f"- {campo}: falta definir la variable de entorno (ver .env.example).")
        else:
            msg = str(err.get("msg", "valor inválido")).removeprefix("Value error, ")
            lineas.append(f"- {campo}: {msg}")
    return "Configuración inválida, la aplicación no puede arrancar:\n" + "\n".join(lineas)


def cargar_settings(**kwargs: object) -> Settings:
    """Construye `Settings` traduciendo los errores a `ConfigError` (sin valores ni trazas de pydantic)."""
    try:
        return Settings(**kwargs)  # type: ignore[arg-type]
    except ValidationError as exc:
        raise ConfigError(_mensaje_config(exc)) from None


@lru_cache
def get_settings() -> Settings:
    return cargar_settings()
