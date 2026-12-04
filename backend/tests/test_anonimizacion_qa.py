"""QA adversarial del anonimizador de doble pasada (T-15; docs/07, CP-11, HU-16, EX-08).

Escrito por qa-pruebas contra el comportamiento del documento, no contra la implementación.
Regla de oro: un dato personal puede quedar sin marcar solo si `completo=False` (falla cerrada).
Lo que pasa en silencio (`completo=True` con el dato visible) es una fuga.

Los bugs confirmados quedan como `xfail(strict=True)`: cuando se corrijan, el test pasa a XPASS y
falla, avisando que hay que quitar la marca.

Los ids de parametrización son etiquetas, nunca el valor: `pytest -v` no debe mostrar DNI/CUIL/email.
"""

import logging
import time

import pytest

from app.modules.anonimizacion.service import (
    MAX_CARACTERES,
    MOTIVO_CONTEXTO_SIN_MARCAR,
    MOTIVO_CUIL_DV_INVALIDO,
    MOTIVO_EMAIL_RESIDUAL,
    MOTIVO_NUMERO_RESIDUAL,
    MOTIVO_REAPARECE_ORIGINAL,
    MOTIVO_TEXTO_EXCEDIDO,
    anonimizar,
)

MOTIVOS_VALIDOS = {
    MOTIVO_CONTEXTO_SIN_MARCAR,
    MOTIVO_CUIL_DV_INVALIDO,
    MOTIVO_EMAIL_RESIDUAL,
    MOTIVO_NUMERO_RESIDUAL,
    MOTIVO_REAPARECE_ORIGINAL,
    MOTIVO_TEXTO_EXCEDIDO,
}
MODOS = ("entrada", "salida")


def _sin_fuga(texto: str, valor: str, modo: str = "entrada", **kw: str) -> None:
    """Invariante de seguridad: el valor no queda visible, o si queda, completo=False."""
    r = anonimizar(texto, modo, **kw)
    if valor in r.texto:
        assert not r.completo, "fuga silenciosa: el dato quedó visible con completo=True"
    for m in r.motivos:
        assert m in MOTIVOS_VALIDOS


def _marcado(texto: str, valor: str, tipo: str, modo: str = "entrada") -> None:
    r = anonimizar(texto, modo)
    assert valor not in r.texto
    assert f"<{tipo}>" in r.texto
    assert tipo in r.entidades


# ============================================================================ DNI
@pytest.mark.parametrize(
    "texto,valor",
    [
        ("DNI 30111222", "30111222"),
        ("DNI 3011122", "3011122"),
        ("dni:30111222", "30111222"),
        ("DNI30111222", "30111222"),
        ("D.N.I.:30.111.222", "30.111.222"),
        ("(DNI 30111222)", "30111222"),
        ("https://x.test/afiliado?dni=30111222", "30111222"),
        ("su documento termina en\n30111222", "30111222"),
        ("DNI 30 111.222", "30 111.222"),
        ("DNI nº 30111222", "30111222"),
        ("DNI N.º 30111222", "30111222"),
        ("DNI\n30111222", "30111222"),
        ("DNI 30.111.222.", "30.111.222"),
        ("dni n° 7123456", "7123456"),
        ("(30111222)", "30111222"),
    ],
    ids=[f"dni-{i}" for i in range(15)],
)
@pytest.mark.parametrize("modo", MODOS)
def test_dni_formatos_raros_se_marcan(texto: str, valor: str, modo: str) -> None:
    _marcado(texto, valor, "DNI", modo)


@pytest.mark.parametrize(
    "texto,valor",
    [
        ("ver https://x.test/p/30111222", "30111222"),
        ("el DNI es 30.111-222", "30.111-222"),
        ("30-111-222", "30-111-222"),
        ("3 0 1 1 1 2 2 2", "3 0 1 1 1 2 2 2"),
        ("DNI 3 0 1 1 1 2 2 2", "3 0 1 1 1 2 2 2"),
        ("DNI 30111\n222", "30111\n222"),
    ],
    ids=["url-path", "puntos-guion", "guiones", "espaciado", "espaciado-ctx", "salto-ctx"],
)
def test_dni_no_marcado_falla_cerrada(texto: str, valor: str) -> None:
    """No se reemplaza, pero completo=False: aceptable (EX-08 / PARA_REVISION)."""
    r = anonimizar(texto, "entrada")
    assert valor in r.texto
    assert not r.completo


@pytest.mark.parametrize(
    "texto", ["３０１１１２２２", "DNI ３０１１１２２２", "DNI 3０111222"], ids=["fw", "fw-ctx", "fw-mixto"]
)
def test_dni_digitos_ancho_completo(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert "<DNI>" in r.texto
    assert not any(c.isdigit() for c in r.texto)


@pytest.mark.parametrize("texto", ["30​111222", "DNI 30​111​222", "DNI 30⁠111﻿222"], ids=["zw1", "zw2", "zw3"])
def test_dni_ancho_cero(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert r.texto.endswith("<DNI>")
    assert r.completo


# --- Fugas silenciosas confirmadas (BLOQUEANTE): números de 7+ dígitos que la red residual no ve.


@pytest.mark.parametrize("texto", ["DNI 30,111,222", "el 30,111,222 figura"], ids=["ctx", "sin-ctx"])
def test_dni_con_comas_no_fuga(texto: str) -> None:
    _sin_fuga(texto, "30,111,222")


@pytest.mark.parametrize(
    "texto,valor",
    [("consulta 30111\n222 ayer", "30111\n222"), ("DNI 30.111.\n222", "30.111.\n222")],
    ids=["sin-ctx", "ctx-puntos"],
)
def test_dni_salto_de_linea_no_fuga(texto: str, valor: str) -> None:
    _sin_fuga(texto, valor)


@pytest.mark.parametrize(
    "texto,valor",
    [("dni 30_111_222", "30_111_222"), ("DNI 30·111·222", "30·111·222"), ("DNI 30'111'222", "30'111'222")],
    ids=["guion-bajo", "punto-medio", "apostrofo"],
)
def test_dni_separadores_raros_no_fuga(texto: str, valor: str) -> None:
    _sin_fuga(texto, valor)


@pytest.mark.parametrize(
    "texto,valor", [("DNI 3O111222", "3O111222"), ("DNI ЗO111222", "ЗO111222")], ids=["O-latina", "cirilico"]
)
def test_dni_homoglifos_no_fuga(texto: str, valor: str) -> None:
    _sin_fuga(texto, valor)


# ============================================================================ CUIL / CUIT
@pytest.mark.parametrize(
    "texto",
    [
        "CUIL 20-30111222-0",
        "CUIL 20301112220",
        "20-30111222-0",
        "20301112220",
        "CUIT 30-71234567-1",
        "cuil 27-35666777-3",
    ],
    ids=["20-guiones", "20-sin", "20-sin-ctx", "20-sin-ctx-sin-guion", "30-valido", "27"],
)
@pytest.mark.parametrize("modo", MODOS)
def test_cuil_valido_se_marca_completo(texto: str, modo: str) -> None:
    r = anonimizar(texto, modo)
    assert "<CUIL>" in r.texto
    assert not any(c.isdigit() for c in r.texto)
    assert r.completo
    assert "DNI" not in r.entidades


@pytest.mark.parametrize(
    "texto",
    ["CUIL 23-30111222-1", "CUIL 24301112221", "CUIT 33-71234567-1", "CUIL 34-12345678-1"],
    ids=["23", "24", "33", "34"],
)
def test_cuil_dv_invalido_marcado_y_falla_cerrada(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert "<CUIL>" in r.texto
    assert not any(c.isdigit() for c in r.texto)
    assert MOTIVO_CUIL_DV_INVALIDO in r.motivos
    assert not r.completo


# ============================================================================ email
@pytest.mark.parametrize(
    "texto",
    [
        "Juan.Perez@Mesa.Sub.Ejemplo.Test",
        "correo: JUAN.PEREZ+mesa@sub.dominio.ejemplo.test",
        "a+tag@x.y.test.",
        "(maria.gomez@ejemplo.test)",
    ],
    ids=["mayus-sub", "tag-mayus", "tag-punto-final", "parentesis"],
)
def test_email_variantes(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert "@" not in r.texto
    assert r.cantidades.get("EMAIL") == 1
    assert r.completo


@pytest.mark.parametrize("texto", ["juan@ejemplo", "juan@ejemplo.c"], ids=["sin-tld", "tld-1"])
def test_email_malformado_falla_cerrada(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert MOTIVO_EMAIL_RESIDUAL in r.motivos


# ============================================================================ teléfono
@pytest.mark.parametrize(
    "texto",
    [
        "+54 9 11 4567-8901",
        "011 4567-8901",
        "(011) 4567-8901",
        "15-4567-8901",
        "11 15 4567 8901",
        "+5491145678901",
        "+54 (11) 4567-8901",
        "tel: 4567 8901",
        "cel 11-2345-6789",
        "llamá al 011 15 4567-8901 int 22",
    ],
    ids=[f"tel-{i}" for i in range(10)],
)
def test_telefonos_argentinos(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert "<TELEFONO>" in r.texto
    assert "4567" not in r.texto and "2345" not in r.texto
    assert r.completo


# ============================================================================ afiliado / matrícula
@pytest.mark.parametrize(
    "texto,valor",
    [
        ("afiliado 123456/01", "123456/01"),
        ("N° de afiliado 1234567/01", "1234567/01"),
        ("afiliado: 12345678", "12345678"),
        ("afiliado 123456-01", "123456-01"),
        ("credencial 1234567890/12", "1234567890/12"),
    ],
    ids=[f"afil-{i}" for i in range(5)],
)
def test_afiliado(texto: str, valor: str) -> None:
    _marcado(texto, valor, "AFILIADO")


@pytest.mark.parametrize(
    "texto",
    ["matrícula 4521", "M.P.4521", "MN 123456", "matricula nacional 123456", "M.P. N° 4521"],
    ids=list("abcde"),
)
def test_matricula(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert r.texto.endswith("<MATRICULA>")
    assert r.completo


# ============================================================================ nombres
@pytest.mark.parametrize(
    "texto,valor",
    [
        ("afiliada María José Fernández Ruiz", "Fernández"),
        ("paciente José Ángel Núñez", "Núñez"),
        ("Sra. Ñañez-Ortiz pidió", "Ortiz"),
        ("la afiliada María del Carmen López", "López"),
        ("Dra. Ruiz Díaz", "Díaz"),
        ("beneficiario JUAN PEREZ", "PEREZ"),
    ],
    ids=[f"nom-{i}" for i in range(6)],
)
def test_nombres_tras_disparador(texto: str, valor: str) -> None:
    _marcado(texto, valor, "NOMBRE")


def test_nombre_apellido_con_dos_conectores() -> None:
    _sin_fuga("la afiliada Ana de los Santos llamó", "Santos")


@pytest.mark.parametrize(
    "texto", ["titular: Pérez García, Juan", "paciente: MARTÍNEZ, Ana"], ids=["mixto", "mayus"]
)
def test_nombre_formato_apellido_coma_nombre(texto: str) -> None:
    _sin_fuga(texto, texto.rsplit(", ", 1)[1])


def test_nombre_con_apostrofo() -> None:
    _sin_fuga("el Sr. O'Connor reclama", "Connor")


# ============================================================================ domicilio
@pytest.mark.parametrize(
    "texto,valor",
    [
        ("calle San Martín 1234", "1234"),
        ("Av. Belgrano N° 450", "450"),
        ("domicilio: Mitre 123", "Mitre"),
        ("B° San Martín casa 5", "San Martín"),
        ("pasaje Los Andes 55", "Andes"),
    ],
    ids=[f"dom-{i}" for i in range(5)],
)
def test_domicilio(texto: str, valor: str) -> None:
    _marcado(texto, valor, "DOMICILIO")


def test_domicilio_disparador_sin_dos_puntos() -> None:
    _sin_fuga("tiene domicilio en San Juan 345", "San Juan 345")


# ============================================================================ salud
@pytest.mark.parametrize(
    "texto",
    ["diagnóstico: diabetes tipo 2", "dx HIV", "padece de cáncer", "patología: insuficiencia cardíaca"],
    ids=list("abcd"),
)
def test_dato_salud_con_disparador(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert "<DATO_SALUD>" in r.texto


# ============================================================================ falsos positivos
@pytest.mark.parametrize(
    "texto",
    [
        "10/08/2025",
        "2025-08-10",
        "10.08.2025",
        "10-08-25",
        "$ 1.234.567",
        "$12.345.678,90",
        "1.234.567,00",
        "a las 10:30 hs",
        "a las 10:30:15",
        "15%",
        "15,5%",
        "Res. 1234/2025",
        "Decreto 1234/2025",
        "art. 14 inc. 3",
        "art. 12345",
        "versión 1.2.3",
        "v2.10.1234",
        "error B-412",
        "formulario F-60",
        "Ley 25.326",
        "Ley N° 25.326",
        "Res. 1234/2025 del 10/08/2025 por $ 12.345.678,90",
    ],
    ids=[f"fp-{i}" for i in range(22)],
)
@pytest.mark.parametrize("modo", MODOS)
def test_no_toca_fechas_montos_normas_codigos(texto: str, modo: str) -> None:
    r = anonimizar(texto, modo)
    assert r.texto == texto
    assert r.entidades == []
    assert r.completo


@pytest.mark.parametrize(
    "texto",
    ["id 123e4567-e89b-12d3-a456-426614174000", "550e8400-e29b-41d4-a716-446655440000"],
    ids=["ctx", "solo"],
)
def test_uuid_intacto(texto: str) -> None:
    r = anonimizar(texto, "entrada")
    assert r.texto == texto


def test_expediente_gde_intacto() -> None:
    texto = "expediente EX-2025-12345678-GDEBA"
    assert anonimizar(texto, "entrada").texto == texto


def test_marcadores_idempotentes() -> None:
    r1 = anonimizar("afiliada María Gómez DNI 30.111.222 CUIL 20-30111222-0 mail a@b.test", "entrada")
    r2 = anonimizar(r1.texto, "salida")
    assert r2.texto == r1.texto
    assert r2.completo
    assert r2.entidades == []


# ============================================================================ modo salida
@pytest.mark.parametrize(
    "original,salida,valor",
    [
        ("DNI 30.111.222", "el afiliado 30111222 tiene", "30111222"),
        ("DNI 30111222", "el 30.111.222 tiene", "30.111.222"),
        ("CUIL 20-30111222-0", "su 20301112220 figura", "20301112220"),
        ("tel 381-4556677", "llamar 3814556677", "3814556677"),
        ("afiliada María Gómez", "GÓMEZ debe", "GÓMEZ"),
        ("Sr. Juan Pérez", "Juan debe", "Juan"),
        ("diagnóstico: diabetes", "por su diabetes", "diabetes"),
        ("afiliado 123456/01", "el 123456-01 debe", "123456-01"),
    ],
    ids=[f"sal-{i}" for i in range(8)],
)
def test_salida_reaparece_reformateado_no_fuga(original: str, salida: str, valor: str) -> None:
    _sin_fuga(salida, valor, "salida", texto_original=original)


def test_salida_nombre_sin_tilde() -> None:
    _sin_fuga("Gomez debe presentar el F-80", "Gomez", "salida", texto_original="afiliada María Gómez")


def test_salida_domicilio_sin_disparador() -> None:
    _sin_fuga("vive en Falsa 123", "Falsa 123", "salida", texto_original="calle Falsa 123")


def test_salida_ignora_texto_original_en_entrada() -> None:
    r = anonimizar("Juan debe", "entrada", texto_original="Sr. Juan Pérez")
    assert r.texto == "Juan debe"


# ============================================================================ privacidad de logs y motivos
VALORES = ("30111222", "30.111.222", "20-30111222-0", "maria.gomez@ejemplo.test", "Gómez", "4556677")


def test_ni_logs_ni_motivos_ni_repr_contienen_valores(caplog: pytest.LogCaptureFixture) -> None:
    texto = (
        "afiliada María Gómez DNI 30.111.222 CUIL 20-30111225-0 correo maria.gomez@ejemplo.test "
        "tel 381-4556677 y además 99999999999999 y DNI 30,111,222"
    )
    with caplog.at_level(logging.DEBUG):
        r = anonimizar(texto, "salida", texto_original=texto)
        anonimizar("x" * (MAX_CARACTERES + 1), "entrada")
    assert not r.completo
    volcado = caplog.text + " ".join(str(rec.__dict__) for rec in caplog.records)
    for v in (*VALORES, "99999999999999", "30111225"):
        assert v not in volcado
        assert all(v not in m for m in r.motivos)
        assert all(v not in e for e in r.entidades)
    assert set(r.motivos) <= MOTIVOS_VALIDOS


def test_texto_excedido_vacio_y_falla_cerrada() -> None:
    r = anonimizar("DNI 30111222 " * 10_000, "salida")
    assert r.texto == ""
    assert r.motivos == (MOTIVO_TEXTO_EXCEDIDO,)
    assert not r.completo


# ============================================================================ backtracking
ADVERSARIALES = {
    "email-a": "a" * 99_990 + "@",
    "email-puntos": "a." * 49_990 + "@",
    "email-dominio": "a@" + "b-." * 33_000,
    "digitos-esp": "1 " * 49_999,
    "digitos-punto": "1." * 49_999,
    "nombre": "Sr. " + "Aa de " * 16_000,
    "domicilio": "calle " + "x " * 49_990,
    "salud": "diagnóstico " * 8_000,
    "afiliado": "afiliado " + "1 " * 49_990,
    "telefono": "+54 9 " * 16_000,
    "matricula": "M.P. " * 20_000,
    "cuil": "20-" * 33_000,
    "dni-ctx": "DNI: 1-2.3 " * 9_000,
    "nro": "N° " * 33_000,
    "clausula": "domicilio:" * 10_000,
}


@pytest.mark.parametrize("clave", list(ADVERSARIALES))
def test_sin_backtracking_catastrofico(clave: str) -> None:
    texto = ADVERSARIALES[clave][:MAX_CARACTERES]
    t0 = time.perf_counter()
    anonimizar(texto, "salida", texto_original=texto)
    assert time.perf_counter() - t0 < 3.0
