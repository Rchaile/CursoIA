# ruff: noqa: F811 — las fixtures `engine`/`esc` se importan de test_ingesta y se reciben como parámetro
"""QA de T-13 (cola con SKIP LOCKED + worker de ingesta): huecos no cubiertos por test_cola/test_ingesta.

Contrato: CLAUDE.md (principios 3, 6, 7), docs/04 (`fragmentos.texto` "ya anonimizado"), docs/05/06
(pipeline de ingesta), CP-08 y EX-09.

- Sin base: fragmentación sin pérdidas ni duplicados en bordes, PDF dañado/cifrado, CSV raros.
- Con base (`AIMA_TEST_DATABASE_URL`): concurrencia real con varias conexiones, trabajos en ERROR,
  carrera baja/ingesta, privacidad de lo que llega a `embeddings`, logs sin contenido, ninguna
  conexión tomada del pool mientras se llama a la IA.

Todos los datos son sintéticos (DNI/CUIL/email ficticios armados acá).
"""

import asyncio
import io
import logging
import random
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.core.errors import Conflicto
from app.gateway_ia import IACircuitoAbierto, IATimeout
from app.workers import cola, ingesta
from app.workers.extraccion import ExtraccionFallida, Pagina, extraer, motivo_ex09
from app.workers.fragmentacion import fragmentar
from app.workers.run import Worker
from tests.test_ingesta import (  # noqa: F401 — fixtures reutilizadas (engine, esc)
    SINTETICOS,
    AnonimizadorFalso,
    EmbeddingsFalsos,
    Escenario,
    _letras,
    _palabras,
    engine,
    esc,
)

DNI = "30.123.456"  # ficticio
DNI_SIN_PUNTOS = "30123456"
CUIL = "20-30123456-9"  # ficticio
EMAIL = "afiliada.prueba@example.com"  # dominio reservado
NOMBRE = "Ramona Ficticia Pruebas"
SENSIBLES = (DNI, DNI_SIN_PUNTOS, CUIL, EMAIL, NOMBRE)


# ============================================================================ fragmentación (sin base)
def _reconstruir(frags: list[list[str]]) -> tuple[list[str], list[int]]:
    """Une fragmentos quitando el solapamiento (palabras únicas → el solape es exacto o cero)."""
    rec: list[str] = []
    solapes: list[int] = []
    for palabras in frags:
        k = 0
        for n in range(min(len(rec), len(palabras)), 0, -1):
            if rec[-n:] == palabras[:n]:
                k = n
                break
        solapes.append(k)
        rec.extend(palabras[k:])
    return rec, solapes


@pytest.mark.parametrize("semilla", range(25))
@pytest.mark.parametrize("ventana,solap", [(350, 50), (7, 3), (5, 1), (2, 1)])
def test_fragmentar_no_pierde_ni_duplica_texto_en_bordes(semilla: int, ventana: int, solap: int) -> None:
    rnd = random.Random(semilla)
    contador = 0
    paginas: list[Pagina] = []
    originales: list[tuple[str, int]] = []  # (palabra, página)
    for numero in range(1, rnd.randint(1, 4) + 1):
        lineas = []
        for _ in range(rnd.randint(0, 6)):
            if rnd.random() < 0.3:
                titulo = f"TIT{_letras(contador).upper()} SEC{_letras(contador).upper()}"
                contador += 1
                lineas.append(titulo)
                originales.extend((p, numero) for p in titulo.split())
            n = rnd.choice([0, 1, 2, 29, 30, 31, ventana - 1, ventana, ventana + 1, 400, 751])
            palabras = [f"pal{_letras(contador + i)}" for i in range(n)]
            contador += n
            if palabras:
                lineas.append(" ".join(palabras))
                originales.extend((p, numero) for p in palabras)
        paginas.append(Pagina(numero, "\n".join(lineas)))

    frags = fragmentar(paginas, ventana=ventana, solapamiento=solap)
    trozos = [f.texto.split() for f in frags]
    rec, solapes = _reconstruir(trozos)

    assert rec == [p for p, _ in originales]  # ni pérdidas ni duplicados fuera del solape
    assert all(len(t) <= ventana for t in trozos)
    assert all(s in (0, solap) for s in solapes)
    assert [f.orden for f in frags] == list(range(len(frags)))
    pagina_de = dict(originales)
    assert all(f.pagina == pagina_de[f.texto.split()[0]] for f in frags)


def test_fragmentar_solo_titulos_no_pierde_nada() -> None:
    frags = fragmentar([Pagina(1, "TITULO UNO\nTITULO DOS\nTITULO TRES")])
    assert " ".join(f.texto.replace("\n", " ") for f in frags) == "TITULO UNO TITULO DOS TITULO TRES"


# ============================================================================ PDF (sin base)
def _pdf_cifrado(user_password: str) -> bytes:
    from pypdf import PdfReader, PdfWriter

    origen = (SINTETICOS / "manual_circuitos_sia_v1.pdf").read_bytes()
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(origen)))
    w.encrypt(user_password=user_password, owner_password="duenio-qa", algorithm="RC4-128")
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_pdf_cifrado_con_clave_es_extraccion_fallida(tmp_path: Path) -> None:
    ruta = tmp_path / "c.pdf"
    ruta.write_bytes(_pdf_cifrado("clave-qa"))
    with pytest.raises(ExtraccionFallida):
        extraer(ruta, "pdf")


def test_pdf_cifrado_sin_clave_de_usuario_se_lee(tmp_path: Path) -> None:
    ruta = tmp_path / "c.pdf"
    ruta.write_bytes(_pdf_cifrado(""))
    extraido = extraer(ruta, "pdf")
    assert motivo_ex09(extraido) is None and "F-60" in extraido.texto_total


@pytest.mark.parametrize(
    "contenido",
    [
        b"",
        b"%PDF-1.7\n",
        b"\x00\xff" * 500,
        (SINTETICOS / "manual_circuitos_sia_v1.pdf").read_bytes()[:400],  # truncado
        (SINTETICOS / "manual_circuitos_sia_v1.pdf").read_bytes()[400:],  # sin cabecera
    ],
)
def test_pdf_danado_nunca_explota_con_excepciones_de_terceros(tmp_path: Path, contenido: bytes) -> None:
    ruta = tmp_path / "d.pdf"
    ruta.write_bytes(contenido)
    try:
        extraido = extraer(ruta, "pdf")
    except ExtraccionFallida:
        return
    assert motivo_ex09(extraido) is not None or extraido.texto_total  # si se lee, el EX-09 decide


# ============================================================================ CSV (sin base)
@pytest.mark.parametrize(
    "contenido",
    [b"", b"\n\n\r\n", b"codigo,descripcion\n", b";;;\n,,,\n", b"\xef\xbb\xbf"],
)
def test_csv_vacio_o_solo_encabezado_va_a_revision(tmp_path: Path, contenido: bytes) -> None:
    ruta = tmp_path / "v.csv"
    ruta.write_bytes(contenido)
    assert "menos de 200" in motivo_ex09(extraer(ruta, "csv"))


def test_csv_formulas_en_encabezado_y_celdas_con_espacios_se_escapan(tmp_path: Path) -> None:
    ruta = tmp_path / "f.csv"
    ruta.write_bytes(b'=HYPERLINK("x");+col\n\t=CMD();  @SUM(A1)\n-1;"=1+1"\n')
    texto = extraer(ruta, "csv").texto_total
    for linea in texto.split("\n"):
        for celda in linea.split("; "):
            nombre, _, valor = celda.partition(": ")
            assert not nombre.startswith(("=", "+", "-", "@"))
            assert not valor.startswith(("=", "+", "-", "@"))


@pytest.mark.parametrize(
    "contenido,palabras",
    [
        (b"codigo\tdescripcion\nPR1\tConsulta medica\n", ["codigo:", "PR1;", "descripcion:", "Consulta"]),
        (b"a|b|c\nuno|dos|tres\n", ["uno|dos|tres"]),  # separador no soportado: no pierde texto
        (b'"x,y";z\n"uno;dos";tres\n', ["x,y", "uno;dos", "tres"]),  # empate de delimitadores
        (b"a,b\r\nuno,\x00dos\r\n", ["uno;", "dos"]),  # NUL y CRLF
    ],
)
def test_csv_separadores_raros_no_pierden_texto(
    tmp_path: Path, contenido: bytes, palabras: list[str]
) -> None:
    ruta = tmp_path / "s.csv"
    ruta.write_bytes(contenido)
    texto = extraer(ruta, "csv").texto_total
    for p in palabras:
        assert p.rstrip(";:") in texto


def test_csv_campo_gigante_es_extraccion_fallida_no_excepcion_cruda(tmp_path: Path) -> None:
    ruta = tmp_path / "g.csv"
    ruta.write_bytes(b"a\n" + b"x" * 200_000 + b"\n")
    with pytest.raises(ExtraccionFallida):
        extraer(ruta, "csv")


# ============================================================================ falsos con base
class AnonimizadorEstricto:
    """Devuelve un texto propio (marcador + largo): cualquier texto que no salga de acá es crudo."""

    def __init__(self) -> None:
        self.salidas: set[str] = set()
        self.modos: set[str] = set()

    def __call__(self, texto: str, modo: str) -> SimpleNamespace:
        self.modos.add(modo)
        salida = texto
        for s in SENSIBLES:
            salida = salida.replace(s, "<DATO>")
        self.salidas.add(salida)
        return SimpleNamespace(texto=salida, completo=True)


class AnonimizadorParcial:
    """Completo en el primer fragmento, incompleto en el segundo."""

    def __init__(self) -> None:
        self.llamadas = 0

    def __call__(self, texto: str, modo: str) -> SimpleNamespace:
        self.llamadas += 1
        return SimpleNamespace(texto=texto, completo=self.llamadas == 1)


def _txt_con_datos(n_palabras: int = 60) -> bytes:
    return (
        "NORMATIVA QA DE PRUEBA\n"
        + _palabras(n_palabras)
        + f"\nLa afiliada {NOMBRE}, DNI {DNI} ({DNI_SIN_PUNTOS}), CUIL {CUIL}, escribió desde {EMAIL}.\n"
        + _palabras(n_palabras, "cola")
    ).encode()


# ============================================================================ concurrencia real
def test_concurrencia_real_varios_workers_no_toman_el_mismo_trabajo(esc: Escenario) -> None:
    refs = [uuid.uuid4() for _ in range(40)]
    with esc.sesiones.begin() as s:
        for r in refs:
            cola.encolar(s, ingesta.TIPO, r)

    tomados: list[int] = []
    lock = threading.Lock()
    barrera = threading.Barrier(5)
    errores: list[BaseException] = []

    def trabajar() -> None:
        try:
            barrera.wait()
            while True:
                with esc.sesiones.begin() as s:
                    t = cola.tomar_siguiente(s)
                    if t is None:
                        return
                    with lock:
                        tomados.append(t.id)
                    cola.marcar_ok(s, t.id)
        except BaseException as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=trabajar) for _ in range(5)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(30)
    assert not errores
    assert len(tomados) == len(set(tomados)) == 40
    with esc.engine.connect() as c:
        filas = c.execute(text("SELECT estado, intentos FROM trabajos")).all()
    assert all((f.estado, f.intentos) == ("OK", 1) for f in filas)


def test_concurrencia_tres_transacciones_abiertas_toman_trabajos_distintos(esc: Escenario) -> None:
    with esc.sesiones.begin() as s:
        for _ in range(3):
            cola.encolar(s, ingesta.TIPO, uuid.uuid4())
    sesiones = [esc.sesiones() for _ in range(4)]
    try:
        ids = []
        for s in sesiones:
            s.begin()
            t = cola.tomar_siguiente(s)
            ids.append(t.id if t else None)
        assert ids[3] is None  # el cuarto no espera ni repite: SKIP LOCKED
        assert len(set(ids[:3])) == 3
    finally:
        for s in sesiones:
            s.rollback()
            s.close()


async def test_dos_workers_en_paralelo_indexan_cada_version_una_sola_vez(esc: Escenario) -> None:
    versiones = [esc.sintetico("normativa_internacion_domiciliaria_v1.txt") for _ in range(4)]
    emb = EmbeddingsFalsos()
    original = emb.__call__

    async def lento(textos: list[str]) -> list[list[float]]:
        await asyncio.sleep(0.01)  # cede el loop: los dos workers se intercalan
        return await original(textos)

    deps = esc.deps(embeddings=lento)

    async def handler(t: ingesta.TrabajoTomado) -> str:
        return await ingesta.procesar(t, deps)

    w1 = Worker(sesiones=esc.sesiones, handlers={ingesta.TIPO: handler})
    w2 = Worker(sesiones=esc.sesiones, handlers={ingesta.TIPO: handler})
    for _ in range(3):
        await asyncio.gather(w1.ciclo(), w2.ciclo())
    for v in versiones:
        assert esc.estado(v).estado == "INDEXADA"
        assert esc.trabajo(v).estado == "OK"
        frags = esc.fragmentos(v)
        assert [f.orden for f in frags] == list(range(len(frags)))
    assert len(emb.lotes) == 4


async def test_trabajos_duplicados_en_paralelo_no_duplican_fragmentos(esc: Escenario) -> None:
    v = esc.sintetico("normativa_internacion_domiciliaria_v1.txt")
    with esc.engine.begin() as c:  # segundo trabajo para la misma versión (encolado en carrera)
        c.execute(text("INSERT INTO trabajos (tipo, ref_id) VALUES ('INGESTA_DOCUMENTO', :v)"), {"v": v})
    emb = EmbeddingsFalsos()
    original = emb.__call__

    async def lento(textos: list[str]) -> list[list[float]]:
        await asyncio.sleep(0.02)
        return await original(textos)

    deps = esc.deps(embeddings=lento)

    async def handler(t: ingesta.TrabajoTomado) -> str:
        return await ingesta.procesar(t, deps)

    w1 = Worker(sesiones=esc.sesiones, handlers={ingesta.TIPO: handler})
    w2 = Worker(sesiones=esc.sesiones, handlers={ingesta.TIPO: handler})
    await asyncio.gather(w1.ciclo(), w2.ciclo())
    assert esc.estado(v).estado == "INDEXADA"
    frags = esc.fragmentos(v)
    assert len({f.orden for f in frags}) == len(frags)
    with esc.engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM trabajos WHERE estado <> 'OK'")) == 0


# ============================================================================ trabajos en ERROR
async def test_trabajo_en_error_no_se_reprocesa_ni_se_recupera(esc: Escenario) -> None:
    v = esc.sintetico("normativa_internacion_domiciliaria_v1.txt")
    with esc.engine.begin() as c:
        c.execute(
            text(
                "UPDATE trabajos SET estado = 'ERROR', intentos = 3, disponible_desde = now() - interval '1 day', "
                "modificado_en = now() - interval '1 day' WHERE ref_id = :v"
            ),
            {"v": v},
        )
    with esc.sesiones.begin() as s:
        assert cola.tomar_siguiente(s) is None
        assert cola.recuperar_colgados(s) == []
    emb = EmbeddingsFalsos()
    assert await esc.correr(esc.deps(embeddings=emb)) is False
    t = esc.trabajo(v)
    assert (t.estado, t.intentos) == ("ERROR", 3)
    assert esc.estado(v).estado == "CARGADA" and emb.lotes == []


async def test_error_agotado_no_vuelve_a_pendiente_en_ciclos_siguientes(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    deps = esc.deps(embeddings=EmbeddingsFalsos([IATimeout()] * 3))
    for _ in range(3):
        await esc.correr(deps)
        esc.disponible_ya(v)
    assert esc.trabajo(v).estado == "ERROR"
    for _ in range(3):
        assert await esc.correr(esc.deps()) is False
    assert (esc.trabajo(v).estado, esc.estado(v).estado) == ("ERROR", "PARA_REVISION")


# ============================================================================ carrera baja / ingesta
def _baja(esc: Escenario, version_id: uuid.UUID) -> None:
    from app.modules.documentacion.service import dar_de_baja_version

    s = esc.sesiones()
    try:
        dar_de_baja_version(s, version_id, None)
    finally:
        s.close()


def _fragmentos_activos(esc: Escenario, version_id: uuid.UUID) -> int:
    with esc.engine.connect() as c:
        return c.scalar(
            text("SELECT count(*) FROM fragmentos WHERE version_id = :v AND activo"), {"v": version_id}
        )


async def test_baja_durante_la_ingesta_se_rechaza_y_no_queda_estado_mixto(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    resultado_baja: list[str] = []
    emb = EmbeddingsFalsos()
    original = emb.__call__

    async def con_baja(textos: list[str]) -> list[list[float]]:
        try:
            _baja(esc, v)
            resultado_baja.append("ok")
        except Conflicto as exc:
            resultado_baja.append(exc.codigo if hasattr(exc, "codigo") else "conflicto")
        return await original(textos)

    await esc.correr(esc.deps(embeddings=con_baja))
    estado = esc.estado(v).estado
    assert resultado_baja and resultado_baja[0] != "ok"  # PROCESANDO: la baja espera a que termine
    assert estado == "INDEXADA" and _fragmentos_activos(esc, v) > 0
    _baja(esc, v)  # terminada la ingesta, la baja procede y desactiva todo
    assert esc.estado(v).estado == "ARCHIVADA" and _fragmentos_activos(esc, v) == 0


async def test_archivada_por_fuera_durante_la_ingesta_no_queda_indexada(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    emb = EmbeddingsFalsos()
    original = emb.__call__

    async def con_archivo(textos: list[str]) -> list[list[float]]:
        with esc.engine.begin() as c:
            c.execute(text("UPDATE documento_versiones SET estado = 'ARCHIVADA' WHERE id = :v"), {"v": v})
        return await original(textos)

    await esc.correr(esc.deps(embeddings=con_archivo))
    assert esc.estado(v).estado == "ARCHIVADA"
    assert _fragmentos_activos(esc, v) == 0
    assert esc.trabajo(v).estado == "OK"


async def test_baja_entre_tomar_y_procesar_saltea_la_ingesta(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    emb = EmbeddingsFalsos()
    deps = esc.deps(embeddings=emb)

    async def handler(t: ingesta.TrabajoTomado) -> str:
        _baja(esc, v)  # versión todavía CARGADA: la baja procede
        return await ingesta.procesar(t, deps)

    await Worker(sesiones=esc.sesiones, handlers={ingesta.TIPO: handler}).ciclo()
    assert esc.estado(v).estado == "ARCHIVADA"
    assert _fragmentos_activos(esc, v) == 0 and emb.lotes == []
    assert esc.trabajo(v).estado == "OK"


async def test_baja_tras_falla_transitoria_y_reintento_no_indexa(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    await esc.correr(esc.deps(embeddings=EmbeddingsFalsos([IACircuitoAbierto()])))
    assert esc.estado(v).estado == "CARGADA"
    _baja(esc, v)
    esc.disponible_ya(v)
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(embeddings=emb))
    assert esc.estado(v).estado == "ARCHIVADA" and _fragmentos_activos(esc, v) == 0 and emb.lotes == []


# ============================================================================ privacidad
async def test_ningun_texto_crudo_llega_a_embeddings_ni_a_fragmentos(esc: Escenario) -> None:
    v = esc.version(_txt_con_datos(400), "txt")  # varios fragmentos, el dato cae en un borde
    anon = AnonimizadorEstricto()
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(anonimizar=anon, embeddings=emb))
    assert esc.estado(v).estado == "INDEXADA"
    enviados = [t for lote in emb.lotes for t in lote]
    assert enviados and anon.modos == {"entrada"}
    assert set(enviados) <= anon.salidas  # todo lo que llega a la IA salió del anonimizador
    for t in enviados:
        assert not any(s in t for s in SENSIBLES)
    frags = esc.fragmentos(v)
    assert all(f.texto in anon.salidas for f in frags)
    assert any("<DATO>" in f.texto for f in frags)


async def test_titulo_de_seccion_guardado_no_contiene_datos_personales(esc: Escenario) -> None:
    contenido = (f"CASO DNI {DNI} CUIL {CUIL}\n" + _palabras(80)).encode()
    v = esc.version(contenido, "txt")
    await esc.correr(esc.deps(anonimizar=AnonimizadorEstricto()))
    assert esc.estado(v).estado == "INDEXADA"
    for f in esc.fragmentos(v):
        assert not any(s in (f.titulo_seccion or "") for s in SENSIBLES)


async def test_completo_false_en_un_fragmento_manda_a_revision_sin_llamar_a_la_ia(esc: Escenario) -> None:
    v = esc.version(_txt_con_datos(400), "txt")
    emb = EmbeddingsFalsos()
    anon = AnonimizadorParcial()
    await esc.correr(esc.deps(anonimizar=anon, embeddings=emb))
    estado = esc.estado(v)
    assert (estado.estado, estado.motivo_revision) == ("PARA_REVISION", ingesta.MOTIVO_ANONIMIZACION)
    assert anon.llamadas == 2 and emb.lotes == [] and esc.fragmentos(v) == []
    assert esc.trabajo(v).estado == "OK"  # reintentar no cambia el resultado


async def test_anonimizacion_que_devuelve_vacio_va_a_revision(esc: Escenario) -> None:
    v = esc.version(_txt_con_datos(), "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(
        esc.deps(anonimizar=lambda t, m: SimpleNamespace(texto="  ", completo=True), embeddings=emb)
    )
    assert esc.estado(v).estado == "PARA_REVISION" and emb.lotes == []


# ============================================================================ CSV / PDF con base
@pytest.mark.parametrize("contenido", [b"", b"codigo,descripcion\n"])
async def test_csv_vacio_con_base_va_a_para_revision(esc: Escenario, contenido: bytes) -> None:
    v = esc.version(contenido, "csv")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(embeddings=emb))
    assert esc.estado(v).estado == "PARA_REVISION" and emb.lotes == []
    assert esc.trabajo(v).estado == "OK"


async def test_csv_con_formulas_indexa_celdas_escapadas(esc: Escenario) -> None:
    v = esc.sintetico("planilla_prestaciones_inyeccion.csv")
    await esc.correr(esc.deps())
    estado = esc.estado(v).estado
    frags = esc.fragmentos(v)
    if estado == "INDEXADA":
        textos = " ".join(f.texto for f in frags)
        assert "'=CMD()" in textos and ": =CMD" not in textos
    else:
        assert estado == "PARA_REVISION" and frags == []


async def test_pdf_cifrado_con_base_va_a_para_revision(esc: Escenario) -> None:
    v = esc.version(_pdf_cifrado("clave-qa"), "pdf")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(embeddings=emb))
    assert esc.estado(v).motivo_revision == ingesta.MOTIVO_ILEGIBLE
    assert esc.trabajo(v).estado == "OK" and emb.lotes == []


async def test_pdf_truncado_con_base_no_queda_procesando(esc: Escenario) -> None:
    v = esc.version((SINTETICOS / "manual_circuitos_sia_v1.pdf").read_bytes()[:400], "pdf")
    await esc.correr(esc.deps())
    assert esc.estado(v).estado in ("PARA_REVISION", "INDEXADA")
    assert esc.trabajo(v).estado == "OK"


# ============================================================================ logs
def _escenarios_de_log():
    def roto(texto: str, modo: str):
        raise ValueError(texto)  # la excepción lleva contenido: no debe llegar a logs ni a ultimo_error

    return [
        ("ok", lambda: _txt_con_datos(), {}),
        ("ilegible", lambda: b"%PDF-1.4 basura", {"formato": "pdf"}),
        ("ex09", lambda: b"corto", {}),
        ("anon_incompleta", lambda: _txt_con_datos(), {"anonimizar": AnonimizadorFalso(completo=False)}),
        ("ia_caida", lambda: _txt_con_datos(), {"embeddings": EmbeddingsFalsos([IATimeout()])}),
        ("circuito", lambda: _txt_con_datos(), {"embeddings": EmbeddingsFalsos([IACircuitoAbierto()])}),
        ("inesperado", lambda: _txt_con_datos(), {"anonimizar": roto}),
    ]


@pytest.mark.parametrize("caso", [c[0] for c in _escenarios_de_log()])
async def test_logs_y_ultimo_error_sin_contenido_ni_nombre_de_archivo(
    esc: Escenario, caplog, caso: str
) -> None:
    _, contenido, opciones = next(c for c in _escenarios_de_log() if c[0] == caso)
    formato = opciones.pop("formato", "txt")
    caplog.set_level(logging.DEBUG)  # incluye loggers de terceros (pypdf)
    v = esc.version(contenido(), formato)
    await esc.correr(esc.deps(**opciones))
    ruta = next(esc.archivos_dir.glob(f"*/{v}.{formato}"))
    t = esc.trabajo(v)
    for salida in (caplog.text, t.ultimo_error or ""):
        assert not any(s in salida for s in SENSIBLES)
        assert "palabraa" not in salida and "NORMATIVA QA" not in salida and "basura" not in salida
        assert ruta.name not in salida and str(esc.archivos_dir) not in salida
        assert ruta.parent.name not in salida  # el documento_id del path tampoco


# ============================================================================ sin transacción abierta durante la IA
@pytest.mark.parametrize("falla", [None, IATimeout(), IACircuitoAbierto()])
async def test_ninguna_conexion_tomada_mientras_se_llama_a_la_ia(esc: Escenario, falla) -> None:
    v = esc.version(_txt_con_datos(400), "txt")
    observado: list[int] = []

    def anon(texto: str, modo: str) -> SimpleNamespace:
        observado.append(esc.engine.pool.checkedout())
        return SimpleNamespace(texto=texto, completo=True)

    async def emb(textos: list[str]) -> list[list[float]]:
        observado.append(esc.engine.pool.checkedout())
        with esc.engine.connect() as c:  # además, nadie tiene la fila de la versión bloqueada
            c.execute(text("SET lock_timeout = '500ms'"))
            c.execute(text("SELECT 1 FROM documento_versiones WHERE id = :v FOR UPDATE NOWAIT"), {"v": v})
            c.execute(text("SELECT 1 FROM trabajos WHERE ref_id = :v FOR UPDATE NOWAIT"), {"v": v})
            c.rollback()
        if falla is not None:
            raise falla
        return await EmbeddingsFalsos()(textos)

    await esc.correr(esc.deps(anonimizar=anon, embeddings=emb))
    assert observado and all(n == 0 for n in observado)
    assert esc.estado(v).estado in ("INDEXADA", "CARGADA")


# ============================================================================ lease vencido con worker vivo
async def test_lease_vencido_con_worker_vivo_no_deja_la_version_huerfana(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    liberar_b = asyncio.Event()
    tarea_b: list[asyncio.Task] = []

    async def emb_b(textos: list[str]) -> list[list[float]]:
        await liberar_b.wait()
        return await EmbeddingsFalsos()(textos)

    deps_b = esc.deps(embeddings=emb_b)
    worker = Worker(sesiones=esc.sesiones, handlers={ingesta.TIPO: lambda t: ingesta.procesar(t, deps_b)})

    async def emb_a(textos: list[str]) -> list[list[float]]:
        # Worker A lleva más de LEASE_EN_PROCESO con el trabajo (documento grande en CPU).
        with esc.engine.begin() as c:
            c.execute(
                text("UPDATE trabajos SET modificado_en = now() - interval '1 hour' WHERE ref_id = :v"),
                {"v": v},
            )
        worker.recuperar()
        t_b = worker.tomar()
        assert t_b is not None
        tarea_b.append(asyncio.create_task(ingesta.procesar(t_b, deps_b)))
        await asyncio.sleep(0.05)  # B queda esperando dentro de su llamada a embeddings
        raise IATimeout()  # y recién ahora A falla

    deps_a = esc.deps(embeddings=emb_a)
    with esc.sesiones.begin() as s:
        t = cola.tomar_siguiente(s)
        t_a = ingesta.TrabajoTomado(id=t.id, tipo=t.tipo, ref_id=t.ref_id, intentos=t.intentos)
    await ingesta.procesar(t_a, deps_a)
    liberar_b.set()
    await tarea_b[0]

    estado = esc.estado(v).estado
    with esc.engine.connect() as c:
        pendientes = c.scalar(
            text("SELECT count(*) FROM trabajos WHERE ref_id = :v AND estado IN ('PENDIENTE','EN_PROCESO')"),
            {"v": v},
        )
    # O quedó indexada, o hay un trabajo que la va a procesar; nunca CARGADA sin trabajo.
    assert estado == "INDEXADA" or pendientes > 0, (estado, esc.trabajo(v).estado)
