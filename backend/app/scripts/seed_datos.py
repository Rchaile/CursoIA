"""Datos del seed inicial de AIMA (docs/04-modelo-datos.md, sección "Seed inicial").

Fuente única de los códigos de catálogo, módulos, secciones, perfiles y usuarios sembrados. La usan
`seed.py` (carga en la base) y `generar_sinteticos.py` (autocontrol del set sintético). Este módulo
no importa nada del backend ni de SQLAlchemy, para que el generador pueda usarlo sin dependencias.

Todo es ficticio (CLAUDE.md, principio 9). Códigos en MAYÚSCULAS_GUIONES_BAJOS sin tildes.
"""

from __future__ import annotations

CATALOGOS: dict[str, tuple[tuple[str, str], ...]] = {
    # Propuesta pendiente de validar (docs/04).
    "TIPO_CONSULTA": (
        ("USO_SISTEMA", "Uso del sistema"),
        ("CIRCUITO_ADMINISTRATIVO", "Circuito administrativo"),
        ("ERROR", "Error"),
        ("NORMATIVA", "Normativa"),
    ),
    "CATEGORIA": (
        ("AUTORIZACIONES", "Autorizaciones"),
        ("INTERNACION", "Internación"),
        ("AFILIACION", "Afiliación"),
        ("FACTURACION", "Facturación"),
        ("ACCESO_PERMISOS", "Acceso/permisos"),
        ("OTROS", "Otros"),
    ),
    "CANAL": (
        ("TELEFONO", "Teléfono"),
        ("CORREO", "Correo"),
        ("TICKET", "Ticket"),
        ("PRESENCIAL", "Presencial"),
    ),
    # Área del solicitante (aprobado por la desarrolladora 2026-12-03).
    "AREA": (
        ("FILIALES", "Filiales"),
        ("CASA_CENTRAL", "Casa central"),
        ("PRESTADORES", "Prestadores"),
        ("AFILIADOS", "Afiliados"),
        ("GERENCIAS", "Gerencias"),
    ),
    # Aprobado por la desarrolladora 2026-12-03.
    "TIPO_DOCUMENTO": (
        ("MANUAL_USUARIO", "Manual de usuario"),
        ("RESOLUCION", "Resolución"),
        ("NORMATIVA", "Normativa"),
        ("GUIA_USO", "Guía de uso"),
        ("MEMORANDUM", "Memorándum"),
        ("OTROS", "Otros documentos"),
    ),
    # Marcas de resolución (docs/04: códigos fijos; no son estados).
    "MARCA_RESOLUCION": (
        ("SIN_DOCUMENTACION", "Sin documentación"),
        ("RESOLUCION_MANUAL", "Resolución manual"),
        ("RESOLUCION_NIVEL_2", "Resolución de Nivel 2"),
        ("FUERA_DE_ALCANCE", "Fuera de alcance"),
        ("CONTROL_SUPERVISOR", "Control de supervisor"),
    ),
    # Destino de una derivación a Nivel 2.
    "AREA_NIVEL2": (
        ("SISTEMAS", "Área de Sistemas"),
        ("REFERENTE_FUNCIONAL_SIA", "Referente Funcional SIA"),
    ),
}

# (codigo, nombre, en_piloto inicial). FAR y PRE quedan fuera del piloto para probar EX-10.
MODULOS: tuple[tuple[str, str, bool], ...] = (
    ("SIA", "SIA", True),
    ("FAR", "Farmacia", False),
    ("PRE", "Prestadores", False),
)

SECCIONES: dict[str, tuple[str, ...]] = {
    "SIA": (
        "Autorizaciones",
        "Internación domiciliaria",
        "Afiliaciones",
        "Facturación",
        "Errores del sistema",
    ),
}

# Perfiles de docs/02 (los permisos se resuelven por código de perfil en el backend; docs/07).
PERFILES: tuple[tuple[str, str], ...] = (
    ("OPERADOR", "Operador"),
    ("SUPERVISOR", "Supervisor"),
    ("REFERENTE", "Referente"),
    ("ADMIN", "Administrador"),
    ("AUDITOR", "Auditor"),
)

# (id_login, nombre, perfil inicial). Deben coincidir con USUARIOS de login-mock/main.py.
USUARIOS: tuple[tuple[str, str, str], ...] = (
    ("operador1", "Operador Uno", "OPERADOR"),
    ("operador2", "Operador Dos", "OPERADOR"),
    ("supervisor1", "Supervisora Uno", "SUPERVISOR"),
    ("referente1", "Referente SIA", "REFERENTE"),
    ("admin1", "Administración", "ADMIN"),
    ("auditor1", "Auditoría", "AUDITOR"),
)


def codigos_catalogo(tipo: str) -> frozenset[str]:
    """Códigos del seed para un tipo de catálogo (KeyError si el tipo no existe)."""
    return frozenset(codigo for codigo, _ in CATALOGOS[tipo])
