"""Tests del set de evaluación y del script `evaluar` (T-26). No dependen de Ollama ni de la base."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.scripts import evaluar as ev
from app.scripts.evaluar import Hit, Pregunta, ResultadoPregunta

RAIZ = Path(__file__).resolve().parents[2]
EVAL = RAIZ / "data" / "sinteticos" / "eval.jsonl"
MANIFIESTO = RAIZ / "data" / "sinteticos" / "manifiesto.json"

DOC = "Manual de Circuitos SIA"


def _p(id_: str, doc: str | None, version: int | None, tipo: str | None = None) -> Pregunta:
    return Pregunta(
        id=id_,
        modulo="SIA",
        tipo=tipo or ("unica" if doc else "sin_respuesta_lejano"),
        pregunta="¿Pregunta de prueba?",
        fecha_problema=date(2026, 3, 10),
        fuente_documento=doc,
        fuente_version=version,
        palabras_clave=("F-80",) if doc else (),
    )


def _h(doc: str, version: int, score: float, vigente: bool = True, **kw: date | None) -> Hit:
    return Hit(documento=doc, version=version, score=score, vigente_a_la_fecha=vigente, **kw)


def _resultados() -> list[ResultadoPregunta]:
    return [
        ResultadoPregunta(_p("A", DOC, 2), [_h(DOC, 2, 0.80), _h("Otro", 1, 0.40)]),  # primero
        ResultadoPregunta(_p("B", DOC, 2), [_h("Otro", 1, 0.60), _h(DOC, 2, 0.50)]),  # segundo
        ResultadoPregunta(_p("C", DOC, 2), [_h(DOC, 2, 0.48)]),  # se pierde con umbral >= 0.50
        ResultadoPregunta(_p("D", None, None), [_h("Otro", 1, 0.52)]),  # sin respuesta pero cercana
        ResultadoPregunta(_p("E", None, None), [_h("Otro", 1, 0.30)]),  # sin respuesta lejana
    ]


# ---------------------------------------------------------------------------- formato de eval.jsonl
def test_eval_jsonl_tiene_formato_valido() -> None:
    preguntas = ev.cargar_set(EVAL)
    assert 18 <= len(preguntas) <= 32
    assert len({p.id for p in preguntas}) == len(preguntas)
    assert 4 <= sum(p.sin_respuesta for p in preguntas) <= 13
    assert {p.tipo for p in preguntas} >= {
        "vigencia",
        "unica",
        "sin_respuesta_cercano",
        "sin_respuesta_lejano",
    }
    for p in preguntas:
        assert p.fecha_problema <= date.today()
        assert p.pregunta.strip()


def test_eval_cubre_dos_fechas_para_la_misma_pregunta() -> None:
    por_texto: dict[str, set[tuple[str | None, int | None]]] = {}
    for p in ev.cargar_set(EVAL):
        if p.tipo == "vigencia":
            por_texto.setdefault(p.pregunta, set()).add((p.fuente_documento, p.fuente_version))
    assert len(por_texto) >= 3
    assert all(len(v) == 2 for v in por_texto.values())  # cada pregunta apunta a dos versiones
    documentos = {doc for v in por_texto.values() for doc, _ in v}
    assert {"Manual de Circuitos SIA", "Normativa Internación Domiciliaria"} <= documentos


def test_eval_fuentes_existen_en_el_manifiesto_y_estan_vigentes_a_la_fecha() -> None:
    man = json.loads(MANIFIESTO.read_text(encoding="utf-8"))["versiones"]
    indexables = {
        (v["documento"], v["numero"]): v
        for v in man
        if v["estado_esperado"] == "INDEXADA" and v["rechazo"] is None
    }
    for p in ev.cargar_set(EVAL):
        if p.sin_respuesta:
            continue
        v = indexables[(p.fuente_documento, p.fuente_version)]
        assert date.fromisoformat(v["vigencia_desde"]) <= p.fecha_problema, p.id
        if v["vigencia_hasta"]:
            assert p.fecha_problema <= date.fromisoformat(v["vigencia_hasta"]), p.id


def test_eval_cubre_guia_y_planilla() -> None:
    docs = {p.fuente_documento for p in ev.cargar_set(EVAL)}
    assert "Guía de Errores Frecuentes SIA" in docs and "Planilla de Prestaciones" in docs


def test_eval_no_copia_frases_de_los_documentos_ni_trae_datos_personales() -> None:
    import re

    for p in ev.cargar_set(EVAL):
        assert not re.search(r"\d{7,}", p.pregunta), p.id  # DNI/CUIL


@pytest.mark.parametrize(
    "mutar",
    [
        lambda d: d.update(tipo="otro"),
        lambda d: d.update(fuente_esperada=None),  # tipo con fuente pero sin fuente
        lambda d: d.update(palabras_clave_respuesta=[]),
        lambda d: d.update(fecha_problema="10/03/2026"),
        lambda d: d.pop("pregunta"),
        lambda d: d.update(pregunta="  "),
    ],
)
def test_cargar_set_rechaza_lineas_invalidas(tmp_path: Path, mutar) -> None:  # type: ignore[no-untyped-def]
    d = {
        "id": "X1",
        "modulo": "SIA",
        "tipo": "unica",
        "pregunta": "¿Algo?",
        "fecha_problema": "2026-03-10",
        "fuente_esperada": {"documento": DOC, "version": 2},
        "palabras_clave_respuesta": ["F-80"],
    }
    mutar(d)
    ruta = tmp_path / "e.jsonl"
    ruta.write_text(json.dumps(d, ensure_ascii=False) + "\n", encoding="utf-8")
    with pytest.raises(ev.SetInvalido):
        ev.cargar_set(ruta)


def test_cargar_set_rechaza_ids_repetidos_y_set_vacio(tmp_path: Path) -> None:
    linea = json.dumps(
        {
            "id": "X1",
            "modulo": "SIA",
            "tipo": "sin_respuesta_lejano",
            "pregunta": "¿Algo?",
            "fecha_problema": "2026-03-10",
            "fuente_esperada": None,
            "palabras_clave_respuesta": [],
        }
    )
    ruta = tmp_path / "e.jsonl"
    ruta.write_text(linea + "\n" + linea + "\n", encoding="utf-8")
    with pytest.raises(ev.SetInvalido, match="repetido"):
        ev.cargar_set(ruta)
    ruta.write_text("\n", encoding="utf-8")
    with pytest.raises(ev.SetInvalido, match="vacío"):
        ev.cargar_set(ruta)


# ---------------------------------------------------------------------------- métricas
def test_metricas_con_resultados_falsos() -> None:
    m = ev.calcular_metricas(_resultados(), k=3, umbral=0.45)
    assert (m["con_fuente"], m["sin_respuesta"]) == (3, 2)
    assert m["fuente_en_topk"] == 3 and m["fuente_en_topk_pct"] == 100.0
    assert m["fuente_primero"] == 2 and m["fuente_primero_pct"] == 66.7  # B trae otro documento primero
    assert m["ex01_correctos"] == 1 and m["sin_sustento"] == 1  # D supera el umbral
    assert m["ex01_falsos"] == 0 and m["fuente_perdida"] == 0
    assert m["version_vigente_pct"] == 100.0


def test_k_recorta_el_top() -> None:
    m = ev.calcular_metricas(_resultados(), k=1, umbral=0.45)
    assert m["fuente_en_topk"] == 2  # B queda en el puesto 2
    assert m["fuente_perdida"] == 1


def test_umbral_alto_genera_ex01_falsos_y_fuentes_perdidas() -> None:
    m = ev.calcular_metricas(_resultados(), k=3, umbral=0.55)
    assert m["ex01_correctos"] == 2 and m["sin_sustento"] == 0
    assert m["ex01_falsos"] == 1  # C queda sin ningún hallazgo (B conserva uno ajeno de 0.60)
    assert m["fuente_perdida"] == 2


def test_version_vigente_detecta_version_equivocada_y_fuera_de_rango() -> None:
    mal = ResultadoPregunta(_p("F", DOC, 2), [_h(DOC, 1, 0.9)])  # trajo la v1 en vez de la v2
    assert not ev.vigencia_correcta(mal)
    fuera = ResultadoPregunta(
        _p("G", DOC, 2), [_h(DOC, 2, 0.9, vigencia_desde=date(2026, 4, 1), vigencia_hasta=None)]
    )
    assert not ev.vigencia_correcta(fuera)  # fecha del problema (2026-03-10) anterior a vigencia_desde
    no_vigente = ResultadoPregunta(_p("H", DOC, 2), [_h(DOC, 2, 0.9, vigente=False)])
    assert not ev.vigencia_correcta(no_vigente)
    assert ev.calcular_metricas([mal], 3, 0.45)["version_vigente_pct"] == 0.0


def test_metricas_sin_preguntas_de_un_grupo_no_dividen_por_cero() -> None:
    solo_con = [ResultadoPregunta(_p("A", DOC, 2), [_h(DOC, 2, 0.8)])]
    m = ev.calcular_metricas(solo_con, 3, 0.45)
    assert m["ex01_correctos_pct"] is None
    assert ev.calcular_metricas([], 3, 0.45)["fuente_en_topk_pct"] is None


# ---------------------------------------------------------------------------- barrido
def test_barrido_de_umbrales_usa_las_similitudes_calculadas() -> None:
    filas = ev.barrido_umbrales(_resultados(), k=3)
    assert [f["umbral"] for f in filas] == [0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]
    por = {f["umbral"]: f for f in filas}
    assert por[0.30]["sin_sustento"] == 2 and por[0.30]["fuente_perdida"] == 0
    assert por[0.50]["sin_sustento"] == 1 and por[0.50]["fuente_perdida"] == 1  # C (0.48) se pierde
    assert por[0.70]["ex01_correctos"] == 2 and por[0.70]["fuente_perdida"] == 2  # solo A (0.80) sobrevive
    perdidas = [f["fuente_perdida"] for f in filas]
    assert perdidas == sorted(perdidas)  # subir el umbral nunca recupera fuentes
    sin_sustento = [f["sin_sustento"] for f in filas]
    assert sin_sustento == sorted(sin_sustento, reverse=True)


def test_sugerir_umbral_prioriza_no_perder_fuentes_y_luego_no_responder_sin_sustento() -> None:
    filas = ev.barrido_umbrales(_resultados(), k=3)
    s = ev.sugerir_umbral(filas)
    assert s is not None and s["fuente_perdida"] == 0
    assert s["umbral"] == 0.35  # meseta 0.35-0.50 sin perder fuentes y con D sin sustento: gana el más bajo
    assert ev.sugerir_umbral([]) is None


def test_barrido_de_k_es_monotono() -> None:
    filas = ev.barrido_k(_resultados(), umbral=0.45)
    aciertos = [f["fuente_en_topk"] for f in filas]
    assert aciertos == sorted(aciertos)


def test_similitudes_por_pregunta() -> None:
    filas = {f["id"]: f for f in ev.similitudes(_resultados())}
    assert filas["A"]["sim_max"] == 0.8 and filas["A"]["rango_fuente_esperada"] == 1
    assert filas["B"]["rango_fuente_esperada"] == 2 and filas["B"]["primero"] == "Otro v1"
    assert filas["D"]["sim_fuente_esperada"] is None
    assert ev.similitudes([ResultadoPregunta(_p("Z", None, None), [])])[0]["sim_max"] is None


# ---------------------------------------------------------------------------- generación
def test_palabras_clave_sin_tildes_ni_mayusculas_y_con_alternativas() -> None:
    assert ev.palabras_clave_presentes(
        "Debe adjuntar el Formulario F-80 en AUTORIZACIÓN", ["f-80", "autorizacion"]
    )
    assert ev.palabras_clave_presentes("el plazo es de 3 días", ["tres|3"])
    assert not ev.palabras_clave_presentes("adjuntar F-60", ["F-80"])
    assert not ev.palabras_clave_presentes("adjuntar F-80", ["F-80", "Sistemas"])


def test_percentiles_y_resumen_llm() -> None:
    assert ev.percentil([], 50) is None
    assert ev.percentil([10, 20, 30, 40, 50, 60, 70, 80, 90, 100], 50) == 50
    assert ev.percentil([10, 20, 30, 40, 50, 60, 70, 80, 90, 100], 90) == 90
    filas = [
        ev.ResultadoLLM("A", False, 1, 0, True, 1000, True),
        ev.ResultadoLLM("B", False, 1, 1, True, 3000, True),  # una cita inventada: no cuenta como válida
        ev.ResultadoLLM("C", True, 0, 0, False, 2000, True),  # SIN_INFORMACION con fuente disponible
        ev.ResultadoLLM("D", True, 0, 0, None, 0, False),  # sin respuesta, correcto
    ]
    r = ev.resumen_llm(filas)
    assert r["citas_validas_pct"] == 33.3 and r["palabras_clave_pct"] == 66.7
    assert r["citas_invalidas_total"] == 1 and r["sin_informacion_correctos"] == 1
    assert r["sin_informacion_en_preguntas_con_fuente"] == 1
    assert r["latencia_p50_ms"] == 1000.0


def test_elegir_para_llm_reparte_y_es_determinista() -> None:
    ps = [_p(f"P{i}", DOC, 2) for i in range(20)]
    a = ev.elegir_para_llm(ps, 5)
    assert a == ev.elegir_para_llm(ps, 5) and len(a) == 5 and len({p.id for p in a}) == 5
    assert ev.elegir_para_llm(ps, 0) == [] and len(ev.elegir_para_llm(ps, 99)) == 20


def test_informe_de_texto_no_contiene_el_texto_de_las_preguntas() -> None:
    rs = _resultados()
    rep = {
        "metricas": ev.calcular_metricas(rs, 3, 0.45),
        "similitudes": ev.similitudes(rs),
        "barrido_umbral": ev.barrido_umbrales(rs, 3),
        "barrido_k": ev.barrido_k(rs, 0.45),
        "umbral_sugerido": ev.sugerir_umbral(ev.barrido_umbrales(rs, 3)),
        "llm": None,
    }
    txt = ev.informe_texto(rep)
    assert "Barrido de umbral" in txt and "0.45" in txt and "Pregunta de prueba" not in txt
