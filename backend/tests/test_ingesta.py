"""Tests del worker de ingesta (T-13; docs/06 pasos 2-7, EX-09, CP-08).

- Sin base: extracción por formato, criterio EX-09, escape de fórmulas CSV y bordes de fragmentación.
- Con base (`AIMA_TEST_DATABASE_URL`, nombre con "test"; sin ella se saltean): pipeline completo con
  gateway y anonimizador falsos (embeddings deterministas). Usan datos confirmados y los borran al
  final; vacían `trabajos`.
- Opcional: embeddings reales contra Ollama si `AIMA_TEST_OLLAMA_URL` está definida y responde.

Todos los datos son sintéticos (`data/sinteticos/` y textos armados acá).
"""

import dataclasses
import hashlib
import logging
import math
import os
import shutil
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.gateway_ia import IACircuitoAbierto, IAError, IATimeout
from app.workers import cola, ingesta
from app.workers.extraccion import (
    ArchivoNoDisponible,
    DemasiadasPaginas,
    ExtraccionExcedida,
    ExtraccionFallida,
    Pagina,
    TextoExtraido,
    escapar_celda,
    extraer,
    extraer_con_tope,
    motivo_ex09,
)
from app.workers.fragmentacion import es_titulo, fragmentar, ventanas
from app.workers.run import Worker

VARIABLE_URL = "AIMA_TEST_DATABASE_URL"
RAIZ_BACKEND = Path(__file__).resolve().parents[1]
SINTETICOS = RAIZ_BACKEND.parent / "data" / "sinteticos"
DNI_SINTETICO = "30.123.456"  # ficticio
DIM = 1024


# ============================================================================ extracción (sin base)
def test_extraer_pdf_con_texto_pasa_ex09() -> None:
    extraido = extraer(SINTETICOS / "manual_circuitos_sia_v1.pdf", "pdf")
    assert [p.numero for p in extraido.paginas] == [1, 2]
    assert extraido.paginas_sin_texto == []
    assert "F-60" in extraido.texto_total
    assert motivo_ex09(extraido) is None
    assert extraido.metadatos() is None


def test_extraer_pdf_vacio_va_a_revision() -> None:
    extraido = extraer(SINTETICOS / "pdf_vacio.pdf", "pdf")
    assert extraido.paginas_sin_texto == [1]
    assert "menos de 200" in motivo_ex09(extraido)
    assert extraido.metadatos() == {"ocr_aplicado": False, "paginas_sin_texto": [1]}


@pytest.mark.parametrize("archivo", ["circular_afiliaciones_escaneo_v1.png", "imagen_ruidosa.png"])
def test_imagen_sin_ocr_va_a_revision(archivo: str) -> None:
    extraido = extraer(SINTETICOS / archivo, "png")
    assert extraido.requiere_ocr and extraido.paginas == []
    assert "OCR" in motivo_ex09(extraido)


def test_csv_filas_como_col_valor_y_formulas_escapadas() -> None:
    extraido = extraer(SINTETICOS / "planilla_prestaciones_inyeccion.csv", "csv")
    texto = extraido.texto_total
    assert "codigo_prestacion: PR-901; descripcion: '=CMD(); requiere_autorizacion: NO" in texto
    for celda in ("'+SUMA(A1:A9)", "'-2+3", "'@HIPERVINCULO"):
        assert celda in texto
    assert "\n=" not in texto and " =CMD" not in texto


def test_csv_normal_pasa_ex09() -> None:
    extraido = extraer(SINTETICOS / "planilla_prestaciones_v1.csv", "csv")
    assert motivo_ex09(extraido) is None
    assert "PR-210" in extraido.texto_total


def test_csv_punto_y_coma_cp1252_y_columnas_extra(tmp_path: Path) -> None:
    ruta = tmp_path / "p.csv"
    ruta.write_bytes("código;descripción\nA;Atención;extra\n\n".encode("cp1252"))
    texto = extraer(ruta, "csv").texto_total
    assert texto == "código: A; descripción: Atención; columna_3: extra"


@pytest.mark.parametrize("valor,esperado", [("=1+1", "'=1+1"), (" @x", "'@x"), ("PR-1", "PR-1"), ("", "")])
def test_escapar_celda(valor: str, esperado: str) -> None:
    assert escapar_celda(valor) == esperado


def test_txt_utf8_y_cp1252(tmp_path: Path) -> None:
    extraido = extraer(SINTETICOS / "normativa_internacion_domiciliaria_v1.txt", "txt")
    assert motivo_ex09(extraido) is None
    ruta = tmp_path / "a.txt"
    ruta.write_bytes("Internación  domiciliaria\r\nlínea\x00 dos".encode("cp1252"))
    assert extraer(ruta, "txt").texto_total == "Internación domiciliaria\nlínea dos"


def test_pdf_danado_y_archivo_inexistente(tmp_path: Path) -> None:
    ruta = tmp_path / "x.pdf"
    ruta.write_bytes(b"%PDF-1.4\nbasura sin estructura")
    with pytest.raises(ExtraccionFallida):
        extraer(ruta, "pdf")
    with pytest.raises(ArchivoNoDisponible):
        extraer(tmp_path / "no-existe.pdf", "pdf")


def test_ex09_texto_mayormente_no_alfabetico() -> None:
    extraido = TextoExtraido(paginas=[Pagina(1, "12-34 56/78 %$#! " * 20)])
    assert "40 %" in motivo_ex09(extraido)


def test_ex09_borde_200_caracteres() -> None:
    assert motivo_ex09(TextoExtraido(paginas=[Pagina(None, "a" * 199)])) is not None
    assert motivo_ex09(TextoExtraido(paginas=[Pagina(None, "a" * 200)])) is None


# ============================================================================ fragmentación (sin base)
def _letras(i: int) -> str:
    """Índice → sufijo solo con letras (los dígitos contarían como no alfabéticos en EX-09)."""
    sufijo = ""
    while True:
        i, r = divmod(i, 26)
        sufijo = chr(ord("a") + r) + sufijo
        if i == 0:
            return sufijo


def _palabras(n: int, prefijo: str = "palabra") -> str:
    return " ".join(f"{prefijo}{_letras(i)}" for i in range(n))


@pytest.mark.parametrize(
    "n,esperado",
    [
        (0, []),
        (1, [(0, 1)]),
        (350, [(0, 350)]),
        (351, [(0, 350), (300, 351)]),
        (650, [(0, 350), (300, 650)]),
        (651, [(0, 350), (300, 650), (600, 651)]),
    ],
)
def test_ventanas_bordes(n: int, esperado: list[tuple[int, int]]) -> None:
    assert ventanas(n, 350, 50) == esperado


@pytest.mark.parametrize("ventana,solapamiento", [(0, 0), (10, 10), (10, -1)])
def test_ventanas_parametros_invalidos(ventana: int, solapamiento: int) -> None:
    with pytest.raises(ValueError):
        ventanas(10, ventana, solapamiento)


@pytest.mark.parametrize(
    "linea,es",
    [
        ("AUTORIZACIONES ESPECIALES", True),
        ("2.1 Circuito de autorización", True),
        ("IV) Plazos", True),
        ("1. El operador ingresa al sistema y completa el formulario.", False),
        ("Texto normal de un párrafo", False),
        ("F-80", False),
        ("PR-210 SI", False),
        ("A" * 121, False),
    ],
)
def test_detectar_titulos(linea: str, es: bool) -> None:
    assert es_titulo(linea) is es


def test_fragmentar_vacio() -> None:
    assert fragmentar([]) == []
    assert fragmentar([Pagina(1, ""), Pagina(2, "  \n ")]) == []


def test_fragmentar_por_titulos_con_pagina_y_titulo() -> None:
    paginas = [
        Pagina(1, "INTRODUCCION\n" + _palabras(40, "intro")),
        Pagina(2, "2. Autorizaciones\n" + _palabras(40, "auto")),
    ]
    frags = fragmentar(paginas)
    assert [(f.orden, f.pagina, f.titulo_seccion) for f in frags] == [
        (0, 1, "INTRODUCCION"),
        (1, 2, "2. Autorizaciones"),
    ]
    assert frags[0].texto.startswith("INTRODUCCION\nintroa introb")
    assert "autoa" not in frags[0].texto


def test_fragmentar_ventanas_con_solapamiento_y_pagina_de_la_primera_palabra() -> None:
    paginas = [Pagina(1, _palabras(320)), Pagina(2, _palabras(180, "pdos"))]
    frags = fragmentar(paginas)
    assert len(frags) == 2
    p0, p1 = frags[0].texto.split(), frags[1].texto.split()
    assert len(p0) == 350 and len(p1) == 200
    assert p0[-50:] == p1[:50]  # solapamiento de 50
    assert (frags[0].pagina, frags[1].pagina) == (
        1,
        1,
    )  # la 2.ª ventana arranca en la palabra 300, todavía pág. 1


def test_fragmentar_une_secciones_cortas() -> None:
    paginas = [Pagina(1, "TITULO UNO\nTITULO DOS\n" + _palabras(40) + "\nTITULO FINAL\ncola corta")]
    frags = fragmentar(paginas)
    assert len(frags) == 1
    assert frags[0].titulo_seccion == "TITULO UNO"
    assert frags[0].texto.endswith("TITULO FINAL\ncola corta")


def test_fragmentar_es_deterministico() -> None:
    paginas = [Pagina(1, "TITULO\n" + _palabras(800))]
    assert fragmentar(paginas) == fragmentar(paginas)
    assert all(len(f.texto.split()) <= 350 for f in fragmentar(paginas))


def test_fragmentar_pdf_sintetico() -> None:
    frags = fragmentar(extraer(SINTETICOS / "manual_circuitos_sia_v2.pdf", "pdf").paginas)
    assert frags and all(f.pagina in (1, 2) for f in frags)
    assert any("F-80" in f.texto for f in frags)


# ============================================================================ falsos
class AnonimizadorFalso:
    def __init__(self, completo: bool = True) -> None:
        self.completo = completo
        self.llamadas = 0

    def __call__(self, texto: str, modo: str) -> SimpleNamespace:
        assert modo == "entrada"
        self.llamadas += 1
        return SimpleNamespace(texto=texto.replace(DNI_SINTETICO, "<DNI>"), completo=self.completo)


def vector_determinista(texto: str) -> list[float]:
    semilla = hashlib.sha256(texto.encode()).digest()
    crudo = [semilla[i % 32] / 255 + i * 1e-4 for i in range(DIM)]
    norma = math.sqrt(sum(x * x for x in crudo))
    return [x / norma for x in crudo]


class EmbeddingsFalsos:
    def __init__(self, fallos: list[Exception] | None = None) -> None:
        self.fallos = list(fallos or [])
        self.lotes: list[list[str]] = []

    async def __call__(self, textos: list[str]) -> list[list[float]]:
        if self.fallos:
            raise self.fallos.pop(0)
        self.lotes.append(list(textos))
        return [vector_determinista(t) for t in textos]


# ============================================================================ con base
@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ.get(VARIABLE_URL)
    if not url:
        pytest.skip(f"{VARIABLE_URL} no definida: se omiten los tests de ingesta con base")
    if "test" not in (make_url(url).database or ""):
        pytest.skip(f"{VARIABLE_URL} debe apuntar a una base de pruebas (nombre con 'test')")
    eng = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — sin base disponible, se saltea
        eng.dispose()
        pytest.skip("La base de pruebas no responde: se omiten los tests de ingesta con base")

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(RAIZ_BACKEND / "alembic.ini"))
    cfg.attributes["configurar_logging"] = False
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


class Escenario:
    """Crea módulo, sección, documentos y versiones sintéticos confirmados; los borra al final."""

    def __init__(self, engine: Engine, archivos_dir: Path) -> None:
        self.engine = engine
        self.archivos_dir = archivos_dir
        self.sesiones = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        self.documentos: list[uuid.UUID] = []
        with engine.begin() as c:
            c.execute(text("DELETE FROM trabajos"))
            self.modulo_id = c.scalar(
                text("INSERT INTO modulos (codigo, nombre) VALUES (:c, 'Modulo T13') RETURNING id"),
                {"c": f"T13_{uuid.uuid4().hex[:6]}"},
            )
            self.seccion_id = c.scalar(
                text("INSERT INTO secciones (modulo_id, nombre) VALUES (:m, 'Seccion T13') RETURNING id"),
                {"m": self.modulo_id},
            )
            self.tipo_id = c.scalar(
                text("SELECT id FROM catalogos WHERE tipo = 'TIPO_DOCUMENTO' ORDER BY id LIMIT 1")
            ) or c.scalar(
                text(
                    "INSERT INTO catalogos (tipo, codigo, nombre) VALUES ('TIPO_DOCUMENTO', 'T13', 'T13') RETURNING id"
                )
            )

    def version(
        self, contenido: bytes, formato: str, estado: str = "CARGADA", encolar: bool = True
    ) -> uuid.UUID:
        documento_id, version_id = uuid.uuid4(), uuid.uuid4()
        ruta = f"{documento_id}/{version_id}.{formato}"
        destino = self.archivos_dir / ruta
        destino.parent.mkdir(parents=True)
        destino.write_bytes(contenido)
        with self.engine.begin() as c:
            c.execute(
                text(
                    "INSERT INTO documentos (id, seccion_id, tipo_documento_id, titulo) "
                    "VALUES (:id, :s, :t, 'Documento T13')"
                ),
                {"id": documento_id, "s": self.seccion_id, "t": self.tipo_id},
            )
            c.execute(
                text(
                    "INSERT INTO documento_versiones (id, documento_id, numero, vigencia_desde, formato, "
                    "ruta_archivo, hash_sha256, estado) VALUES (:id, :d, 1, '2026-01-01', :f, :r, :h, :e)"
                ),
                {
                    "id": version_id,
                    "d": documento_id,
                    "f": formato,
                    "r": ruta,
                    "h": hashlib.sha256(version_id.bytes).hexdigest(),
                    "e": estado,
                },
            )
        self.documentos.append(documento_id)
        if encolar:
            self.encolar(version_id)
        return version_id

    def encolar(self, version_id: uuid.UUID) -> None:
        with self.sesiones.begin() as s:
            cola.encolar(s, ingesta.TIPO, version_id)

    def sintetico(self, archivo: str, estado: str = "CARGADA") -> uuid.UUID:
        return self.version((SINTETICOS / archivo).read_bytes(), archivo.rsplit(".", 1)[1], estado)

    def deps(self, anonimizar=None, embeddings=None) -> ingesta.DependenciasIngesta:
        return ingesta.DependenciasIngesta(
            sesiones=self.sesiones,
            archivos_dir=self.archivos_dir,
            anonimizar=anonimizar or AnonimizadorFalso(),
            embeddings=embeddings or EmbeddingsFalsos(),
            modelo_embedding="bge-m3",
        )

    async def correr(self, deps: ingesta.DependenciasIngesta) -> bool:
        async def handler(t: ingesta.TrabajoTomado) -> str:
            return await ingesta.procesar(t, deps)

        return await Worker(sesiones=self.sesiones, handlers={ingesta.TIPO: handler}).ciclo()

    def estado(self, version_id: uuid.UUID):
        with self.engine.connect() as c:
            return c.execute(
                text("SELECT estado, motivo_revision, metadatos_ocr FROM documento_versiones WHERE id = :v"),
                {"v": version_id},
            ).one()

    def trabajo(self, version_id: uuid.UUID):
        with self.engine.connect() as c:
            return c.execute(
                text(
                    "SELECT id, estado, intentos, ultimo_error, disponible_desde > now() AS diferido "
                    "FROM trabajos WHERE ref_id = :v ORDER BY id DESC LIMIT 1"
                ),
                {"v": version_id},
            ).one()

    def fragmentos(self, version_id: uuid.UUID) -> list:
        with self.engine.connect() as c:
            return list(
                c.execute(
                    text(
                        "SELECT orden, pagina, titulo_seccion, texto, vector_dims(embedding) AS dims, "
                        "modelo_embedding, activo FROM fragmentos WHERE version_id = :v ORDER BY orden"
                    ),
                    {"v": version_id},
                )
            )

    def disponible_ya(self, version_id: uuid.UUID) -> None:
        with self.engine.begin() as c:
            c.execute(
                text("UPDATE trabajos SET disponible_desde = now() WHERE ref_id = :v"), {"v": version_id}
            )

    def limpiar(self) -> None:
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM trabajos"))
            for d in self.documentos:
                c.execute(
                    text(
                        "DELETE FROM fragmentos WHERE version_id IN "
                        "(SELECT id FROM documento_versiones WHERE documento_id = :d)"
                    ),
                    {"d": d},
                )
                c.execute(text("DELETE FROM documento_versiones WHERE documento_id = :d"), {"d": d})
                c.execute(text("DELETE FROM documentos WHERE id = :d"), {"d": d})
            c.execute(text("DELETE FROM secciones WHERE id = :s"), {"s": self.seccion_id})
            c.execute(text("DELETE FROM modulos WHERE id = :m"), {"m": self.modulo_id})


@pytest.fixture
def esc(engine: Engine, tmp_path: Path) -> Iterator[Escenario]:
    escenario = Escenario(engine, tmp_path / "archivos")
    try:
        yield escenario
    finally:
        escenario.limpiar()
        shutil.rmtree(tmp_path / "archivos", ignore_errors=True)


async def test_pdf_con_texto_queda_indexada_con_embeddings_de_texto_anonimizado(
    esc: Escenario, caplog
) -> None:
    caplog.set_level(logging.DEBUG)
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    emb = EmbeddingsFalsos()
    anon = AnonimizadorFalso()
    assert await esc.correr(esc.deps(anon, emb)) is True

    assert esc.estado(v).estado == "INDEXADA" and esc.estado(v).motivo_revision is None
    frags = esc.fragmentos(v)
    assert frags and all(f.dims == DIM and f.modelo_embedding == "bge-m3" and f.activo for f in frags)
    assert [f.orden for f in frags] == list(range(len(frags)))
    titulos = {f.titulo_seccion for f in frags if f.titulo_seccion is not None}
    assert anon.llamadas == len(frags) + len(titulos)  # texto de cada fragmento + cada título una vez
    assert [t for lote in emb.lotes for t in lote] == [f.texto for f in frags]  # embeddings = texto guardado
    t = esc.trabajo(v)
    assert (t.estado, t.intentos, t.ultimo_error) == ("OK", 1, None)
    assert "F-60" not in caplog.text and "manual_circuitos" not in caplog.text and str(v) in caplog.text


async def test_solo_texto_anonimizado_llega_a_embeddings_y_fragmentos(esc: Escenario) -> None:
    contenido = (
        "NORMATIVA DE PRUEBA\n" + _palabras(60) + f"\nAfiliado con DNI {DNI_SINTETICO} consultó.\n"
    ).encode()
    v = esc.version(contenido, "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(embeddings=emb))
    frags = esc.fragmentos(v)
    assert esc.estado(v).estado == "INDEXADA"
    assert all(DNI_SINTETICO not in f.texto for f in frags)
    assert any("<DNI>" in f.texto for f in frags)
    assert all(DNI_SINTETICO not in t for lote in emb.lotes for t in lote)


async def test_embeddings_en_lotes_de_8_por_defecto_y_configurable(esc: Escenario) -> None:
    contenido = "\n".join(
        f"SECCION {_letras(i).upper()}\n" + _palabras(40, f"s{_letras(i)}x") for i in range(20)
    ).encode()
    v = esc.version(contenido, "txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(embeddings=emb))
    assert len(esc.fragmentos(v)) == 20
    assert [len(lote) for lote in emb.lotes] == [8, 8, 4]
    emb16 = EmbeddingsFalsos()
    v2 = esc.version(contenido + b"\nOTRA\n" + _palabras(40, "otra").encode(), "txt")
    deps = dataclasses.replace(esc.deps(embeddings=emb16), lote_embeddings=16)
    await esc.correr(deps)
    assert esc.estado(v2).estado == "INDEXADA" and [len(lote) for lote in emb16.lotes] == [16, 5]


@pytest.mark.parametrize(
    "archivo", ["pdf_vacio.pdf", "imagen_ruidosa.png", "circular_afiliaciones_escaneo_v1.png"]
)
async def test_pdf_vacio_o_imagen_va_a_para_revision_sin_fragmentos(esc: Escenario, archivo: str) -> None:
    v = esc.sintetico(archivo)
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(embeddings=emb))
    estado = esc.estado(v)
    assert estado.estado == "PARA_REVISION" and estado.motivo_revision
    assert estado.metadatos_ocr["ocr_aplicado"] is False
    assert esc.fragmentos(v) == [] and emb.lotes == []
    assert esc.trabajo(v).estado == "OK"


async def test_archivo_inexistente_o_danado_va_a_para_revision(esc: Escenario) -> None:
    danado = esc.version(b"%PDF-1.4 sin estructura", "pdf")
    await esc.correr(esc.deps())
    assert esc.estado(danado).motivo_revision == ingesta.MOTIVO_ILEGIBLE
    faltante = esc.version(b"texto", "txt")
    next(esc.archivos_dir.glob(f"*/{faltante}.txt")).unlink()
    await esc.correr(esc.deps())
    assert (esc.estado(faltante).estado, esc.estado(faltante).motivo_revision) == (
        "PARA_REVISION",
        ingesta.MOTIVO_SIN_ARCHIVO,
    )


async def test_anonimizacion_incompleta_no_indexa(esc: Escenario) -> None:
    v = esc.sintetico("normativa_internacion_domiciliaria_v1.txt")
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(AnonimizadorFalso(completo=False), emb))
    assert esc.estado(v).motivo_revision == ingesta.MOTIVO_ANONIMIZACION
    assert emb.lotes == [] and esc.fragmentos(v) == []


async def test_version_archivada_se_saltea(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v2.pdf", estado="ARCHIVADA")
    emb = EmbeddingsFalsos()
    assert await esc.correr(esc.deps(embeddings=emb)) is True
    assert esc.estado(v).estado == "ARCHIVADA"
    assert esc.trabajo(v).estado == "OK" and emb.lotes == [] and esc.fragmentos(v) == []


async def test_baja_mientras_espera_reintento_se_saltea(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v2.pdf")
    await esc.correr(esc.deps(embeddings=EmbeddingsFalsos([IATimeout()])))
    assert esc.estado(v).estado == "CARGADA"
    with esc.engine.begin() as c:  # baja (T-12) permitida desde CARGADA
        c.execute(text("UPDATE documento_versiones SET estado = 'ARCHIVADA' WHERE id = :v"), {"v": v})
    esc.disponible_ya(v)
    await esc.correr(esc.deps())
    assert esc.estado(v).estado == "ARCHIVADA" and esc.fragmentos(v) == []
    assert esc.trabajo(v).estado == "OK"


async def test_ia_caida_reintenta_y_la_version_no_queda_procesando(esc: Escenario, caplog) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    emb = EmbeddingsFalsos([IATimeout(), IATimeout()])
    deps = esc.deps(embeddings=emb)

    for intento in (1, 2):
        await esc.correr(deps)
        assert esc.estado(v).estado == "CARGADA"
        t = esc.trabajo(v)
        assert (t.estado, t.intentos, t.diferido, t.ultimo_error) == (
            "PENDIENTE",
            intento,
            True,
            "IA: IATimeout",
        )
        assert await esc.correr(deps) is False  # backoff: todavía no se vuelve a tomar
        esc.disponible_ya(v)

    await esc.correr(deps)  # tercer intento: la IA ya responde
    assert esc.estado(v).estado == "INDEXADA" and esc.fragmentos(v)
    assert (esc.trabajo(v).estado, esc.trabajo(v).intentos) == ("OK", 3)


async def test_ia_caida_tres_veces_termina_en_para_revision_y_error(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    deps = esc.deps(embeddings=EmbeddingsFalsos([IATimeout(), IATimeout(), IATimeout()]))
    for _ in range(3):
        await esc.correr(deps)
        esc.disponible_ya(v)
    assert (esc.estado(v).estado, esc.estado(v).motivo_revision) == (
        "PARA_REVISION",
        ingesta.MOTIVO_AGOTADO_TIMEOUT,
    )
    assert (esc.trabajo(v).estado, esc.trabajo(v).intentos) == ("ERROR", 3)
    assert esc.fragmentos(v) == []


async def test_circuito_abierto_devuelve_sin_consumir_intento(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    await esc.correr(esc.deps(embeddings=EmbeddingsFalsos([IACircuitoAbierto()])))
    assert esc.estado(v).estado == "CARGADA"
    t = esc.trabajo(v)
    assert (t.estado, t.intentos, t.diferido) == ("PENDIENTE", 0, True)


async def test_worker_con_circuito_abierto_no_toma_trabajos_de_ia(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    deps = esc.deps()

    async def handler(t: ingesta.TrabajoTomado) -> str:
        return await ingesta.procesar(t, deps)

    worker = Worker(sesiones=esc.sesiones, handlers={ingesta.TIPO: handler}, circuito_abierto=lambda: True)
    assert await worker.ciclo() is False
    assert esc.trabajo(v).estado == "PENDIENTE"


async def test_worker_sin_anonimizador_no_toma_ingestas(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    assert await Worker(sesiones=esc.sesiones, handlers={}).ciclo() is False
    assert (esc.trabajo(v).estado, esc.estado(v).estado) == ("PENDIENTE", "CARGADA")


async def test_error_inesperado_reintenta_sin_dejar_procesando(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")

    def anonimizador_roto(texto: str, modo: str):
        raise KeyError("dato interno")

    await esc.correr(esc.deps(anonimizar=anonimizador_roto))
    assert esc.estado(v).estado == "CARGADA"
    t = esc.trabajo(v)
    assert (t.estado, t.ultimo_error) == ("PENDIENTE", "Error inesperado: KeyError")


async def test_idempotencia_reprocesar_no_duplica_fragmentos(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v2.pdf")
    await esc.correr(esc.deps())
    primeros = esc.fragmentos(v)

    esc.encolar(v)  # trabajo duplicado sobre una versión ya INDEXADA: no hace nada
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(embeddings=emb))
    assert emb.lotes == [] and esc.trabajo(v).estado == "OK"

    with esc.engine.begin() as c:  # reproceso forzado: la versión vuelve a CARGADA con fragmentos previos
        c.execute(text("UPDATE documento_versiones SET estado = 'CARGADA' WHERE id = :v"), {"v": v})
    esc.encolar(v)
    await esc.correr(esc.deps())
    segundos = esc.fragmentos(v)
    assert len(segundos) == len(primeros)
    assert [(f.orden, f.pagina, f.texto) for f in segundos] == [
        (f.orden, f.pagina, f.texto) for f in primeros
    ]
    assert esc.estado(v).estado == "INDEXADA"


async def test_trabajo_colgado_se_recupera_y_se_procesa(esc: Escenario) -> None:
    v = esc.sintetico("normativa_internacion_domiciliaria_v2.txt")
    with esc.sesiones.begin() as s:  # un worker toma el trabajo y "muere"
        cola.tomar_siguiente(s)
    with esc.engine.begin() as c:
        c.execute(text("UPDATE documento_versiones SET estado = 'PROCESANDO' WHERE id = :v"), {"v": v})
        c.execute(
            text("UPDATE trabajos SET modificado_en = now() - interval '1 hour' WHERE ref_id = :v"), {"v": v}
        )
    with esc.sesiones.begin() as s:
        assert len(cola.recuperar_colgados(s, timedelta(minutes=15))) == 1
    await esc.correr(esc.deps())
    assert esc.estado(v).estado == "INDEXADA"
    assert (esc.trabajo(v).estado, esc.trabajo(v).intentos) == ("OK", 2)


async def test_trabajo_colgado_con_intentos_agotados_va_a_para_revision(esc: Escenario) -> None:
    v = esc.sintetico("normativa_internacion_domiciliaria_v2.txt")
    with esc.engine.begin() as c:
        c.execute(text("UPDATE documento_versiones SET estado = 'PROCESANDO' WHERE id = :v"), {"v": v})
        c.execute(text("UPDATE trabajos SET intentos = 3 WHERE ref_id = :v"), {"v": v})
    emb = EmbeddingsFalsos()
    await esc.correr(esc.deps(embeddings=emb))
    assert (esc.estado(v).estado, esc.estado(v).motivo_revision) == (
        "PARA_REVISION",
        ingesta.MOTIVO_AGOTADO_INTERRUMPIDO,
    )
    assert (esc.trabajo(v).estado, esc.trabajo(v).intentos) == ("ERROR", 4)
    assert emb.lotes == []


async def test_version_inexistente_cierra_el_trabajo_con_error(esc: Escenario) -> None:
    ref = uuid.uuid4()
    esc.encolar(ref)
    await esc.correr(esc.deps())
    assert esc.trabajo(ref).estado == "ERROR"


async def test_documentacion_encola_con_la_cola(esc: Escenario) -> None:
    from app.modules.documentacion.service import _encolar_ingesta

    ref = uuid.uuid4()
    with esc.sesiones.begin() as s:
        _encolar_ingesta(s, ref, None)
        _encolar_ingesta(s, ref, None)  # idempotente mientras está pendiente
    with esc.engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM trabajos WHERE ref_id = :r"), {"r": ref}) == 1


# ============================================================================ Ollama real (opcional)
async def test_embeddings_reales_contra_ollama() -> None:
    url = os.environ.get("AIMA_TEST_OLLAMA_URL")
    if not url:
        pytest.skip("AIMA_TEST_OLLAMA_URL no definida: se omite la prueba contra Ollama")
    from app.gateway_ia import GatewayIA

    gateway = GatewayIA(base_url=url, timeout_s=60)
    try:
        if not await gateway.ping(verificar_modelos=False):
            pytest.skip("Ollama no responde")
        frags = fragmentar(extraer(SINTETICOS / "manual_circuitos_sia_v1.pdf", "pdf").paginas)
        vectores = await gateway.embeddings([f.texto for f in frags[: ingesta.LOTE_EMBEDDINGS]])
        assert len(vectores) == min(len(frags), ingesta.LOTE_EMBEDDINGS)
        assert all(len(v) == DIM for v in vectores)
    finally:
        await gateway.cerrar()


# ============================================================================ corrección T-13 (vuelta 1)
def test_csv_tab_y_retorno_de_carro_al_inicio_se_escapan() -> None:
    assert escapar_celda("\t=CMD()") == "'=CMD()"
    assert escapar_celda("\rx") == "'x"


async def test_extraer_con_tope_pdf_en_proceso_aparte() -> None:
    extraido = await extraer_con_tope(SINTETICOS / "manual_circuitos_sia_v1.pdf", "pdf")
    assert "F-60" in extraido.texto_total
    with pytest.raises(ExtraccionExcedida):
        await extraer_con_tope(SINTETICOS / "manual_circuitos_sia_v1.pdf", "pdf", timeout_s=0.001)
    with pytest.raises(DemasiadasPaginas):
        await extraer_con_tope(SINTETICOS / "manual_circuitos_sia_v1.pdf", "pdf", max_paginas=1)
    with pytest.raises(ArchivoNoDisponible):
        await extraer_con_tope(SINTETICOS / "no-existe.pdf", "pdf")


def _auditoria(esc: Escenario, version_id: uuid.UUID) -> list:
    with esc.engine.connect() as c:
        return list(
            c.execute(
                text(
                    "SELECT usuario_id, entidad, valor_nuevo FROM auditoria "
                    "WHERE accion = 'VERSION_PROCESADA' AND entidad_id = :v ORDER BY id"
                ),
                {"v": str(version_id)},
            )
        )


async def test_auditoria_version_procesada_indexada_y_para_revision(esc: Escenario) -> None:
    indexada = esc.sintetico("manual_circuitos_sia_v1.pdf")
    await esc.correr(esc.deps())
    (fila,) = _auditoria(esc, indexada)
    assert fila.usuario_id is None and fila.entidad == "documento_version"
    assert fila.valor_nuevo == {
        "estado": "INDEXADA",
        "motivo_codigo": None,
        "cantidad": len(esc.fragmentos(indexada)),
    }

    vacio = esc.sintetico("pdf_vacio.pdf")
    await esc.correr(esc.deps())
    assert [f.valor_nuevo for f in _auditoria(esc, vacio)] == [
        {"estado": "PARA_REVISION", "motivo_codigo": "TEXTO_INSUFICIENTE"}
    ]

    archivada = esc.sintetico("manual_circuitos_sia_v2.pdf", estado="ARCHIVADA")
    await esc.correr(esc.deps())
    assert _auditoria(esc, archivada) == []


async def test_extraccion_excedida_o_demasiadas_paginas_van_a_revision(esc: Escenario) -> None:
    lento = esc.sintetico("manual_circuitos_sia_v1.pdf")
    await esc.correr(dataclasses.replace(esc.deps(), timeout_extraccion_s=0.001))
    assert esc.estado(lento).motivo_revision == ingesta.MOTIVO_ILEGIBLE
    assert _auditoria(esc, lento)[0].valor_nuevo["motivo_codigo"] == "EXTRACCION_EXCEDIDA"

    largo = esc.sintetico("manual_circuitos_sia_v2.pdf")
    await esc.correr(dataclasses.replace(esc.deps(), max_paginas_pdf=1))
    assert esc.estado(largo).motivo_revision == ingesta.MOTIVO_DEMASIADAS_PAGINAS
    assert esc.trabajo(largo).estado == "OK"


async def test_ia_con_error_no_timeout_agotado_usa_motivo_ia_no_disponible(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    deps = esc.deps(embeddings=EmbeddingsFalsos([IAError(), IAError(), IAError()]))
    for _ in range(cola.MAX_INTENTOS):
        await esc.correr(deps)
        esc.disponible_ya(v)
    assert esc.estado(v).motivo_revision == ingesta.MOTIVO_AGOTADO
    assert str(cola.MAX_INTENTOS) in ingesta.MOTIVO_AGOTADO
    assert _auditoria(esc, v)[0].valor_nuevo == {"estado": "PARA_REVISION", "motivo_codigo": "AGOTADO_IA"}


async def test_version_vuelta_a_cargada_durante_el_proceso_no_cierra_el_trabajo(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")

    async def emb(textos: list[str]) -> list[list[float]]:
        with esc.engine.begin() as c:
            c.execute(text("UPDATE documento_versiones SET estado = 'CARGADA' WHERE id = :v"), {"v": v})
        return await EmbeddingsFalsos()(textos)

    assert await esc.correr(esc.deps(embeddings=emb))
    assert esc.estado(v).estado == "CARGADA" and esc.fragmentos(v) == []
    assert esc.trabajo(v).estado == "PENDIENTE"  # se reintenta: la versión no queda huérfana
    esc.disponible_ya(v)
    await esc.correr(esc.deps())
    assert esc.estado(v).estado == "INDEXADA"


async def test_si_otro_worker_retoma_el_trabajo_este_abandona_sin_escribir(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    llamadas = 0

    async def emb(textos: list[str]) -> list[list[float]]:
        nonlocal llamadas
        llamadas += 1
        with esc.engine.begin() as c:  # otro worker recuperó y retomó el trabajo
            c.execute(text("UPDATE trabajos SET intentos = intentos + 1 WHERE ref_id = :v"), {"v": v})
        return await EmbeddingsFalsos()(textos)

    deps = dataclasses.replace(esc.deps(embeddings=emb), lote_embeddings=1)
    await esc.correr(deps)
    assert llamadas == 1  # el latido del segundo lote detecta que ya no es el dueño
    assert esc.estado(v).estado == "PROCESANDO" and esc.fragmentos(v) == []
    assert (esc.trabajo(v).estado, esc.trabajo(v).intentos) == ("EN_PROCESO", 2)
    assert _auditoria(esc, v) == []


async def test_latido_renueva_el_lease_entre_lotes(esc: Escenario) -> None:
    v = esc.sintetico("manual_circuitos_sia_v1.pdf")
    vistos: list[bool] = []

    async def emb(textos: list[str]) -> list[list[float]]:
        with esc.engine.begin() as c:
            vistos.append(
                c.scalar(
                    text(
                        "SELECT modificado_en > now() - interval '5 seconds' FROM trabajos WHERE ref_id = :v"
                    ),
                    {"v": v},
                )
            )
            c.execute(
                text("UPDATE trabajos SET modificado_en = now() - interval '1 hour' WHERE ref_id = :v"),
                {"v": v},
            )
        return await EmbeddingsFalsos()(textos)

    await esc.correr(dataclasses.replace(esc.deps(embeddings=emb), lote_embeddings=1))
    assert len(vistos) > 1 and all(vistos)
    assert esc.estado(v).estado == "INDEXADA"
