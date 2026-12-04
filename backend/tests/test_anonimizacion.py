"""Tests del anonimizador de doble pasada (T-15; docs/07, CP-11, HU-16). Sin base ni red.

Todos los datos son sintéticos (`data/sinteticos/` y valores ficticios armados acá).
"""

import json
import logging
import time
from collections import Counter
from pathlib import Path

import pytest

from app.modules.anonimizacion import service
from app.workers.extraccion import extraer
from app.modules.anonimizacion.service import (
    MAX_CARACTERES,
    MOTIVO_CONTEXTO_SIN_MARCAR,
    MOTIVO_CUIL_DV_INVALIDO,
    MOTIVO_EMAIL_RESIDUAL,
    MOTIVO_NUMERO_RESIDUAL,
    MOTIVO_REAPARECE_ORIGINAL,
    MOTIVO_TEXTO_EXCEDIDO,
    ResultadoAnon,
    anonimizar,
    marcar_sospechosos,
)

SINTETICOS = Path(__file__).resolve().parents[2] / "data" / "sinteticos"
CONSULTAS = [json.loads(linea) for linea in (SINTETICOS / "consultas.jsonl").read_text("utf-8").splitlines()]
MODOS = ("entrada", "salida")


def _etiqueta(valor: object) -> str:
    """Id de test sin datos: solo palabras en minúscula o siglas (sin dígitos, emails ni nombres)."""
    if not isinstance(valor, str):
        return type(valor).__name__
    palabras = [
        p.strip(".,:;()")
        for p in valor.split()
        if not any(c.isdigit() or c in "@＠" for c in p) and (p.islower() or (p.isupper() and len(p) <= 5))
    ]
    return "-".join(w for w in palabras if w.isascii() and w.isalpha())[:40] or "caso"


def _una(texto: str, tipo: str, modo: str = "entrada") -> ResultadoAnon:
    r = anonimizar(texto, modo)
    assert r.completo, r.motivos
    assert r.cantidades == {tipo: 1}, (texto, r.cantidades)
    assert r.entidades == [tipo]
    assert f"<{tipo}>" in r.texto
    return r


# ============================================================================ cada entidad y sus formatos
@pytest.mark.parametrize(
    "texto,valor",
    [
        ("Afiliado con DNI 30.111.222 consulta", "30.111.222"),
        ("DNI: 30111222", "30111222"),
        ("D.N.I. N° 30 111 222", "30 111 222"),
        ("documento nacional de identidad 30-111-222.", "30-111-222"),
        ("documento 3.011.122 vencido", "3.011.122"),
        ("dni nro. 32444555", "32444555"),
        ("llamó por el 32.444.555 ayer", "32.444.555"),  # 1-2.3.3 aislado
        ("el número 32444555 figura", "32444555"),  # 8 dígitos aislados
        ("el número 3244455 figura", "3244455"),  # 7 dígitos aislados
        ("titular 30 111 222 consulta", "30 111 222"),
    ],
    ids=_etiqueta,
)
def test_dni_formatos(texto: str, valor: str) -> None:
    r = _una(texto, "DNI")
    assert valor not in r.texto


@pytest.mark.parametrize(
    "texto",
    [
        "CUIL 20-30111222-0 registrado",
        "CUIL: 20301112220",
        "CUIT 20 30111222 0",
        "cuil 20-30.111.222-0",
        "CUIL 20/30111222/0",
        "CUIL 27-35666777-3",
        "CUIL 20-32444555-3.",
    ],
    ids=_etiqueta,
)
def test_cuil_formatos_con_dv_valido(texto: str) -> None:
    r = _una(texto, "CUIL")
    assert not any(c.isdigit() for c in r.texto)


@pytest.mark.parametrize(
    "cuil,valido",
    [("20301112220", True), ("20301112225", False), ("27356667773", True)],
    ids=["valido-20", "invalido", "valido-27"],
)
def test_digito_verificador_cuil(cuil: str, valido: bool) -> None:
    assert service._cuil_valido(cuil) is valido


def test_cuil_con_dv_invalido_se_reemplaza_igual_y_falla_cerrado() -> None:
    # docs/10 tenía 20-30111222-5 (DV inválido). No debe quedar como <DNI> + resto ni en claro.
    for modo in MODOS:
        r = anonimizar("CUIL 20-30111222-5 del afiliado", modo)
        assert r.texto == "CUIL <CUIL> del afiliado"
        assert r.completo is False and MOTIVO_CUIL_DV_INVALIDO in r.motivos


@pytest.mark.parametrize(
    "texto,valor",
    [
        ("afiliado 123456/01 al día", "123456/01"),
        ("credencial 1234567890/12", "1234567890/12"),
        ("afiliado N° 1234567", "1234567"),
        ("afiliada nro. 12345678 activa", "12345678"),
        ("afiliado: 98765", "98765"),
    ],
    ids=_etiqueta,
)
def test_afiliado_formatos(texto: str, valor: str) -> None:
    r = _una(texto, "AFILIADO")
    assert valor not in r.texto


@pytest.mark.parametrize(
    "texto",
    [
        "profesional con matrícula M.P. 4521.",
        "firmado por MP 4521",
        "M.N. 123456 interviniente",
        "matrícula 4521",
        "matrícula profesional N° 4521",
        "mat. 4521",
    ],
    ids=_etiqueta,
)
def test_matricula_formatos(texto: str) -> None:
    r = _una(texto, "MATRICULA")
    assert "4521" not in r.texto and "123456" not in r.texto


@pytest.mark.parametrize(
    "texto",
    [
        "teléfono 381-4556677.",
        "tel. 0381-155667788",
        "llamar al +54 9 381 455-6677",
        "llamar al (0381) 4556677",
        "tel. 4556677",
        "celular: 11 4555-6677",
        "whatsapp 3814556677",
        "número 0381 15 566 7788",
    ],
    ids=_etiqueta,
)
def test_telefono_formatos(texto: str) -> None:
    r = _una(texto, "TELEFONO")
    assert not any(c.isdigit() for c in r.texto.replace("<TELEFONO>", ""))


@pytest.mark.parametrize(
    "texto",
    [
        "correo maria.gomez@ejemplo.test.",
        "escribir a MARIA_G+mesa@sub.ejemplo.test",
        "mail: juan30111222@ejemplo.test",  # dígitos dentro del email: no quedan como DNI
    ],
    ids=_etiqueta,
)
def test_email_formatos(texto: str) -> None:
    r = _una(texto, "EMAIL")
    assert "@" not in r.texto


@pytest.mark.parametrize(
    "texto,valor",
    [
        ("Llama la afiliada María Gómez por un trámite", "María Gómez"),
        ("El Sr. Juan Pérez no puede entrar", "Juan Pérez"),
        ("La paciente Laura Sosa figura", "Laura Sosa"),
        ("la Sra. Laura Sosa de la Fuente pidió", "Laura Sosa de la Fuente"),
        ("el señor JUAN PÉREZ consultó", "JUAN PÉREZ"),
        ("afiliado: Juan", "Juan"),
        ("la Dra. Gómez autorizó", "Gómez"),
        ("Sr.Juan Pérez", "Juan Pérez"),
    ],
    ids=_etiqueta,
)
def test_nombre_por_disparadores(texto: str, valor: str) -> None:
    r = _una(texto, "NOMBRE")
    assert valor not in r.texto


@pytest.mark.parametrize(
    "texto",
    [
        "afiliado con DNI",  # "DNI" no es nombre
        "3. AFILIADOS TITULARES",  # título en mayúsculas
        "el afiliado La consulta",  # palabra vacía tras el disparador
        "la paciente debe",
    ],
    ids=_etiqueta,
)
def test_nombre_sin_falsos_positivos(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert r.texto == texto and r.entidades == [] and r.completo


@pytest.mark.parametrize(
    "texto,valor",
    [
        ("domiciliado en calle Falsa 123, no puede", "calle Falsa 123"),
        ("vive en Av. Siempreviva 742", "Av. Siempreviva 742"),
        ("en calle 25 de Mayo 1450", "calle 25 de Mayo 1450"),
        ("Domicilio: Mitre y Roca, Tucumán", "Mitre y Roca, Tucumán"),
    ],
    ids=_etiqueta,
)
def test_domicilio(texto: str, valor: str) -> None:
    r = _una(texto, "DOMICILIO")
    assert valor not in r.texto


@pytest.mark.parametrize(
    "texto,valor",
    [
        ("Diagnóstico: insuficiencia cardíaca. Pide renovar", "insuficiencia cardíaca"),
        ("dx diabetes tipo 2", "diabetes"),
        ("padece de hipertension", "hipertension"),  # sin acento
        ("patología: cuadro no listado en el catálogo", "cuadro no listado en el catálogo"),
        ("con diagnóstico de EPOC", "EPOC"),
    ],
    ids=_etiqueta,
)
def test_dato_salud(texto: str, valor: str) -> None:
    r = _una(texto, "DATO_SALUD")
    assert valor not in r.texto


def test_dato_salud_sin_disparador_no_se_toca() -> None:
    texto = "La cobertura de diabetes se rige por la normativa vigente."
    assert anonimizar(texto, "entrada").texto == texto


# ============================================================================ falsos positivos
@pytest.mark.parametrize(
    "texto",
    [
        "Vigencia: 01/01/2025 al 31/12/2025.",
        "Rige desde 2026-01-01 hasta 2026-03-31",
        "Fecha 10.08.2025",
        "Monto $ 1.234.567,89 a reintegrar",
        "Monto $1.500.000 y 1.234.567,89 pesos",
        "Resolución 1234/2025 y Res. 123/24",
        "Usar la v2 del manual, versión 2.1.3",
        "art. 5, artículo 14 inciso b",
        "Error B-412, A-101 y C-220; Formulario F-80 y F-60",
        "Prestación PR-210 y PR-601",
        "Tope de 30 días, ahora 45 días; plazo de 5 días hábiles",
        "Error B-412. <script>alert(1)</script> ' OR 1=1 --",
        "Sección 2.1 Circuito de autorización",
        "celda '@HIPERVINCULO y '+SUMA(A1:A9)",
        "Llamar al interno 4521",
        "Afiliaciones: alta de adherentes con Formulario F-15",
    ],
    ids=_etiqueta,
)
@pytest.mark.parametrize("modo", MODOS)
def test_falsos_positivos_no_se_tocan(texto: str, modo: str) -> None:
    r = anonimizar(texto, modo)
    assert r.texto == texto
    assert r.entidades == [] and r.cantidades == {}
    assert r.completo, r.motivos


@pytest.mark.parametrize(
    "archivo",
    [
        "manual_circuitos_sia_v1.pdf",
        "manual_circuitos_sia_v2.pdf",
        "manual_circuitos_sia_solapada.pdf",
        "guia_errores_frecuentes_sia_v1.pdf",
        "normativa_internacion_domiciliaria_v1.txt",
        "normativa_internacion_domiciliaria_v2.txt",
        "planilla_prestaciones_v1.csv",
        "planilla_prestaciones_inyeccion.csv",
    ],
    ids=_etiqueta,
)
def test_documentos_sinteticos_quedan_intactos_y_completos(archivo: str) -> None:
    # Si un documento sin datos personales diera completo=False, la ingesta lo mandaría a revisión.
    extraido = extraer(SINTETICOS / archivo, archivo.rsplit(".", 1)[1])
    texto = "\n".join(p.texto for p in extraido.paginas)
    r = anonimizar(texto, "entrada")
    assert r.completo, r.motivos
    assert r.entidades == [] and r.texto == texto


# ============================================================================ orden de las regex
@pytest.mark.parametrize(
    "texto,esperado",
    [
        ("CUIL 20-30111222-0", "CUIL <CUIL>"),
        ("CUIL 20301112220", "CUIL <CUIL>"),
        ("tel 381-4556677", "tel <TELEFONO>"),
        ("381-4556677", "<TELEFONO>"),
        ("juan30111222@ejemplo.test", "<EMAIL>"),
        ("afiliado 30111222/01", "afiliado <AFILIADO>"),
        ("DNI 30.111.222, CUIL 20-30111222-0", "DNI <DNI>, CUIL <CUIL>"),
    ],
    ids=_etiqueta,
)
def test_orden_especificos_primero(texto: str, esperado: str) -> None:
    r = anonimizar(texto, "entrada")
    assert r.texto == esperado and r.completo
    assert "<DNI>" not in r.texto or "DNI <DNI>" in esperado


def test_orden_de_reglas_respeta_docs07() -> None:
    assert service.TIPOS[:6] == ("EMAIL", "CUIL", "AFILIADO", "MATRICULA", "TELEFONO", "DNI")


# ============================================================================ idempotencia
TEXTOS_IDEMPOTENCIA = [c["texto"] for c in CONSULTAS] + [
    "CUIL 20-30111222-5 y DNI 30 111 222",
    "Domicilio: Mitre 450; Diagnóstico: asma; el Sr. Juan Pérez",
    "código 123456789012 y mail juan@intranet",
]


@pytest.mark.parametrize("texto", TEXTOS_IDEMPOTENCIA, ids=_etiqueta)
@pytest.mark.parametrize("modo", MODOS)
def test_idempotencia(texto: str, modo: str) -> None:
    primera = anonimizar(texto, modo)
    segunda = anonimizar(primera.texto, modo)
    assert segunda.texto == primera.texto
    assert segunda.cantidades == {}
    assert segunda.completo == (primera.completo or set(primera.motivos) == {MOTIVO_CUIL_DV_INVALIDO})


# ============================================================================ completo en ambos modos
@pytest.mark.parametrize(
    "texto,motivo",
    [
        ("Expediente 1234567890123456789 en trámite", MOTIVO_NUMERO_RESIDUAL),
        ("código interno 12.345.678.901", MOTIVO_NUMERO_RESIDUAL),
        ("EXP30111222 pendiente", MOTIVO_NUMERO_RESIDUAL),
        ("escribir a juan@intranet", MOTIVO_EMAIL_RESIDUAL),
        ("DNI 1234 incompleto", MOTIVO_CONTEXTO_SIN_MARCAR),
        ("afiliado N° 123 provisorio", MOTIVO_CONTEXTO_SIN_MARCAR),
    ],
    ids=_etiqueta,
)
@pytest.mark.parametrize("modo", MODOS)
def test_completo_false_con_patrones_sospechosos(texto: str, motivo: str, modo: str) -> None:
    r = anonimizar(texto, modo)
    assert r.completo is False
    assert motivo in r.motivos


@pytest.mark.parametrize("modo", MODOS)
def test_completo_true_cuando_todo_quedo_marcado(modo: str) -> None:
    r = anonimizar("DNI 30.111.222, tel. 381-4556677, correo maria.gomez@ejemplo.test", modo)
    assert r.completo and r.motivos == ()
    assert r.entidades == ["EMAIL", "TELEFONO", "DNI"]


def test_salida_reaparece_entidad_del_original() -> None:
    original = "Llama la afiliada María Gómez, DNI 30.111.222. Diagnóstico: insuficiencia cardíaca."
    sugerencia = "Indicale a Gómez que presente el Formulario F-32 por su insuficiencia cardíaca."
    r = anonimizar(sugerencia, "salida", texto_original=original)
    assert r.completo is False and MOTIVO_REAPARECE_ORIGINAL in r.motivos
    assert "Gómez" not in r.texto and "insuficiencia" not in r.texto
    assert r.texto == "Indicale a <NOMBRE> que presente el Formulario F-32 por su <DATO_SALUD>."


def test_salida_sin_reapariciones_es_completa() -> None:
    original = "Llama la afiliada María Gómez, DNI 30.111.222."
    r = anonimizar("Adjuntar el Formulario F-32 [F1].", "salida", texto_original=original)
    assert r.completo and r.texto == "Adjuntar el Formulario F-32 [F1]."


def test_texto_excedido_falla_cerrado_sin_devolver_texto() -> None:
    for modo in MODOS:
        r = anonimizar("a" * (MAX_CARACTERES + 1), modo)
        assert r.texto == "" and r.completo is False and r.motivos == (MOTIVO_TEXTO_EXCEDIDO,)


def test_modo_invalido_y_tipo_invalido() -> None:
    with pytest.raises(ValueError):
        anonimizar("texto", "otro")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        anonimizar(None, "entrada")  # type: ignore[arg-type]


def test_texto_vacio() -> None:
    r = anonimizar("", "entrada")
    assert r.texto == "" and r.completo and r.entidades == []


def test_resultado_no_lleva_valores() -> None:
    r = anonimizar("DNI 30.111.222, CUIL 20-30111222-0, afiliada María Gómez", "entrada")
    assert "30.111.222" not in repr(r) and "María" not in repr(r)
    assert r.cantidades == {"CUIL": 1, "DNI": 1, "NOMBRE": 1}


def test_marcar_sospechosos_para_revision_ex08() -> None:
    assert marcar_sospechosos("Expediente 123456789012 y juan@intranet") == (
        "Expediente ⟦123456789012⟧ y ⟦juan@intranet⟧"
    )
    assert marcar_sospechosos("Sin datos: F-80, 01/01/2025") == "Sin datos: F-80, 01/01/2025"


def test_logs_solo_con_codigos(caplog) -> None:
    caplog.set_level(logging.DEBUG)
    anonimizar("DNI 30.111.222, CUIL 20-30111222-5, código 123456789012, juan@intranet", "salida")
    assert "anonimizacion" in caplog.text or "anonimización" in caplog.text
    for valor in ("30.111.222", "30111222", "20-30111222-5", "123456789012", "juan@intranet"):
        assert valor not in caplog.text


# ============================================================================ Unicode y espacios raros
@pytest.mark.parametrize(
    "texto,tipo",
    [
        ("DNI 30.111.222", "DNI"),  # NBSP
        ("DNI 30 111 222", "DNI"),  # espacios finos
        ("CUIL 20‐30111222–0", "CUIL"),  # guion Unicode y guion medio
        ("CUIL 20−30111222−0", "CUIL"),  # signo menos
        ("DNI 30.111​.222", "DNI"),  # ancho cero dentro del número
        ("DNI ３０１１１２２２", "DNI"),  # dígitos de ancho completo
        ("correo maria.gomez＠ejemplo.test", "EMAIL"),  # arroba de ancho completo
        ("tel. 381‑4556677", "TELEFONO"),
        ("la paciente Laura Sosa", "NOMBRE"),
    ],
    ids=_etiqueta,
)
def test_unicode_y_espacios_raros(texto: str, tipo: str) -> None:
    r = _una(texto, tipo)
    assert not any(c.isdigit() for c in r.texto) and "@" not in r.texto and " " not in r.texto


# ============================================================================ rendimiento adversarial
N = MAX_CARACTERES
ADVERSARIALES = {
    "letras": "a" * N,
    "digitos": "1" * N,
    "digitos_puntos": "1." * (N // 2),
    "digitos_espacios": "1 " * (N // 2),
    "arrobas": "a@" * (N // 2),
    "email_largo": ("a" * 60 + "@") * (N // 61),
    "dominio_largo": "a@" + "b." * (N // 2 - 2),
    "disparadores_nombre": "Sr. " * (N // 4),
    "nombres_largos": "Sr. Juan " * (N // 9),
    "domicilio": "calle " + "Falsa " * (N // 6 - 1),
    "salud": "diagnóstico: " * (N // 13),
    "dni_contexto": "DNI " * (N // 4),
    "telefono": "tel. " + "1-" * (N // 2 - 3),
    "separadores": "1.1-1 " * (N // 6),
    "montos": "$1." * (N // 3),
    "cuil_parcial": "20-3011122 " * (N // 11),
    "mixto": "afiliado 1/ M.P. 1 " * (N // 19),
}


@pytest.mark.parametrize("nombre", list(ADVERSARIALES))
def test_rendimiento_entradas_adversariales(nombre: str) -> None:
    texto = ADVERSARIALES[nombre][:N]
    inicio = time.perf_counter()
    for modo in MODOS:
        anonimizar(texto, modo)
    assert time.perf_counter() - inicio < 2.0, nombre


# ============================================================================ casos C01–C17 de data/
@pytest.mark.parametrize("caso", CONSULTAS, ids=[c["id"] for c in CONSULTAS])
@pytest.mark.parametrize("modo", MODOS)
def test_consultas_sinteticas_contra_entidades_esperadas(caso: dict, modo: str) -> None:
    r = anonimizar(caso["texto"], modo)
    esperados = caso["datos_personales"]
    assert r.completo, r.motivos
    assert r.cantidades == dict(Counter(e["tipo"] for e in esperados))
    for e in esperados:
        assert e["valor"] not in r.texto, e["tipo"]
        assert e["marcador"] in r.texto
    if not esperados:
        assert r.texto == caso["texto"] and r.entidades == []
    # Los códigos del sistema y de formulario no se anonimizan.
    for codigo in ("B-412", "A-101", "C-220", "PR-210"):
        assert (codigo in r.texto) == (codigo in caso["texto"])


def test_cubre_c01_a_c17() -> None:
    assert [c["id"] for c in CONSULTAS] == [f"C{i:02d}" for i in range(1, 18)]
    assert {e["tipo"] for c in CONSULTAS for e in c["datos_personales"]} == set(service.TIPOS)
