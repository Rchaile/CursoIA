"""Tests del módulo auditoría (T-09, RF-23, HU-14).

- Validación (acción en catálogo, detalle sin datos personales) y permisos del router: sin base.
- Integración (misma transacción, solo inserción, listar): requieren `AIMA_TEST_DATABASE_URL`
  apuntando a una base con "test" en el nombre; si no, se saltean. Cada test corre dentro de una
  transacción externa que se revierte al final; la sesión usa `join_transaction_mode=
  "create_savepoint"`, así `session.commit()` cierra un SAVEPOINT y no deja filas (la tabla es de
  solo inserción: no se podrían borrar). Todos los datos son ficticios.
"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import registrar_manejadores
from app.modules.auditoria import router as modulo_router
from app.modules.auditoria import service
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.models import Auditoria
from app.modules.auditoria.schemas import FiltrosAuditoria, Paginacion
from app.modules.auditoria.service import AuditoriaInvalida, registrar, validar_detalle

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
INSUFFICIENT_PRIVILEGE = "42501"

# Datos personales ficticios (solo para probar el rechazo).
DNI_FICTICIO = "30111222"
DNI_CON_PUNTOS = "30.111.222"
CUIL_FICTICIO = "20-30111222-7"
EMAIL_FICTICIO = "persona.ficticia@ejemplo.test"


# ============================================================================ sin base
def test_catalogo_contiene_solo_acciones_documentadas():
    assert {a.value for a in Accion} == {
        "ACCESO_DENEGADO",
        "LOGIN_SERVICIO_NO_DISPONIBLE",
        "DOCUMENTO_CREADO",
        "VERSION_CARGADA",
        "VERSION_DADA_DE_BAJA",
        "VERSION_PROCESADA",
        "VERSION_REINTENTADA",
        "LOGIN_OK",
        "LOGIN_FALLIDO",
        "LOGOUT",
        "CONSULTA_REGISTRADA",
        "CONSULTA_ESTADO_CAMBIADO",
        "CONSULTA_MODIFICADA",
        "SUGERENCIA_GENERADA",
        "SUGERENCIA_NO_GENERADA",
        "SUGERENCIA_ACEPTADA",
        "SUGERENCIA_DESCARTADA",
        "ANONIMIZACION_REVISADA",
        "CONSULTA_DERIVADA",
        "RETORNO_NIVEL2_REGISTRADO",
        "RESPUESTA_REGISTRADA",
        "CONSULTA_CERRADA",
        "CONSULTA_REABIERTA",
        "CONOCIMIENTO_PROPUESTO",
        "CONOCIMIENTO_APROBADO",
        "CONOCIMIENTO_RECHAZADO",
        "CONOCIMIENTO_INDEXADO",
        "CONOCIMIENTO_DADO_DE_BAJA",
    }


def test_accion_fuera_de_catalogo_falla_sin_tocar_la_base():
    sesion = MagicMock()
    with pytest.raises(AuditoriaInvalida):
        registrar(sesion, accion="BORRAR_TODO")
    sesion.add.assert_not_called()
    sesion.flush.assert_not_called()


def test_registrar_no_hace_commit():
    sesion = MagicMock()
    registrar(
        sesion, accion=Accion.ACCESO_DENEGADO, usuario_id=uuid.uuid4(), detalle={"motivo_codigo": "AJENO"}
    )
    sesion.add.assert_called_once()
    sesion.flush.assert_called_once()
    sesion.commit.assert_not_called()
    fila = sesion.add.call_args.args[0]
    assert fila.accion == "ACCESO_DENEGADO"
    assert fila.valor_nuevo == {"motivo_codigo": "AJENO"}


@pytest.mark.parametrize(
    "detalle",
    [
        {"motivo_codigo": DNI_FICTICIO},
        {"motivo_codigo": DNI_CON_PUNTOS},
        {"motivo_codigo": CUIL_FICTICIO},
        {"motivo_codigo": EMAIL_FICTICIO},
        {"motivo_codigo": "123456/01"},  # N.º de afiliado (formato sintético de docs/07)
        {"motivo_codigo": "texto libre de una consulta"},
        {"cantidad": 30111222},
        {"ruta": f"/api/v1/consultas/{DNI_FICTICIO}"},
        {"motivo_codigo": ["OK", DNI_FICTICIO]},
        {"motivo_codigo": {"anidado": "NO"}},
        {"texto_original": "X"},
        {"dni": "X"},
        {"motivo_codigo": "A" * 201},
    ],
)
def test_detalle_con_datos_personales_o_no_permitidos_falla(detalle):
    with pytest.raises(AuditoriaInvalida) as exc:
        validar_detalle(detalle)
    # El mensaje nunca repite el valor rechazado.
    for prohibido in (DNI_FICTICIO, "30.111.222", EMAIL_FICTICIO, "123456/01"):
        assert prohibido not in str(exc.value)


def test_registrar_con_dni_en_detalle_falla_sin_tocar_la_base():
    sesion = MagicMock()
    with pytest.raises(AuditoriaInvalida):
        registrar(sesion, accion=Accion.ACCESO_DENEGADO, detalle={"motivo_codigo": DNI_FICTICIO})
    sesion.add.assert_not_called()


@pytest.mark.parametrize("entidad_id", [DNI_FICTICIO, EMAIL_FICTICIO, 30111222])
def test_entidad_id_con_dato_personal_falla(entidad_id):
    with pytest.raises(AuditoriaInvalida):
        registrar(MagicMock(), accion=Accion.ACCESO_DENEGADO, entidad="consulta", entidad_id=entidad_id)


def test_clave_motivo_de_texto_libre_ya_no_existe():
    # El texto libre nunca va a auditoría: solo `motivo_codigo` (código de catálogo).
    with pytest.raises(AuditoriaInvalida):
        validar_detalle({"motivo": "AJENO"})
    assert validar_detalle({"motivo_codigo": "NO_PERTENECE"}) == {"motivo_codigo": "NO_PERTENECE"}


@pytest.mark.parametrize("valor", [30111222.0, -30111222.0, 1_000_000.0, 30.111222, 3011122.2, 0.1 + 0.2])
def test_float_con_tope_y_digitos_significativos(valor):
    with pytest.raises(AuditoriaInvalida) as exc:
        validar_detalle({"cantidad": valor})
    assert "30111222" not in str(exc.value) and "111222" not in str(exc.value)


@pytest.mark.parametrize("valor", [0.0, 1.5, -2.25, 999_999.0, 12.5, 1e-20])
def test_float_chico_se_acepta(valor):
    assert validar_detalle({"cantidad": valor}) == {"cantidad": valor}


@pytest.mark.parametrize(
    "valor",
    [
        "30/111/222",
        "30:111:222",
        "30_111_222",
        "20_301_11222_7",
        "30-111-222",
        "30.111_222",
        "30/:111_-222",
        "381-455-6677",
        "X30_111_222Y",
        "30111222\n",
    ],
)
def test_dni_con_cualquier_separador_del_alfabeto_rechazado(valor):
    with pytest.raises(AuditoriaInvalida) as exc:
        validar_detalle({"motivo_codigo": valor})
    assert valor.strip() not in str(exc.value)


@pytest.mark.parametrize("valor", ["OK\n", "OK\r", "\nOK", "OK\n\n"])
def test_string_de_codigo_con_salto_de_linea_rechazado(valor):
    with pytest.raises(AuditoriaInvalida):
        validar_detalle({"motivo_codigo": valor})


@pytest.mark.parametrize("entidad", ["consulta\n", "Consulta", "consulta-x", "", "x" * 51])
def test_entidad_invalida_rechazada(entidad):
    sesion = MagicMock()
    with pytest.raises(AuditoriaInvalida):
        registrar(sesion, accion=Accion.ACCESO_DENEGADO, entidad=entidad)
    sesion.add.assert_not_called()


@pytest.mark.parametrize(
    "valor",
    [
        "2026-12-0330111222",  # fecha pegada a un DNI: el borde (?!\d) impide quitarla
        "302026-12-03",  # dígitos antes de la fecha: el borde (?<!\d) impide quitarla
        "30111222" + "00000000-0000-0000-0000-000000000000",
        "00000000-0000-0000-0000-000000000000" + "30111222",
        "a00000000-0000-0000-0000-0000000000003011122",  # UUID con hex pegado: no se quita
        "3011-12-22",  # año fuera de 19xx/20xx: no es fecha, son 8 dígitos
        "2026-13-01",  # mes inválido
        "2026-12-32",  # día inválido
        "1234-56-78",
    ],
)
def test_fechas_y_uuid_no_sirven_de_escape(valor):
    with pytest.raises(AuditoriaInvalida):
        validar_detalle({"motivo_codigo": valor})


def test_limite_documentado_fecha_real_se_acepta():
    # Caso residual (docstring del servicio): un DNI que casualmente forma una fecha válida de
    # 19xx/20xx (p. ej. 20111222 → "2011-12-22") se acepta como fecha. No se puede distinguir.
    assert validar_detalle({"motivo_codigo": "2011-12-22"}) == {"motivo_codigo": "2011-12-22"}


@pytest.mark.parametrize(
    "ruta",
    [
        "/api/v1/consultas/{u}",
        "/api/v1/consultas/{u}/sugerencias/{u2}",
        "/api/v1/documentos/{u}/versiones/3",
        "/api/v1/reportes/2026-12-03/2026-12-31",
        "/api/v1/consultas/{U}",
        "2026-12-03T10:15:30",
        "{u}:2026-12-03",
    ],
)
def test_rutas_con_uuid_y_fechas_legitimas_se_aceptan(ruta):
    valor = ruta.format(u=uuid.uuid4(), u2=uuid.uuid4(), U=str(uuid.uuid4()).upper())
    assert validar_detalle({"ruta": valor}) == {"ruta": valor}


def test_claves_de_documentacion_numero_version_y_formato():
    # T-12: claves propias para no reutilizar `cantidad`/`codigo` con otro sentido.
    detalle = {"numero_version": 3, "formato": "pdf"}
    assert validar_detalle(detalle) == detalle
    for invalido in ({"numero_version": 30111222}, {"formato": DNI_FICTICIO}, {"formato": "texto libre"}):
        with pytest.raises(AuditoriaInvalida):
            validar_detalle(invalido)


def test_detalle_valido_con_uuid_fecha_y_codigos():
    uid = str(uuid.uuid4())
    detalle = {
        "ruta": f"/api/v1/consultas/{uid}",
        "metodo": "GET",
        "perfil": "OPERADOR",
        "estado": "2026-12-03",
        "cantidad": 3,
        "recurso": ["consulta", "sugerencia"],
        "campo": None,
    }
    assert validar_detalle(detalle) == detalle


def test_ip_invalida_se_guarda_nula():
    sesion = MagicMock()
    registrar(sesion, accion=Accion.LOGIN_SERVICIO_NO_DISPONIBLE, ip="testclient")
    assert sesion.add.call_args.args[0].ip is None


def _app_auditoria() -> FastAPI:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(modulo_router.router, prefix="/api/v1")
    return app


def test_get_auditoria_sin_sesion_es_401():
    with TestClient(_app_auditoria(), raise_server_exceptions=False) as c:
        r = c.get("/api/v1/auditoria")
    assert r.status_code == 401
    assert r.json()["error"]["codigo"] == "NO_AUTENTICADO"


def test_router_de_auditoria_montado_en_main_exige_sesion(client):
    # T-08: montado con require_perfil("AUDITOR"); sin sesión → 401 (antes, 404 por no estar montado).
    r = client.get("/api/v1/auditoria")
    assert r.status_code == 401


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de auditoría con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de auditoría con base")

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
    cfg.attributes["configurar_logging"] = False
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as c:
        trans = c.begin()
        try:
            yield c
        finally:
            trans.rollback()


@pytest.fixture
def sesion(conn: Connection) -> Iterator[Session]:
    s = Session(bind=conn, join_transaction_mode="create_savepoint", autoflush=False)
    try:
        yield s
    finally:
        s.close()


def _contar(conn: Connection, usuario_id: uuid.UUID) -> int:
    return conn.scalar(select(func.count()).select_from(Auditoria).where(Auditoria.usuario_id == usuario_id))


def test_rollback_del_llamador_no_deja_registro(conn, sesion):
    usuario = uuid.uuid4()
    registrar(sesion, accion=Accion.ACCESO_DENEGADO, usuario_id=usuario, entidad="consulta")
    assert _contar(conn, usuario) == 1  # visible dentro de la transacción (flush, sin commit)
    sesion.rollback()
    assert _contar(conn, usuario) == 0


def test_commit_del_llamador_deja_registro(conn, sesion):
    usuario = uuid.uuid4()
    entidad_id = uuid.uuid4()
    registrar(
        sesion,
        accion=Accion.ACCESO_DENEGADO,
        usuario_id=usuario,
        entidad="consulta",
        entidad_id=entidad_id,
        detalle={"motivo_codigo": "NO_PERTENECE", "metodo": "GET"},
        ip="127.0.0.1",
    )
    sesion.commit()
    fila = conn.execute(select(Auditoria).where(Auditoria.usuario_id == usuario)).one()
    assert fila.accion == "ACCESO_DENEGADO"
    assert fila.entidad_id == str(entidad_id)
    assert fila.valor_nuevo == {"motivo_codigo": "NO_PERTENECE", "metodo": "GET"}
    assert str(fila.ip) == "127.0.0.1"
    assert fila.fecha_hora is not None


def test_update_y_delete_de_auditoria_bloqueados(conn, sesion):
    usuario = uuid.uuid4()
    registrar(sesion, accion=Accion.LOGIN_SERVICIO_NO_DISPONIBLE, usuario_id=usuario)
    sesion.commit()
    for sql in (
        "UPDATE auditoria SET accion = 'OTRA' WHERE usuario_id = :u",
        "DELETE FROM auditoria WHERE usuario_id = :u",
    ):
        with pytest.raises(DBAPIError) as exc:
            with conn.begin_nested():
                conn.execute(text(sql), {"u": usuario})
        assert getattr(exc.value.orig, "sqlstate", None) == INSUFFICIENT_PRIVILEGE


def _sembrar(sesion: Session, usuario: uuid.UUID, otro: uuid.UUID) -> datetime:
    """5 filas de `usuario` (una por día) y 1 de `otro`, con fecha_hora explícita."""
    base = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    for i in range(5):
        accion = Accion.ACCESO_DENEGADO if i % 2 == 0 else Accion.LOGIN_SERVICIO_NO_DISPONIBLE
        sesion.add(Auditoria(usuario_id=usuario, accion=accion.value, fecha_hora=base + timedelta(days=i)))
    sesion.add(Auditoria(usuario_id=otro, accion=Accion.ACCESO_DENEGADO.value, fecha_hora=base))
    sesion.flush()
    return base


def test_listar_con_filtros_y_paginacion(sesion):
    usuario, otro = uuid.uuid4(), uuid.uuid4()
    base = _sembrar(sesion, usuario, otro)

    pagina1 = service.listar(sesion, FiltrosAuditoria(usuario=usuario), Paginacion(pagina=1, tamano=2))
    assert pagina1.total == 5
    assert [i.fecha_hora for i in pagina1.items] == [base + timedelta(days=4), base + timedelta(days=3)]
    pagina3 = service.listar(sesion, FiltrosAuditoria(usuario=usuario), Paginacion(pagina=3, tamano=2))
    assert len(pagina3.items) == 1 and pagina3.items[0].fecha_hora == base

    por_accion = service.listar(
        sesion, FiltrosAuditoria(usuario=usuario, accion=Accion.ACCESO_DENEGADO), Paginacion()
    )
    assert por_accion.total == 3
    assert all(i.accion == "ACCESO_DENEGADO" for i in por_accion.items)

    rango = service.listar(
        sesion,
        FiltrosAuditoria(usuario=usuario, desde=base + timedelta(days=1), hasta=base + timedelta(days=3)),
        Paginacion(),
    )
    assert rango.total == 3  # desde y hasta inclusivos

    assert all(i.usuario_id == usuario for i in pagina1.items + por_accion.items + rango.items)


def test_listar_desde_posterior_a_hasta_es_422(sesion):
    from app.core.errors import AppError

    ahora = datetime.now(UTC)
    with pytest.raises(AppError) as exc:
        service.listar(sesion, FiltrosAuditoria(desde=ahora, hasta=ahora - timedelta(days=1)), Paginacion())
    assert exc.value.status_code == 422 and exc.value.campo == "hasta"


def test_get_auditoria_con_perfil_auditor_camino_feliz(sesion):
    usuario, otro = uuid.uuid4(), uuid.uuid4()
    _sembrar(sesion, usuario, otro)
    app = _app_auditoria()

    def _db() -> Iterator[Session]:
        yield sesion

    # Sesión de auditor simulada (el flujo real con cookie está en tests/test_seguridad.py).
    app.dependency_overrides[modulo_router.requerir_auditor] = lambda: None
    app.dependency_overrides[get_db] = _db
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get(
            "/api/v1/auditoria",
            params={"usuario": str(usuario), "accion": "ACCESO_DENEGADO", "pagina": 1, "tamano": 2},
        )
        assert r.status_code == 200
        cuerpo = r.json()
        assert cuerpo["total"] == 3 and cuerpo["pagina"] == 1 and cuerpo["tamano"] == 2
        assert len(cuerpo["items"]) == 2
        assert set(cuerpo["items"][0]) == {
            "id",
            "usuario_id",
            "usuario_nombre",
            "fecha_hora",
            "ip",
            "accion",
            "entidad",
            "entidad_id",
            "valor_anterior",
            "valor_nuevo",
        }

        r = c.get("/api/v1/auditoria", params={"accion": "INVENTADA"})
        assert r.status_code == 422 and r.json()["error"]["campo"] == "accion"
        r = c.get("/api/v1/auditoria", params={"tamano": 1000})
        assert r.status_code == 422


def test_listar_fecha_sola_cubre_el_dia_completo_en_hora_argentina(sesion):
    from datetime import date

    usuario = uuid.uuid4()
    # 2026-12-03 00:00 ART = 03:00 UTC; 23:59:59 ART = 02:59:59 UTC del 4.
    for instante in (
        datetime(2026, 12, 3, 2, 59, 59, tzinfo=UTC),  # 2026-12-02 23:59:59 ART
        datetime(2026, 12, 3, 3, 0, 0, tzinfo=UTC),  # 2026-12-03 00:00 ART
        datetime(2026, 12, 4, 2, 59, 59, tzinfo=UTC),  # 2026-12-03 23:59:59 ART
        datetime(2026, 12, 4, 3, 0, 0, tzinfo=UTC),  # 2026-12-04 00:00 ART
    ):
        sesion.add(Auditoria(usuario_id=usuario, accion=Accion.ACCESO_DENEGADO.value, fecha_hora=instante))
    sesion.flush()

    def total(**kw) -> int:
        return service.listar(sesion, FiltrosAuditoria(usuario=usuario, **kw), Paginacion()).total

    dia = date(2026, 12, 3)
    assert total(desde=dia, hasta=dia) == 2
    assert total(hasta=dia) == 3
    assert total(desde=dia) == 3
    # Por query string: "AAAA-MM-DD" se interpreta como fecha sola; con hora, instante exacto.
    assert FiltrosAuditoria(hasta="2026-12-03").hasta == dia
    assert isinstance(FiltrosAuditoria(hasta="2026-12-03T00:00:00").hasta, datetime)
    assert total(hasta=FiltrosAuditoria(hasta="2026-12-03T00:00:00").hasta) == 2


def test_filtro_fecha_sola_invalida_es_error_de_validacion():
    from pydantic import ValidationError

    for valor in ("2026-02-30", "2026-13-01", "ayer"):
        with pytest.raises(ValidationError):
            FiltrosAuditoria(hasta=valor)
