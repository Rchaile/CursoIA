"""Tests de T-23: bandeja de aprobación, aprobar/rechazar, indexación y uso como `[C#]`.

CP-07 (aprobado se indexa y aparece como `[C1]`; rechazado no), CP-10 (supervisor que aprueba lo propio →
403 + auditoría), HU-06, RF-13/14, CU-04; docs/04, docs/05, docs/06 "Aprendizaje", docs/07.

- Sin base: 401, 403 por perfil (OPERADOR, ADMIN, AUDITOR) con auditoría, CSRF, 422 sin eco.
- Con base (`AIMA_TEST_DATABASE_URL`, nombre con "test"; si no, se saltean): CP-07 completo (aprobación →
  trabajo → worker → `[C1]` en la sugerencia, en `fuentes_citadas` y en el detalle), CP-10, segregación
  por autor y por redactor de la respuesta, transición inválida, carrera (`CONFLICTO_CONCURRENTE`), worker
  con la IA caída (reintento con backoff, circuito abierto, agotado), cita `[C9]` inventada, casos no
  aprobados o rechazados que nunca se recuperan, y ningún DNI sintético en respuestas, auditoría ni logs.

Todos los datos son sintéticos (docs/10).
"""

import math
import os
import uuid
from collections.abc import Iterator, Sequence
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import get_db
from app.core.errors import AppError, registrar_manejadores
from app.gateway_ia import Generacion, IACircuitoAbierto, IATimeout, Mensaje
from app.modules.anonimizacion.service import anonimizar
from app.modules.asistente import service as asistente
from app.modules.conocimiento import router as modulo_router
from app.modules.conocimiento import service
from app.modules.consultas import service as consultas
from app.modules.consultas.schemas import ConsultaCrear
from app.modules.seguridad import deps
from app.modules.seguridad.cookie import NOMBRE_COOKIE
from app.modules.seguridad.schemas import UsuarioAutenticado
from app.recuperador import PgvectorRecuperador
from app.recuperador.pgvector import vector_literal
from app.workers import cola
from app.workers import conocimiento as indexacion
from app.workers.ingesta import TrabajoTomado

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
CSRF = {"X-Requested-With": "XMLHttpRequest"}
DIM = 1024

DNI_SINTETICO = "30.111.222"
DNI_SIN_PUNTOS = "30111222"
SENSIBLES = (DNI_SINTETICO, DNI_SIN_PUNTOS)


def _vec(**ejes: float) -> list[float]:
    v = [0.0] * DIM
    for nombre, valor in ejes.items():
        v[int(nombre[1:])] = valor
    norma = math.sqrt(sum(x * x for x in v))
    return [x / norma for x in v]


Q = _vec(e0=1)


def _usuario(perfil: str) -> UsuarioAutenticado:
    return UsuarioAutenticado(uuid.uuid4(), f"t23_{perfil.lower()}", "Usuario ficticio", perfil, perfil)


def _app(usuario_fn: Any, sesion: Session | None = None) -> FastAPI:
    app = FastAPI()
    registrar_manejadores(app)
    app.include_router(modulo_router.router, prefix="/api/v1")
    if usuario_fn is not None:
        app.dependency_overrides[deps.require_sesion] = usuario_fn
    app.dependency_overrides[get_db] = lambda: sesion
    return app


def _pedidos(c: TestClient, headers: dict[str, str] | None = None) -> list:
    cid = uuid.uuid4()
    return [
        c.get("/api/v1/bandejas/aprobacion", headers=headers),
        c.get(f"/api/v1/conocimiento/{cid}", headers=headers),
        c.post(f"/api/v1/conocimiento/{cid}/aprobar", headers=headers),
        c.post(f"/api/v1/conocimiento/{cid}/rechazar", json={"motivo": "No aplica"}, headers=headers),
    ]


# ============================================================================ sin base
def test_sin_sesion_401_en_todos():
    with TestClient(_app(None), raise_server_exceptions=False) as c:
        assert [r.status_code for r in _pedidos(c, CSRF)] == [401] * 4


@pytest.mark.parametrize("perfil", ["OPERADOR", "ADMIN", "AUDITOR"])
def test_perfil_no_permitido_403_y_audita(monkeypatch, perfil):
    auditados: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(
        deps.service,
        "registrar_acceso_denegado",
        lambda session, usuario, perfiles, metodo, ruta, ip=None: auditados.append(
            (metodo, sorted(perfiles))
        ),
    )
    with TestClient(_app(lambda: _usuario(perfil)), raise_server_exceptions=False) as c:
        respuestas = _pedidos(c, CSRF)
    assert [r.status_code for r in respuestas] == [403] * 4
    assert all(r.json()["error"]["codigo"] == "SIN_PERMISO" for r in respuestas)
    assert [m for m, _ in auditados] == ["GET", "GET", "POST", "POST"]
    assert all(p == ["REFERENTE", "SUPERVISOR"] for _, p in auditados)


def test_csrf_en_escrituras(client):
    cid = uuid.uuid4()
    cookie = {"Cookie": f"{NOMBRE_COOKIE}=valor-cualquiera"}
    respuestas = [
        client.post(f"/api/v1/conocimiento/{cid}/aprobar", headers=cookie),
        client.post(f"/api/v1/conocimiento/{cid}/rechazar", json={"motivo": "x"}, headers=cookie),
    ]
    assert [r.status_code for r in respuestas] == [403, 403]
    assert all(r.json()["error"]["codigo"] == "CSRF_INVALIDO" for r in respuestas)


@pytest.mark.parametrize(
    ("cuerpo", "campo"),
    [
        (None, None),
        ({}, "motivo"),
        ({"motivo": "   "}, "motivo"),
        ({"motivo": f"DNI {DNI_SINTETICO}\x00"}, "motivo"),
        ({"motivo": "a" * 2001}, "motivo"),
        (
            {"motivo": "ok", "extra": DNI_SINTETICO},
            None,
        ),  # campo desconocido: sin eco del nombre (`campo` null)
    ],
)
def test_rechazar_sin_motivo_valido_422_sin_eco(cuerpo, campo):
    with TestClient(_app(lambda: _usuario("SUPERVISOR")), raise_server_exceptions=False) as c:
        r = c.post(f"/api/v1/conocimiento/{uuid.uuid4()}/rechazar", json=cuerpo, headers=CSRF)
    assert r.status_code == 422
    assert r.json()["error"]["campo"] == campo
    assert DNI_SINTETICO not in r.text


def test_bandeja_estado_desconocido_422():
    with TestClient(_app(lambda: _usuario("REFERENTE")), raise_server_exceptions=False) as c:
        r = c.get("/api/v1/bandejas/aprobacion?estado=BORRADO")
    assert r.status_code == 422


def test_transiciones_solo_estados_de_docs04():
    from app.modules.conocimiento.models import EstadoConocimiento as EC

    assert set(service.TRANSICIONES) == set(EC)
    assert service.transicion_valida(EC.PENDIENTE_APROBACION, EC.APROBADA)
    assert service.transicion_valida(EC.PENDIENTE_APROBACION, EC.RECHAZADA)
    assert not service.transicion_valida(EC.RECHAZADA, EC.APROBADA)
    assert not service.transicion_valida(EC.APROBADA, EC.RECHAZADA)


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de T-23 con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de T-23 con base")
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
    cfg.attributes["configurar_logging"] = False
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM conocimiento"))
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


def _id(conn: Connection, sql: str, **p: Any) -> Any:
    return conn.execute(text(sql), p).scalar_one()


def _usuario_db(conn: Connection, perfil: str, nombre: str = "Usuario ficticio") -> UsuarioAutenticado:
    perfil_id = conn.scalar(text("SELECT id FROM perfiles WHERE codigo = :c"), {"c": perfil})
    if perfil_id is None:
        perfil_id = _id(conn, "INSERT INTO perfiles (codigo, nombre) VALUES (:c, :c) RETURNING id", c=perfil)
    login = f"t23_{uuid.uuid4().hex[:8]}"
    uid = _id(
        conn,
        "INSERT INTO usuarios (id_login, nombre, perfil_id) VALUES (:l, :n, :p) RETURNING id",
        l=login,
        n=nombre,
        p=perfil_id,
    )
    return UsuarioAutenticado(uid, login, nombre, perfil, perfil)


def _catalogo(conn: Connection, tipo: str, codigo: str) -> int:
    existente = conn.scalar(
        text("SELECT id FROM catalogos WHERE tipo = :t AND codigo = :c"), {"t": tipo, "c": codigo}
    )
    if existente is not None:
        conn.execute(text("UPDATE catalogos SET activo = true WHERE id = :i"), {"i": existente})
        return existente
    return _id(
        conn,
        "INSERT INTO catalogos (tipo, codigo, nombre) VALUES (:t, :c, :c) RETURNING id",
        t=tipo,
        c=codigo,
    )


@pytest.fixture
def mundo(conn: Connection) -> SimpleNamespace:
    suf = uuid.uuid4().hex[:8].translate(str.maketrans("0123456789", "ghijklmnop"))
    return SimpleNamespace(
        modulo=_id(
            conn,
            "INSERT INTO modulos (codigo, nombre, en_piloto) VALUES (:c, 'SIA', true) RETURNING id",
            c=f"S{suf}",
        ),
        canal=_catalogo(conn, "CANAL", "TELEFONO"),
        area=_catalogo(conn, "AREA", "FILIALES"),
        marca=_catalogo(conn, "MARCA_RESOLUCION", "RESOLUCION_MANUAL"),
        operador=_usuario_db(conn, "OPERADOR", "Operadora Ficticia"),
        operador2=_usuario_db(conn, "OPERADOR"),
        supervisor=_usuario_db(conn, "SUPERVISOR", "Supervisor Ficticio"),
        referente=_usuario_db(conn, "REFERENTE"),
    )


def _consulta(sesion: Session, mundo: SimpleNamespace, texto: str, operador: UsuarioAutenticado) -> uuid.UUID:
    alta = ConsultaCrear(
        fecha_problema=date(2026, 1, 10),
        canal_id=mundo.canal,
        area_id=mundo.area,
        modulo_id=mundo.modulo,
        solicitante="Delegación 99 (ficticia)",
        asunto="Error al autorizar",
        texto=texto,
    )
    return consultas.registrar_consulta(sesion, alta, operador.id, hoy=date(2026, 12, 4)).id


def _caso(
    conn: Connection,
    sesion: Session,
    mundo: SimpleNamespace,
    *,
    autor: UsuarioAutenticado | None = None,
    redactor: UsuarioAutenticado | None = None,
    texto: str = f"Error B-412 al autorizar para la afiliada con DNI {DNI_SINTETICO}.",
    respuesta: str = "Adjuntar el Formulario F-60 y reenviar la autorización.",
) -> SimpleNamespace:
    """Consulta + respuesta final MANUAL + caso propuesto (`proponer`, re-anonimizado)."""
    autor = autor or mundo.operador
    redactor = redactor or autor
    cid = _consulta(sesion, mundo, texto, redactor)
    fila = conn.execute(
        text("SELECT numero, texto_anonimizado, texto_original FROM consultas WHERE id = :i"), {"i": cid}
    ).one()
    rid = _id(
        conn,
        "INSERT INTO respuestas_finales (consulta_id, texto, origen, marca_id, motivo, operador_id) "
        "VALUES (:c, :t, 'MANUAL', :m, 'Sin documentación', :o) RETURNING id",
        c=cid,
        t=respuesta,
        m=mundo.marca,
        o=redactor.id,
    )
    propuesta = service.proponer(
        sesion,
        respuesta_id=rid,
        modulo_id=mundo.modulo,
        pregunta=fila.texto_anonimizado,
        respuesta=respuesta,
        autor_id=autor.id,
        texto_original=fila.texto_original,
        codigo_origen="MANUAL",
    )
    sesion.commit()
    assert propuesta.id is not None
    return SimpleNamespace(id=propuesta.id, consulta_id=cid, numero=fila.numero, respuesta_id=rid)


class _Cliente:
    def __init__(self, sesion: Session, usuario: UsuarioAutenticado) -> None:
        self.usuario = usuario
        self.c = TestClient(_app(lambda: self.usuario, sesion), raise_server_exceptions=False)
        self.textos: list[str] = []

    def _g(self, r):
        self.textos.append(r.text)
        return r

    def bandeja(self, query: str = ""):
        return self._g(self.c.get(f"/api/v1/bandejas/aprobacion{query}"))

    def detalle(self, caso_id: uuid.UUID):
        return self._g(self.c.get(f"/api/v1/conocimiento/{caso_id}"))

    def aprobar(self, caso_id: uuid.UUID):
        return self._g(self.c.post(f"/api/v1/conocimiento/{caso_id}/aprobar", headers=CSRF))

    def rechazar(self, caso_id: uuid.UUID, motivo: str = "La respuesta no es correcta para este caso."):
        return self._g(
            self.c.post(f"/api/v1/conocimiento/{caso_id}/rechazar", json={"motivo": motivo}, headers=CSRF)
        )


@pytest.fixture
def cliente(sesion: Session):
    clientes: list[_Cliente] = []

    def fabrica(usuario: UsuarioAutenticado) -> _Cliente:
        c = _Cliente(sesion, usuario)
        c.c.__enter__()
        clientes.append(c)
        return c

    yield fabrica
    for c in clientes:
        c.c.__exit__(None, None, None)


def _estado(conn: Connection, caso_id: uuid.UUID) -> str:
    return conn.scalar(text("SELECT estado::text FROM conocimiento WHERE id = :i"), {"i": caso_id})


def _trabajos(conn: Connection, caso_id: uuid.UUID) -> list[Any]:
    return conn.execute(
        text(
            "SELECT id, tipo, estado::text AS estado, intentos, ultimo_error, disponible_desde > now() AS "
            "diferido FROM trabajos WHERE ref_id = :r ORDER BY id"
        ),
        {"r": caso_id},
    ).all()


def _auditoria(conn: Connection, caso_id: uuid.UUID) -> list[tuple[str, Any, Any]]:
    return [
        (f.accion, f.usuario_id, f.valor_nuevo)
        for f in conn.execute(
            text("SELECT accion, usuario_id, valor_nuevo FROM auditoria WHERE entidad_id = :e ORDER BY id"),
            {"e": str(caso_id)},
        )
    ]


def _tomar(conn: Connection, caso_id: uuid.UUID) -> TrabajoTomado:
    """Simula `cola.tomar_siguiente` para el trabajo de ese caso (sin tocar trabajos de otros tests)."""
    fila = conn.execute(
        text(
            "UPDATE trabajos SET estado = 'EN_PROCESO', intentos = intentos + 1, modificado_en = now() "
            "WHERE ref_id = :r AND estado = 'PENDIENTE' RETURNING id, tipo, ref_id, intentos"
        ),
        {"r": caso_id},
    ).one()
    return TrabajoTomado(id=fila.id, tipo=fila.tipo, ref_id=fila.ref_id, intentos=fila.intentos)


class Embeddings:
    def __init__(self, vector: list[float] | None = None, error: Exception | None = None) -> None:
        self.vector = vector or Q
        self.error = error
        self.textos: list[str] = []

    async def __call__(self, textos: Sequence[str]) -> list[list[float]]:
        self.textos.extend(textos)
        if self.error is not None:
            raise self.error
        return [self.vector for _ in textos]


def _deps(conn: Connection, emb: Embeddings) -> indexacion.DependenciasIndexacion:
    sesiones = sessionmaker(
        bind=conn, join_transaction_mode="create_savepoint", autoflush=False, expire_on_commit=False
    )
    return indexacion.DependenciasIndexacion(
        sesiones=sesiones, anonimizar=anonimizar, embeddings=emb, modelo_embedding="bge-m3"
    )


class Generador:
    def __init__(self, texto: str) -> None:
        self.texto = texto
        self.mensajes: list[list[Mensaje]] = []

    async def __call__(self, mensajes: Sequence[Mensaje]) -> Generacion:
        self.mensajes.append(list(mensajes))
        return Generacion(self.texto, "modelo-falso", 900, 40, 1234)


CTX_SUG = consultas.ContextoPedido("POST", "/api/v1/consultas/x/sugerencias")
CTX = service.ContextoPedido("POST", "/api/v1/conocimiento/x/aprobar")


async def _sugerir(sesion: Session, mundo: SimpleNamespace, gen: Generador, emb: Embeddings | None = None):
    cid = _consulta(sesion, mundo, "Me sale el error B-412 al autorizar.", mundo.operador2)
    r = await asistente.solicitar_sugerencia(
        sesion,
        cid,
        mundo.operador2,
        CTX_SUG,
        recuperador=PgvectorRecuperador(sesion, embeddings=emb or Embeddings()),
        generador=gen,
    )
    return cid, r


def _sin_sensibles(*textos: str) -> None:
    for t in textos:
        for s in SENSIBLES:
            assert s not in t


# --- CP-07 ------------------------------------------------------------------------------------------
async def test_cp07_aprobado_se_indexa_y_aparece_como_c1_rechazado_no(conn, sesion, mundo, cliente, caplog):
    caplog.set_level("DEBUG")
    a = _caso(conn, sesion, mundo)
    b = _caso(conn, sesion, mundo, respuesta="Reiniciar el SIA y volver a intentar más tarde.")
    sup, ref = cliente(mundo.supervisor), cliente(mundo.referente)

    # Aprobar A (supervisor): APROBADA, revisor, encola la indexación, auditado.
    r = sup.aprobar(a.id)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["estado"] == "APROBADA" and cuerpo["indexado"] is False
    assert cuerpo["revisor"] == {"id": str(mundo.supervisor.id), "nombre": "Supervisor Ficticio"}
    assert cuerpo["fecha_revision"] is not None and cuerpo["es_propia"] is False
    trabajos = _trabajos(conn, a.id)
    assert [(t.tipo, t.estado) for t in trabajos] == [("INDEXAR_CONOCIMIENTO", "PENDIENTE")]
    acciones = _auditoria(conn, a.id)
    assert acciones[-1][0] == "CONOCIMIENTO_APROBADO" and acciones[-1][1] == mundo.supervisor.id
    assert acciones[-1][2] == {"estado_anterior": "PENDIENTE_APROBACION", "estado_nuevo": "APROBADA"}

    # Rechazar B (referente) con motivo: RECHAZADA, motivo guardado, sin trabajo; el motivo no se audita.
    motivo = "La respuesta no resuelve el error B-412."
    r = ref.rechazar(b.id, motivo)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "RECHAZADA" and r.json()["motivo_rechazo"] == motivo
    assert _trabajos(conn, b.id) == []
    acciones_b = _auditoria(conn, b.id)
    assert acciones_b[-1][0] == "CONOCIMIENTO_RECHAZADO"
    assert acciones_b[-1][2] == {
        "estado_anterior": "PENDIENTE_APROBACION",
        "estado_nuevo": "RECHAZADA",
        "cantidad": len(motivo),
    }
    assert motivo not in str(acciones_b)

    # Worker: embebe solo la pregunta anonimizada y marca indexado.
    emb = Embeddings(_vec(e0=1))
    assert await indexacion.procesar(_tomar(conn, a.id), _deps(conn, emb)) == "indexado"
    assert len(emb.textos) == 1 and "<DNI>" in emb.textos[0]
    _sin_sensibles(*emb.textos)
    fila = conn.execute(
        text(
            "SELECT indexado, modelo_embedding, embedding IS NOT NULL AS con_emb FROM conocimiento WHERE id = :i"
        ),
        {"i": a.id},
    ).one()
    assert fila.indexado and fila.con_emb and fila.modelo_embedding == "bge-m3"
    assert [t.estado for t in _trabajos(conn, a.id)] == ["OK"]
    assert _auditoria(conn, a.id)[-1][0] == "CONOCIMIENTO_INDEXADO"
    assert _auditoria(conn, a.id)[-1][1] is None  # acción del sistema
    assert sup.detalle(a.id).json()["indexado"] is True

    # Aunque B tuviera embedding (forzado), un caso RECHAZADO nunca se recupera.
    conn.execute(
        text("UPDATE conocimiento SET embedding = CAST(:e AS vector), indexado = true WHERE id = :i"),
        {"e": vector_literal(_vec(e0=1)), "i": b.id},
    )

    gen = Generador("Adjuntá el Formulario F-60 [C1].")
    cid, sug = await _sugerir(sesion, mundo, gen)
    assert sug.sin_informacion is False and sug.texto_sugerido == "Adjuntá el Formulario F-60 [C1]."
    assert [f.model_dump(exclude_none=True) for f in sug.fuentes] == [
        {"ref": "C1", "tipo": "CONOCIMIENTO", "consulta_origen_numero": a.numero}
    ]
    assert sug.similares and sug.similares[0]["numero"] == a.numero
    prompt = "\n".join(m["content"] for m in gen.mensajes[0])
    assert '<caso ref="C1">' in prompt and "F-60" in prompt
    assert "Reiniciar el SIA" not in prompt and '<caso ref="C2">' not in prompt
    _sin_sensibles(prompt, sug.model_dump_json())

    citada = conn.execute(
        text(
            "SELECT ref, conocimiento_id, fragmento_id, citada_por_modelo FROM fuentes_citadas "
            "WHERE sugerencia_id = :s"
        ),
        {"s": sug.sugerencia_id},
    ).all()
    assert [(c.ref, c.conocimiento_id, c.fragmento_id, c.citada_por_modelo) for c in citada] == [
        ("C1", a.id, None, True)
    ]
    detalle = asistente.sugerencias_de_consulta(sesion, cid)
    fuente = detalle[0].fuentes[0]
    assert (fuente.ref, fuente.tipo, fuente.conocimiento_id, fuente.consulta_origen_numero) == (
        "C1",
        "CONOCIMIENTO",
        a.id,
        a.numero,
    )
    _sin_sensibles(caplog.text, *sup.textos, *ref.textos, str(_auditoria(conn, a.id)))


async def test_cita_c9_inventada_se_descarta_y_baja_la_confianza(conn, sesion, mundo, cliente):
    a = _caso(conn, sesion, mundo)
    assert cliente(mundo.supervisor).aprobar(a.id).status_code == 200
    assert await indexacion.procesar(_tomar(conn, a.id), _deps(conn, Embeddings())) == "indexado"
    _, sug = await _sugerir(
        sesion, mundo, Generador("Adjuntá el Formulario F-60 [C1]. Después reenviá [C9].")
    )
    assert "[C9]" not in (sug.texto_sugerido or "") and "[C1]" in (sug.texto_sugerido or "")
    assert [f.ref for f in sug.fuentes] == ["C1"]
    # sim 1; cobertura 1/2 (la 2.ª oración quedó sin cita); 1 de 2 citas inválida.
    assert sug.confianza == pytest.approx(0.5 * 1 + 0.3 * 0.5 + 0.2 * 0.5, abs=2e-3)


async def test_caso_no_aprobado_no_se_recupera(conn, sesion, mundo):
    pendiente = _caso(conn, sesion, mundo)
    # Aunque tuviera embedding e `indexado` (forzado), PENDIENTE_APROBACION no se recupera: EX-01.
    conn.execute(
        text("UPDATE conocimiento SET embedding = CAST(:e AS vector), indexado = true WHERE id = :i"),
        {"e": vector_literal(Q), "i": pendiente.id},
    )
    gen = Generador("Adjuntá F-60 [C1].")
    _, sug = await _sugerir(sesion, mundo, gen)
    assert sug.sin_informacion is True and sug.fuentes == [] and gen.mensajes == []


async def test_caso_aprobado_sin_indexar_no_se_recupera(conn, sesion, mundo, cliente):
    a = _caso(conn, sesion, mundo)
    assert cliente(mundo.supervisor).aprobar(a.id).status_code == 200
    _, sug = await _sugerir(sesion, mundo, Generador("Adjuntá F-60 [C1]."))
    assert sug.sin_informacion is True


# --- CP-10 y segregación de funciones --------------------------------------------------------------
def test_cp10_supervisor_aprueba_lo_propio_403_y_auditoria(conn, sesion, mundo, cliente):
    # El supervisor fue quien propuso y redactó (p. ej. cambió de perfil): no puede aprobar ni rechazar.
    propio = _caso(conn, sesion, mundo, autor=mundo.supervisor)
    sup = cliente(mundo.supervisor)
    for r in (sup.aprobar(propio.id), sup.rechazar(propio.id)):
        assert r.status_code == 403
        assert r.json()["error"]["codigo"] == "SEGREGACION_FUNCIONES"
    assert _estado(conn, propio.id) == "PENDIENTE_APROBACION"
    assert _trabajos(conn, propio.id) == []
    denegados = [a for a in _auditoria(conn, propio.id) if a[0] == "ACCESO_DENEGADO"]
    assert len(denegados) == 2
    assert all(
        a[1] == mundo.supervisor.id
        and a[2]["motivo_codigo"] == "AUTOR_IGUAL_APROBADOR"
        and a[2]["recurso"] == "conocimiento"
        for a in denegados
    )
    # En la bandeja aparece marcado como propio (docs/08: deshabilitado con tooltip).
    item = next(i for i in sup.bandeja().json()["items"] if i["id"] == str(propio.id))
    assert item["es_propia"] is True
    # Otro revisor sí puede aprobarlo.
    assert cliente(mundo.referente).aprobar(propio.id).status_code == 200


def test_quien_redacto_la_respuesta_tampoco_puede_aprobar(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo, autor=mundo.operador, redactor=mundo.referente)
    r = cliente(mundo.referente).aprobar(caso.id)
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "SEGREGACION_FUNCIONES"
    assert _estado(conn, caso.id) == "PENDIENTE_APROBACION"


def test_check_de_la_base_respalda_la_segregacion(conn, sesion, mundo):
    caso = _caso(conn, sesion, mundo)
    with pytest.raises(Exception, match="autor_distinto_aprobador"):
        with conn.begin_nested():
            conn.execute(
                text("UPDATE conocimiento SET aprobador_id = autor_id WHERE id = :i"), {"i": caso.id}
            )


def test_operador_403_en_el_servicio_y_audita(conn, sesion, mundo):
    caso = _caso(conn, sesion, mundo)
    with pytest.raises(AppError) as exc:
        service.aprobar(sesion, caso.id, mundo.operador2, CTX)
    assert exc.value.status_code == 403 and exc.value.codigo == "SIN_PERMISO"
    denegado = _auditoria(conn, caso.id)[-1]
    assert denegado[0] == "ACCESO_DENEGADO" and denegado[2]["recurso"] == "conocimiento"
    assert "motivo_codigo" not in denegado[2]
    assert _estado(conn, caso.id) == "PENDIENTE_APROBACION"


# --- transiciones y concurrencia --------------------------------------------------------------------
def test_transicion_invalida_409(conn, sesion, mundo, cliente):
    a, b = _caso(conn, sesion, mundo), _caso(conn, sesion, mundo)
    sup, ref = cliente(mundo.supervisor), cliente(mundo.referente)
    assert sup.aprobar(a.id).status_code == 200
    assert sup.rechazar(b.id).status_code == 200
    for r in (ref.aprobar(a.id), ref.rechazar(a.id), ref.aprobar(b.id), ref.rechazar(b.id)):
        assert r.status_code == 409 and r.json()["error"]["codigo"] == "TRANSICION_INVALIDA"
    assert _estado(conn, a.id) == "APROBADA" and _estado(conn, b.id) == "RECHAZADA"
    assert len(_trabajos(conn, a.id)) == 1


def test_carrera_entre_lectura_y_update_409_sin_cambios(conn, sesion, mundo, cliente, monkeypatch):
    caso = _caso(conn, sesion, mundo)
    leer_real = service._leer

    def leer_y_otro_rechaza(session, caso_id):
        lectura = leer_real(session, caso_id)
        # Otra persona lo rechaza entre la lectura y el UPDATE.
        conn.execute(
            text("UPDATE conocimiento SET estado = 'RECHAZADA', aprobador_id = :u WHERE id = :i"),
            {"u": mundo.referente.id, "i": caso_id},
        )
        return lectura

    monkeypatch.setattr(service, "_leer", leer_y_otro_rechaza)
    antes = len(_auditoria(conn, caso.id))
    r = cliente(mundo.supervisor).aprobar(caso.id)
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "CONFLICTO_CONCURRENTE"
    assert _trabajos(conn, caso.id) == []
    assert len(_auditoria(conn, caso.id)) == antes
    assert _estado(conn, caso.id) != "APROBADA"  # el rollback del servicio también deshace la simulación


def test_motivo_con_dni_se_guarda_anonimizado(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    r = cliente(mundo.supervisor).rechazar(caso.id, f"No corresponde a la afiliada con DNI {DNI_SINTETICO}.")
    assert r.status_code == 200
    guardado = conn.scalar(text("SELECT motivo_rechazo FROM conocimiento WHERE id = :i"), {"i": caso.id})
    assert guardado == r.json()["motivo_rechazo"] and "<DNI>" in guardado
    _sin_sensibles(r.text, guardado, str(_auditoria(conn, caso.id)))


def test_motivo_con_anonimizacion_incompleta_422_sin_eco(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    cuil_invalido = "20-30111222-7"  # el anonimizador lo marca pero da la anonimización por incompleta
    r = cliente(mundo.supervisor).rechazar(caso.id, f"El CUIL {cuil_invalido} no coincide.")
    assert r.status_code == 422
    assert (
        r.json()["error"]["codigo"] == "MOTIVO_CON_DATOS_PERSONALES"
        and r.json()["error"]["campo"] == "motivo"
    )
    assert cuil_invalido not in r.text and DNI_SIN_PUNTOS not in r.text
    assert _estado(conn, caso.id) == "PENDIENTE_APROBACION"
    assert [a[0] for a in _auditoria(conn, caso.id)] == ["CONOCIMIENTO_PROPUESTO"]


def test_nombres_de_usuarios_desde_seguridad(conn, sesion, mundo):
    from app.modules.seguridad.service import nombres_de_usuarios

    assert nombres_de_usuarios(sesion, set()) == {}
    falso = uuid.uuid4()
    assert nombres_de_usuarios(sesion, {mundo.supervisor.id, falso}) == {
        mundo.supervisor.id: "Supervisor Ficticio"
    }


def test_inexistente_404(conn, sesion, mundo, cliente):
    sup = cliente(mundo.supervisor)
    falso = uuid.uuid4()
    for r in (sup.detalle(falso), sup.aprobar(falso), sup.rechazar(falso)):
        assert r.status_code == 404 and r.json()["error"]["codigo"] == "NO_ENCONTRADO"


# --- bandeja y detalle ------------------------------------------------------------------------------
def test_bandeja_pendientes_filtro_paginacion_y_detalle(conn, sesion, mundo, cliente):
    c1, c2, c3 = (_caso(conn, sesion, mundo) for _ in range(3))
    # Misma transacción → mismo now(): se fija la antigüedad de c1 para probar el orden.
    conn.execute(
        text("UPDATE conocimiento SET creado_en = now() - interval '1 day' WHERE id = :i"), {"i": c1.id}
    )
    sup, ref = cliente(mundo.supervisor), cliente(mundo.referente)
    assert sup.aprobar(c3.id).status_code == 200

    pendientes = ref.bandeja().json()
    ids = [i["id"] for i in pendientes["items"]]
    assert str(c1.id) in ids and str(c2.id) in ids and str(c3.id) not in ids
    assert ids.index(str(c1.id)) < ids.index(str(c2.id))  # el más viejo primero
    item = next(i for i in pendientes["items"] if i["id"] == str(c1.id))
    assert item["estado"] == "PENDIENTE_APROBACION"
    assert item["consulta_numero"] == c1.numero
    assert item["origen"] == "MANUAL" and item["marca_codigo"] == "RESOLUCION_MANUAL"
    assert item["autor"] == {"id": str(mundo.operador.id), "nombre": "Operadora Ficticia"}
    assert item["es_propia"] is False and item["revisor"] is None and item["indexado"] is False
    assert "<DNI>" in item["pregunta_anonimizada"]

    aprobadas = ref.bandeja("?estado=APROBADA&tamano=1").json()
    assert aprobadas["tamano"] == 1 and aprobadas["total"] >= 1 and len(aprobadas["items"]) == 1
    assert ref.bandeja("?estado=APROBADA").json()["items"][0]["id"] == str(c3.id)

    detalle = sup.detalle(c2.id)
    assert detalle.status_code == 200 and detalle.json()["id"] == str(c2.id)
    _sin_sensibles(*sup.textos, *ref.textos)
    # Lecturas: sin auditoría nueva.
    assert [a[0] for a in _auditoria(conn, c2.id)] == ["CONOCIMIENTO_PROPUESTO"]


# --- worker de indexación ---------------------------------------------------------------------------
async def test_indexacion_con_ia_caida_queda_en_reintento_y_luego_agota(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    assert cliente(mundo.supervisor).aprobar(caso.id).status_code == 200
    deps_caida = _deps(conn, Embeddings(error=IATimeout()))

    assert await indexacion.procesar(_tomar(conn, caso.id), deps_caida) == "reintento"
    t = _trabajos(conn, caso.id)[0]
    assert (t.estado, t.intentos, t.diferido) == ("PENDIENTE", 1, True)  # backoff 60 s
    assert t.ultimo_error == "IA: IATimeout"
    assert conn.scalar(text("SELECT indexado FROM conocimiento WHERE id = :i"), {"i": caso.id}) is False

    for esperado in ("reintento", "error"):
        conn.execute(text("UPDATE trabajos SET disponible_desde = now() WHERE id = :i"), {"i": t.id})
        assert await indexacion.procesar(_tomar(conn, caso.id), deps_caida) == esperado
    t = _trabajos(conn, caso.id)[0]
    assert (t.estado, t.intentos) == ("ERROR", cola.MAX_INTENTOS)
    fila = conn.execute(
        text("SELECT estado::text AS estado, indexado FROM conocimiento WHERE id = :i"), {"i": caso.id}
    ).one()
    assert (fila.estado, fila.indexado) == ("APROBADA", False)


async def test_indexacion_circuito_abierto_devuelve_sin_consumir_intento(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    assert cliente(mundo.supervisor).aprobar(caso.id).status_code == 200
    resultado = await indexacion.procesar(
        _tomar(conn, caso.id), _deps(conn, Embeddings(error=IACircuitoAbierto()))
    )
    assert resultado == "circuito_abierto"
    t = _trabajos(conn, caso.id)[0]
    assert (t.estado, t.intentos, t.diferido) == ("PENDIENTE", 0, True)


async def test_worker_no_indexa_un_caso_no_aprobado(conn, sesion, mundo):
    caso = _caso(conn, sesion, mundo)
    cola.encolar(sesion, indexacion.TIPO, caso.id)  # encolado indebido
    sesion.commit()
    emb = Embeddings()
    assert await indexacion.procesar(_tomar(conn, caso.id), _deps(conn, emb)) == "no_aprobado"
    assert emb.textos == []
    assert conn.scalar(text("SELECT indexado FROM conocimiento WHERE id = :i"), {"i": caso.id}) is False
    assert _trabajos(conn, caso.id)[0].estado == "OK"


async def test_worker_trabajo_duplicado_no_reindexa(conn, sesion, mundo, cliente):
    caso = _caso(conn, sesion, mundo)
    assert cliente(mundo.supervisor).aprobar(caso.id).status_code == 200
    assert await indexacion.procesar(_tomar(conn, caso.id), _deps(conn, Embeddings())) == "indexado"
    cola.encolar(sesion, indexacion.TIPO, caso.id)
    sesion.commit()
    emb = Embeddings()
    assert await indexacion.procesar(_tomar(conn, caso.id), _deps(conn, emb)) == "ya_indexado"
    assert emb.textos == []


def test_worker_registra_el_handler_de_indexacion():
    from app.workers.run import Worker

    w = Worker(sesiones=None, handlers={indexacion.TIPO: None}, circuito_abierto=lambda: True)  # type: ignore[arg-type,dict-item]
    assert w.tipos_habilitados() == ()  # necesita IA: con el circuito abierto no se toma
