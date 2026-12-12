"""Carga por la API los documentos sintéticos de la demo (data/sinteticos/manifiesto.json). Idempotente.

    python infra/cargar_demo.py [--url https://localhost] [--verificar-tls] [--con-revision]

Entra como `referente1` con la contraseña de demo (AIMA_LOGIN_PASSWORD o LOGIN_MOCK_PASSWORD del .env;
nunca se imprime). Carga solo las versiones que terminan INDEXADA; con `--con-revision` suma un PDF
escaneado vacío, que queda PARA_REVISION (EX-09). Reutiliza el cliente de `humo.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import time
from typing import Any

from humo import (
    DATOS,
    ESTADOS_FINALES_VERSION,
    Cliente,
    Falla,
    catalogo,
    codigo,
    id_por,
    leer_password,
    multipart,
)

ARCHIVO_REVISION = "pdf_vacio.pdf"


def versiones_demo(con_revision: bool) -> list[dict[str, Any]]:
    manifiesto = json.loads((DATOS / "manifiesto.json").read_text(encoding="utf-8"))["versiones"]
    return [
        v
        for v in manifiesto
        if (v["estado_esperado"] == "INDEXADA" and not v["requiere_ocr"] and not v["celdas_escapadas"])
        or (con_revision and v["archivo"] == ARCHIVO_REVISION)
    ]


def cargar(c: Cliente, con_revision: bool, timeout: float) -> None:
    secciones, tipos = catalogo(c, "seccion"), catalogo(c, "tipo_documento")
    st, pagina, _ = c.pedir("GET", "/api/v1/documentos?tamano=100")
    if st != 200:
        raise Falla(f"listar documentos: HTTP {st}")
    ids = {d["titulo"]: d["id"] for d in pagina["items"]}
    for v in versiones_demo(con_revision):
        titulo = v["documento"]
        if titulo not in ids:
            alta = {
                "seccion_id": id_por(secciones, "nombre", v["seccion"]),
                "tipo_documento_id": id_por(tipos, "codigo", v["tipo_documento"]),
                "titulo": titulo,
            }
            st, doc, _ = c.pedir("POST", "/api/v1/documentos", alta)
            if st != 201:
                raise Falla(f"alta de «{titulo}»: HTTP {st} {codigo(doc)}")
            ids[titulo] = doc["id"]
        ruta = f"/api/v1/documentos/{ids[titulo]}/versiones"
        st, actuales, _ = c.pedir("GET", ruta)
        if any(str(a["vigencia_desde"]) == v["vigencia_desde"] for a in actuales):
            print(f"  [--]  {v['archivo']}: ya estaba")
            continue
        campos = {"vigencia_desde": v["vigencia_desde"]}
        if v["vigencia_hasta"]:
            campos["vigencia_hasta"] = v["vigencia_hasta"]
        crudo, tipo = multipart(campos, DATOS / v["archivo"])
        st, nueva, _ = c.pedir("POST", ruta, crudo=crudo, tipo=tipo)
        if st != 201:
            raise Falla(f"carga de {v['archivo']}: HTTP {st} {codigo(nueva)}")
        fin = time.monotonic() + timeout
        estado = nueva["estado"]
        while estado not in ESTADOS_FINALES_VERSION:
            if time.monotonic() > fin:
                raise Falla(f"{v['archivo']} sigue en {estado} (¿worker caído?)")
            time.sleep(2)
            st, actuales, _ = c.pedir("GET", ruta)
            estado = next(a["estado"] for a in actuales if a["numero"] == nueva["numero"])
        esperado = "PARA_REVISION" if v["archivo"] == ARCHIVO_REVISION else "INDEXADA"
        if estado != esperado:
            raise Falla(f"{v['archivo']}: quedó {estado}, se esperaba {esperado}")
        print(f"  [OK]  {v['archivo']}: versión {nueva['numero']} {estado}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=os.environ.get("AIMA_URL", "https://localhost"))
    ap.add_argument("--verificar-tls", action="store_true", help="valida el certificado (dominio real)")
    ap.add_argument("--con-revision", action="store_true", help="suma un documento que queda PARA_REVISION")
    ap.add_argument("--timeout", type=float, default=300, help="segundos de espera por versión")
    a = ap.parse_args()
    ctx = ssl.create_default_context()
    if not a.verificar_tls:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    try:
        c = Cliente(a.url, ctx)
        c.login("referente1", leer_password())
        cargar(c, a.con_revision, a.timeout)
    except (Falla, OSError) as e:
        print(f"  [FALLA] {e}")
        return 1
    print("DEMO CARGADA")
    return 0


if __name__ == "__main__":
    sys.exit(main())
