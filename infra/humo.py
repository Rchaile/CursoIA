#!/usr/bin/env python3
"""Prueba de humo de AIMA contra la app desplegada (T-20a). Solo biblioteca estándar.

Recorrido (docs/16-runbook-servidor.md):
  1. GET /api/v1/salud (db, ia y circuito ok).
  2. referente1: alta del documento "Manual de Circuitos SIA" y carga de las versiones 1 y 2
     sintéticas (data/sinteticos), esperando a que el worker las deje en INDEXADA.
  3. operador1: registra la consulta sintética de demo C17 (con asunto), pide la sugerencia y
     verifica citas [F1], fuentes y confianza; registra la respuesta (ACEPTADA) y cierra.
  4. GET /consultas/{id}: estado CERRADA, respuesta y sugerencia visibles.
  5. (--logs) Revisa los logs de backend y worker con `docker compose logs`: ningún dato
     personal sintético y líneas `http` / `ia.generar` con status, ms y tokens.

Idempotente con los documentos: si ya existen (título y vigencia), los reutiliza. Cada corrida
registra una consulta nueva (sintética).

Uso (desde la raíz del repo):
  python3 infra/humo.py                               # https://localhost, acepta el cert local
  python3 infra/humo.py --url https://aima.ejemplo.org --verificar-tls
  python3 infra/humo.py --url https://203.0.113.10 --logs
La contraseña de demo se toma de AIMA_LOGIN_PASSWORD o de LOGIN_MOCK_PASSWORD en .env y nunca
se imprime. Sale con código 0 si todo pasó y 1 si algo falló.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
DATOS = RAIZ / "data" / "sinteticos"
TITULO_DOC = "Manual de Circuitos SIA"
VERSIONES = (  # (archivo, vigencia_desde, vigencia_hasta) — data/sinteticos/manifiesto.json
    ("manual_circuitos_sia_v1.pdf", "2025-01-01", "2025-12-31"),
    ("manual_circuitos_sia_v2.pdf", "2026-01-01", None),
)
CONSULTA_DEMO = "C17"  # data/sinteticos/consultas.jsonl: cita la v1 vigente a la fecha (F-60)
ASUNTO = "Error B-412 al autorizar una resonancia"
ESTADOS_FINALES_VERSION = {"INDEXADA", "PARA_REVISION", "ERROR", "ARCHIVADA"}


class Falla(Exception):
    pass


def leer_password() -> str:
    valor = os.environ.get("AIMA_LOGIN_PASSWORD", "")
    env = RAIZ / ".env"
    if not valor and env.exists():
        for linea in env.read_text(encoding="utf-8").splitlines():
            if linea.startswith("LOGIN_MOCK_PASSWORD="):
                valor = linea.split("=", 1)[1].strip()
    if not valor:
        raise Falla("Falta la contraseña de demo (AIMA_LOGIN_PASSWORD o LOGIN_MOCK_PASSWORD en .env).")
    return valor


class Cliente:
    """Sesión HTTP con cookie propia (una por usuario) y cabecera CSRF en escrituras."""

    def __init__(self, base: str, contexto: ssl.SSLContext) -> None:
        self.base = base.rstrip("/")
        self.abridor = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            urllib.request.HTTPSHandler(context=contexto),
        )

    def pedir(
        self,
        metodo: str,
        ruta: str,
        cuerpo: Any = None,
        *,
        crudo: bytes | None = None,
        tipo: str | None = None,
        timeout: float = 120,
    ) -> tuple[int, Any, dict[str, str]]:
        datos = crudo
        cabeceras = {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}
        if cuerpo is not None:
            datos = json.dumps(cuerpo).encode()
            cabeceras["Content-Type"] = "application/json"
        if tipo:
            cabeceras["Content-Type"] = tipo
        req = urllib.request.Request(self.base + ruta, data=datos, method=metodo, headers=cabeceras)
        try:
            with self.abridor.open(req, timeout=timeout) as r:
                texto = r.read().decode() or "null"
                return r.status, json.loads(texto), dict(r.headers)
        except urllib.error.HTTPError as e:
            texto = e.read().decode() or "null"
            try:
                cuerpo_err = json.loads(texto)
            except json.JSONDecodeError:
                cuerpo_err = {"crudo": texto[:200]}
            return e.code, cuerpo_err, dict(e.headers)

    def login(self, usuario: str, password: str) -> None:
        st, cuerpo, _ = self.pedir("POST", "/api/v1/sesion", {"usuario": usuario, "password": password})
        if st != 200:
            raise Falla(f"login {usuario}: HTTP {st} {codigo(cuerpo)}")
        ok(f"login {usuario} (perfil {cuerpo['perfil']['codigo']})")


def codigo(cuerpo: Any) -> str:
    if isinstance(cuerpo, dict):
        err = cuerpo.get("error", cuerpo)
        if isinstance(err, dict):
            return str(err.get("codigo") or err.get("detail") or "")[:80]
    return ""


def ok(msg: str) -> None:
    print(f"  [OK]    {msg}")


def paso(msg: str) -> None:
    print(f"\n== {msg}")


def multipart(campos: dict[str, str], archivo: Path) -> tuple[bytes, str]:
    limite = uuid.uuid4().hex
    partes: list[bytes] = []
    for k, v in campos.items():
        partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    tipo = {"pdf": "application/pdf", "txt": "text/plain", "csv": "text/csv"}.get(
        archivo.suffix.lstrip("."), "application/octet-stream"
    )
    partes.append(
        f'--{limite}\r\nContent-Disposition: form-data; name="archivo"; filename="{archivo.name}"\r\n'
        f"Content-Type: {tipo}\r\n\r\n".encode()
        + archivo.read_bytes()
        + b"\r\n"
    )
    partes.append(f"--{limite}--\r\n".encode())
    return b"".join(partes), f"multipart/form-data; boundary={limite}"


def catalogo(c: Cliente, tipo: str) -> list[dict[str, Any]]:
    st, cuerpo, _ = c.pedir("GET", f"/api/v1/catalogos/{tipo}")
    if st != 200:
        raise Falla(f"catálogo {tipo}: HTTP {st}")
    return cuerpo


def id_por(items: list[dict[str, Any]], campo: str, valor: str) -> int:
    for it in items:
        if it.get(campo) == valor:
            return int(it["id"])
    raise Falla(f"no está '{valor}' en el catálogo (¿corriste el seed?)")


def salud(c: Cliente) -> None:
    paso("1. Salud")
    st, cuerpo, cab = c.pedir("GET", "/api/v1/salud", timeout=20)
    if st != 200 or cuerpo.get("estado") != "ok":
        raise Falla(f"salud: HTTP {st} {cuerpo}")
    ok(f"salud {cuerpo}")
    for h in ("Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Cache-Control"):
        if h not in cab:
            raise Falla(f"falta la cabecera {h} en /api/v1/salud")
    ok("cabeceras de seguridad de la API presentes")


def documentos(c: Cliente, timeout_ingesta: float) -> None:
    paso("2. Documentos (referente1)")
    secciones = catalogo(c, "seccion")
    tipos = catalogo(c, "tipo_documento")
    st, pagina, _ = c.pedir("GET", "/api/v1/documentos?tamano=100")
    if st != 200:
        raise Falla(f"listar documentos: HTTP {st}")
    doc = next((d for d in pagina["items"] if d["titulo"] == TITULO_DOC), None)
    if doc is None:
        st, doc, _ = c.pedir(
            "POST",
            "/api/v1/documentos",
            {
                "seccion_id": id_por(secciones, "nombre", "Autorizaciones"),
                "tipo_documento_id": id_por(tipos, "codigo", "MANUAL_USUARIO"),
                "titulo": TITULO_DOC,
            },
        )
        if st != 201:
            raise Falla(f"alta de documento: HTTP {st} {codigo(doc)}")
        ok(f"documento creado ({doc['id']})")
    else:
        ok(f"documento ya existente, se reutiliza ({doc['id']})")
    ruta_v = f"/api/v1/documentos/{doc['id']}/versiones"

    for archivo, desde, hasta in VERSIONES:
        st, versiones, _ = c.pedir("GET", ruta_v)
        if any(str(v["vigencia_desde"]) == desde for v in versiones):
            ok(f"versión {archivo} ya cargada")
            continue
        campos = {"vigencia_desde": desde} | ({"vigencia_hasta": hasta} if hasta else {})
        crudo, tipo = multipart(campos, DATOS / archivo)
        st, v, _ = c.pedir("POST", ruta_v, crudo=crudo, tipo=tipo)
        if st != 201:
            raise Falla(f"carga de {archivo}: HTTP {st} {codigo(v)}")
        ok(f"versión {v['numero']} cargada ({archivo}, estado {v['estado']})")

    inicio = time.monotonic()
    while True:
        st, versiones, _ = c.pedir("GET", ruta_v)
        estados = {v["numero"]: v["estado"] for v in versiones}
        if all(e in ESTADOS_FINALES_VERSION for e in estados.values()):
            break
        if time.monotonic() - inicio > timeout_ingesta:
            raise Falla(f"la ingesta no terminó en {timeout_ingesta:.0f} s: {estados} (¿worker caído?)")
        time.sleep(3)
    malas = {n: e for n, e in estados.items() if e not in ("INDEXADA", "ARCHIVADA")}
    if malas:
        raise Falla(f"versiones sin indexar: {malas}")
    ok(f"ingesta terminada en {time.monotonic() - inicio:.0f} s: {estados}")


def consulta(c: Cliente, intentos_sugerencia: int) -> str:
    paso("3. Consulta, sugerencia, respuesta y cierre (operador1)")
    demo = next(
        json.loads(linea)
        for linea in (DATOS / "consultas.jsonl").read_text(encoding="utf-8").splitlines()
        if linea.strip() and json.loads(linea)["id"] == CONSULTA_DEMO
    )
    cuerpo = {
        "fecha_problema": demo["fecha_problema"],
        "canal_id": id_por(catalogo(c, "canal"), "codigo", demo["canal"]),
        "area_id": id_por(catalogo(c, "area"), "codigo", demo["area"]),
        "modulo_id": id_por(catalogo(c, "modulo"), "codigo", demo["modulo"]),
        "solicitante": demo["solicitante"],
        "asunto": ASUNTO,
        "texto": demo["texto"],
    }
    st, det, _ = c.pedir("POST", "/api/v1/consultas", cuerpo)
    if st != 201:
        raise Falla(f"registrar consulta: HTTP {st} {codigo(det)}")
    cid = det["id"]
    if any(dp["valor"] in (det.get("texto_anonimizado") or "") for dp in demo["datos_personales"]):
        raise Falla("el texto anonimizado conserva un dato personal")
    ok(f"consulta #{det['numero']} registrada ({cid}), estado {det['estado']}, anonimizada")

    sug: dict[str, Any] = {}
    for intento in range(1, intentos_sugerencia + 1):
        t0 = time.monotonic()
        st, sug, _ = c.pedir(
            "POST", f"/api/v1/consultas/{cid}/sugerencias", {"reintento": intento > 1}, timeout=180
        )
        dur = time.monotonic() - t0
        if st != 200:
            raise Falla(f"sugerencia: HTTP {st} {codigo(sug)}")
        print(
            f"  intento {intento}: {dur:.1f} s, estado {sug['estado_consulta']}, "
            f"tokens {sug.get('tokens')}, {sug.get('tiempo_procesamiento_ms')} ms en el backend"
        )
        if sug["estado_consulta"] != "PENDIENTE_SUGERENCIA":
            break
        time.sleep(5)
    if sug["estado_consulta"] == "PENDIENTE_SUGERENCIA":
        raise Falla("la sugerencia quedó en PENDIENTE_SUGERENCIA (EX-03): subir IA_TIMEOUT_S o precargar")
    if sug.get("sin_informacion"):
        raise Falla("EX-01 sin información: la recuperación no encontró el documento")
    texto = sug.get("texto_sugerido") or ""
    refs = sorted(set(re.findall(r"\[F\d+\]", texto)))
    if "[F1]" not in refs or not sug.get("fuentes") or sug.get("confianza") is None:
        raise Falla(f"sugerencia sin cita [F1], sin fuentes o sin confianza (citas {refs})")
    f1 = next(f for f in sug["fuentes"] if f["ref"] == "F1")
    ok(
        f"sugerencia con citas {refs}, confianza {sug['confianza']:.2f}, "
        f"F1 = {f1.get('documento')} v{f1.get('version')} (actual v{f1.get('version_actual')}), "
        f"avisos {sug.get('avisos')}"
    )

    st, det, _ = c.pedir("GET", f"/api/v1/consultas/{cid}")
    st, det, _ = c.pedir(
        "POST",
        f"/api/v1/consultas/{cid}/respuesta",
        {
            "texto": texto,
            "origen": "ACEPTADA",
            "sugerencia_id": sug["sugerencia_id"],
            "confirmo_baja_confianza": bool(sug.get("requiere_confirmacion")),
            "version_esperada": det["version"],
        },
    )
    if st != 201:
        raise Falla(f"respuesta: HTTP {st} {codigo(det)}")
    ok(f"respuesta registrada, estado {det['estado']}")
    st, det, _ = c.pedir("POST", f"/api/v1/consultas/{cid}/cierre", {"version_esperada": det["version"]})
    if st != 200:
        raise Falla(f"cierre: HTTP {st} {codigo(det)}")
    ok(f"consulta cerrada, estado {det['estado']}")
    return cid


def detalle(c: Cliente, cid: str) -> None:
    paso("4. Detalle de la consulta")
    st, det, _ = c.pedir("GET", f"/api/v1/consultas/{cid}")
    if st != 200:
        raise Falla(f"detalle: HTTP {st}")
    if det["estado"] != "CERRADA" or not det.get("respuesta") or not det.get("sugerencias"):
        raise Falla(f"el detalle no refleja el recorrido: estado {det['estado']}")
    s = det["sugerencias"][0]
    ok(
        f"estado CERRADA, fecha_cierre {det['fecha_cierre']}, respuesta {det['respuesta']['origen']}, "
        f"{len(det['sugerencias'])} sugerencia(s), última en estado {s.get('estado')}"
    )


def revisar_logs(desde: str) -> None:
    paso("5. Logs de backend y worker (sin datos personales; ms y tokens)")
    try:
        salida = subprocess.run(
            ["docker", "compose", "logs", "--no-log-prefix", "--since", desde, "backend", "worker"],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        raise Falla(f"no se pudieron leer los logs con docker compose: {type(e).__name__}") from None
    prohibidos: set[str] = set()
    for linea in (DATOS / "consultas.jsonl").read_text(encoding="utf-8").splitlines():
        if linea.strip():
            d = json.loads(linea)
            prohibidos.add(d["solicitante"])
            for dp in d["datos_personales"]:
                prohibidos.add(dp["valor"])
                prohibidos.add(
                    re.sub(r"\D", "", dp["valor"]) if dp["tipo"] in ("DNI", "CUIL") else dp["valor"]
                )
    prohibidos = {p for p in prohibidos if len(p) >= 6}
    encontrados = sorted(p for p in prohibidos if p in salida)
    if encontrados:
        raise Falla(f"{len(encontrados)} dato(s) personal(es) sintético(s) aparecen en los logs")
    ok(
        f"ningún dato personal sintético en {len(salida.splitlines())} líneas de log ({len(prohibidos)} buscados)"
    )
    ia, http_ = [], []
    for linea in salida.splitlines():
        try:
            d = json.loads(linea)
        except json.JSONDecodeError:
            continue
        if str(d.get("evento", "")).startswith("ia."):
            ia.append(d)
        elif d.get("logger") == "aima.http":
            http_.append(d)
    if not any(d.get("evento") == "ia.generar" and d.get("tokens_out") for d in ia):
        raise Falla("no hay líneas ia.generar con tokens en los logs")
    for d in ia:
        print(
            f"  {d['evento']:<14} modelo={d.get('modelo')} tokens_in={d.get('tokens_in')} "
            f"tokens_out={d.get('tokens_out')} ms={d.get('duracion_ms')} resultado={d.get('resultado')}"
        )
    for d in http_:
        if d.get("metodo") != "GET":
            ruta = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}", "{id}", str(d.get("ruta")))
            print(
                f"  http {d.get('metodo'):<6} {ruta:<55} status={d.get('status')} ms={d.get('duracion_ms')}"
            )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=os.environ.get("AIMA_URL", "https://localhost"))
    ap.add_argument(
        "--verificar-tls",
        action="store_true",
        help="valida el certificado (dominio real). Sin esto acepta el cert interno de Caddy.",
    )
    ap.add_argument("--logs", action="store_true", help="revisa los logs con docker compose (en el host)")
    ap.add_argument("--timeout-ingesta", type=float, default=600)
    ap.add_argument("--intentos-sugerencia", type=int, default=2)
    a = ap.parse_args()

    ctx = ssl.create_default_context()
    if not a.verificar_tls:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    inicio_logs = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 5))
    print(f"AIMA - prueba de humo contra {a.url} ({time.strftime('%Y-%m-%d %H:%M:%S')})")
    host = urllib.parse.urlsplit(a.url).hostname or ""
    if not a.verificar_tls and host not in ("localhost", "127.0.0.1", "::1"):
        print(
            f"  [AVISO] No se valida el certificado de {host}: la contraseña de demo viaja sin verificar\n"
            "          el servidor. Con un dominio con certificado público, usar --verificar-tls."
        )
    try:
        password = leer_password()
        salud(Cliente(a.url, ctx))
        ref = Cliente(a.url, ctx)
        ref.login("referente1", password)
        documentos(ref, a.timeout_ingesta)
        op = Cliente(a.url, ctx)
        op.login("operador1", password)
        cid = consulta(op, a.intentos_sugerencia)
        detalle(op, cid)
        if a.logs:
            revisar_logs(inicio_logs)
    except Falla as e:
        print(f"\n  [FALLA] {e}")
        return 1
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        print(f"\n  [FALLA] sin conexión con {a.url}: {type(e).__name__} {getattr(e, 'reason', '')}")
        return 1
    print("\nHUMO OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
