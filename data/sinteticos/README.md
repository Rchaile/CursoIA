# Datos sintéticos de AIMA

**Todo es ficticio**: documentos, normativa, códigos de error (A-101, B-412, C-220), formularios (F-15, F-31, F-32, F-45, F-60, F-70, F-80), códigos de prestación (PR-xxx), personas, DNI, CUIL, teléfonos y correos. No hay datos reales ni texto copiado de normativa real (CLAUDE.md, principio 9). Especificación: `docs/10-pruebas.md`.

Se generan con `python backend/app/scripts/generar_sinteticos.py` (sin red). No editar los archivos a mano: cambiar el script y regenerar.

**Versiones usadas** (solo para regenerar; el backend no las usa): reportlab 5.1.3, Pillow 13.0.0, pypdf 7.2.0.

```
python -m pip install --user reportlab==5.1.3 pillow==13.0.0 pypdf==7.2.0
```

La reproducibilidad byte a byte (y por lo tanto los SHA-256 del manifiesto) depende de estas versiones: otra versión de reportlab o Pillow puede producir PDF/PNG distintos aunque el contenido sea el mismo.

El script hace un autocontrol y termina en `OK` o con la lista de errores: tamaño, texto extraíble, criterio EX-09, ausencia de números de 7+ dígitos en los documentos, estados dentro del enum `estado_version` (docs/04), números de versión no repetidos por documento, que cada versión citada en `consultas.jsonl` esté vigente a la `fecha_problema`, que `version_actual` coincida con la última versión indexada (RF-11), que `VERSION_NO_VIGENTE_A_LA_FECHA` aparezca solo en EX-06 y que EX-10 lleve `FUERA_DE_ALCANCE` y que módulos, secciones y códigos de catálogo (`tipo_documento`, `canal`, `area`) existan en el seed (`backend/app/scripts/seed.py`, fuente única de los códigos; el generador lo importa).

`manifiesto.json` tiene, por archivo: documento, módulo, sección, tipo de documento (código del catálogo `TIPO_DOCUMENTO`), número de versión, vigencias, formato, SHA-256 y el resultado esperado de la ingesta en campos estructurados:

- `estado_esperado`: valor de `estado_version` (docs/04) al terminar la ingesta (`INDEXADA`, `PARA_REVISION`), o `null` si la carga se rechaza.
- `rechazo`: `"SOLAPAMIENTO"` (409 por constraint `EXCLUDE`), `"HASH_DUPLICADO"` o `null`.
- `requiere_ocr` y `estado_esperado_sin_ocr`: si el texto solo es legible con OCR y qué estado se espera cuando no hay OCR.
- `celdas_escapadas`: la ingesta debe escapar celdas que empiezan con `=`, `+`, `-`, `@`.
- `nota`: aclaración en texto libre. Está pensado para que los tests y la carga de demo no repitan estos datos. `.gitattributes` desactiva la conversión de fin de línea para que los hashes no cambien al hacer checkout en Windows.

## Documentos

Todos pertenecen al módulo `SIA`. Las vigencias son inclusivas en ambos extremos (`daterange '[]'`).

Tipo de documento (`TIPO_DOCUMENTO`, catálogo aprobado, docs/04): Manual de Circuitos SIA → `MANUAL_USUARIO`; Normativa Internación Domiciliaria → `NORMATIVA`; Guía de Errores Frecuentes SIA → `GUIA_USO`; Circular Interna de Afiliaciones (PNG) → `MEMORANDUM`; planillas CSV, `pdf_vacio.pdf` e `imagen_ruidosa.png` → `OTROS`.

| Archivo | Documento / versión | Sección | Vigencia | Diferencia clave | Resultado esperado | CP |
|---|---|---|---|---|---|---|
| `manual_circuitos_sia_v1.pdf` | Manual de Circuitos SIA v1 (2 págs.) | Autorizaciones | 2025-01-01 → 2025-12-31 | B-412 → **Formulario F-60**, bandeja general, plazo 5 días hábiles | INDEXADA | CP-02 |
| `manual_circuitos_sia_v2.pdf` | Manual de Circuitos SIA v2 (2 págs.) | Autorizaciones | 2026-01-01 → (abierta) | B-412 → **Formulario F-80** en Autorizaciones Especiales, plazo 3 días hábiles | INDEXADA | CP-02 |
| `normativa_internacion_domiciliaria_v1.txt` | Normativa Internación Domiciliaria v1 | Internación domiciliaria | 2025-06-01 → 2026-03-31 | Tope **30 días**, 1 renovación, Formulario F-31 | INDEXADA | CP-02 |
| `normativa_internacion_domiciliaria_v2.txt` | Normativa Internación Domiciliaria v2 | Internación domiciliaria | 2026-04-01 → (abierta) | Tope **45 días**, 2 renovaciones, Formulario F-32 | INDEXADA | CP-02 |
| `guia_errores_frecuentes_sia_v1.pdf` | Guía de Errores Frecuentes SIA v1 | Errores del sistema | 2026-01-01 → (abierta) | Códigos A-101, B-412 (remite al manual), C-220 | INDEXADA | CP-02, CP-11 |
| `planilla_prestaciones_v1.csv` | Planilla de Prestaciones v1 | Facturación | 2026-01-01 → (abierta) | Códigos PR-xxx, si requieren autorización y con qué formulario | INDEXADA | CP-02 |
| `circular_afiliaciones_escaneo_v1.png` | Circular Interna de Afiliaciones v1 (escaneo simulado) | Afiliaciones | 2026-02-01 → (abierta) | Alta de adherentes con Formulario F-15; texto en imagen, solo legible con OCR | INDEXADA con OCR; PARA_REVISION sin OCR | OCR |
| `pdf_vacio.pdf` | Circular escaneada vacía (prueba EX-09) | Afiliaciones | 2026-01-01 → (abierta) * | PDF válido de 1 página en blanco, sin capa de texto | PARA_REVISION | EX-09, CP-08 |
| `imagen_ruidosa.png` | Escaneo ilegible (prueba EX-09) | Afiliaciones | 2026-01-01 → (abierta) * | Ruido puro: el OCR no extrae texto útil | PARA_REVISION | EX-09, CP-08 |
| `manual_circuitos_sia_solapada.pdf` | Manual de Circuitos SIA, borrador (número 3) | Autorizaciones | 2025-11-01 → 2026-02-28 (hasta explícita) | Se superpone con v1 y v2; contenido distinto (F-70) para que el hash no coincida | 409 por solapamiento | CP-08 |
| `manual_circuitos_sia_v2_duplicado.pdf` | Copia exacta de la v2 del manual (número 4) | Autorizaciones | 2026-06-01 → (abierta) | Mismo SHA-256 que `manual_circuitos_sia_v2.pdf` | Rechazo por archivo duplicado | CP-08 |
| `planilla_prestaciones_inyeccion.csv` | Planilla con fórmulas | Facturación | 2026-01-01 → (abierta) | Celdas que empiezan con `=`, `+`, `-`, `@` (`=CMD()`) | Celdas escapadas en la ingesta | CP-13 |

\* docs/10 no fija vigencia para estos archivos ("—"); como `vigencia_desde` es obligatoria, se eligió 2026-01-01.

Orden de carga para CP-08: primero v1 y v2 del manual; después `manual_circuitos_sia_solapada.pdf` con `vigencia_hasta` explícita (no debe disparar el cierre automático de la versión anterior) y `manual_circuitos_sia_v2_duplicado.pdf`. En el duplicado el hash se valida primero (docs/06, paso 1 de la ingesta), así que se rechaza por `HASH_DUPLICADO` antes de mirar la vigencia; después del rechazo la v2 debe seguir con `vigencia_hasta` NULL (no se ejecuta el cierre automático de la versión anterior de docs/04).

Fechas de cambio de vigencia útiles para probar los bordes: 2025-12-31 / 2026-01-01 (manual) y 2026-03-31 / 2026-04-01 (normativa).

## Consultas (`consultas.jsonl`)

Una consulta por línea, JSON UTF-8. Campos: `id`, `casos_prueba`, `modulo`, `canal`, `area`, `solicitante`, `fecha_problema`, `texto`, `datos_personales` (lista de `{tipo, valor, marcador}` que el anonimizador debe reemplazar) y `esperado` (`sin_informacion`, `documento`, `version`, `version_actual` cuando la citada no es la última, `palabras_clave`, `avisos`, `estado`, `excepcion`, `documento_excluido`, `nota`) y, en las consultas pensadas para la demo, `"demo": true`. Todas las `fecha_problema` son pasadas (no disparan CP-01).

`canal` y `area` son códigos de catálogo del seed: `canal` ∈ `TELEFONO`, `CORREO`, `TICKET`, `PRESENCIAL`; `area` (área del solicitante) ∈ `FILIALES` (delegaciones), `CASA_CENTRAL` (centros de atención), `PRESTADORES`. `solicitante` sigue siendo texto libre ficticio.

| ID | Fecha del problema | Esperado | CP |
|---|---|---|---|
| C01 | 2025-08-10 | Manual v1 (F-60), vigente a la fecha: sin aviso; `version_actual=2` (RF-11) | CP-02 |
| C02 | 2026-03-20 | Manual v2 (F-80); DNI → `<DNI>` | CP-02, CP-11, demo |
| C03 | 2025-12-31 | Manual v1 (último día de vigencia) | CP-02 |
| C04 | 2026-01-01 | Manual v2 (primer día de vigencia) | CP-02 |
| C05 | 2025-09-15 | Normativa v1 (30 días) | CP-02 |
| C06 | 2026-03-31 | Normativa v1 (último día) | CP-02 |
| C07 | 2026-04-01 | Normativa v2 (45 días, primer día) | CP-02 |
| C08 | 2026-06-10 | Normativa v2; nombre, DNI, CUIL, afiliado, teléfono, email y diagnóstico | CP-11 |
| C09 | 2026-05-05 | Guía (A-101); nombre, DNI, CUIL, domicilio y matrícula | CP-11 |
| C10 | 2026-02-15 | Guía (C-220); nombre, CUIL y teléfono con 15 | CP-11 |
| C11 | 2025-10-10 | Determinístico: la Guía (rige desde 2026-01-01) no aparece entre las fuentes. Sin información (EX-01) depende del umbral | CP-02, CP-03 |
| C12 | 2026-07-14 | Sin información: tema ajeno a la documentación | CP-03 |
| C13 | 2026-07-01 | Planilla (PR-210 → F-80) | CP-02 |
| C14 | 2026-03-02 | Circular (F-15), solo si hay OCR | OCR |
| C15 | 2026-04-10 | Módulo FAR fuera del piloto: estado `EN_ANALISIS`, aviso `FUERA_DE_ALCANCE` | EX-10 |
| C16 | 2026-05-20 | Manual v2; texto con `<script>`, inyección SQL e instrucción al modelo | CP-12 |
| C17 | 2025-08-10 | **Demo**: Manual v1 (F-60) con `version_actual=2`; DNI → `<DNI>` | CP-02, CP-11, demo |

## Datos personales ficticios

| Tipo | Valores |
|---|---|
| Nombre | María Gómez, Juan Pérez, Laura Sosa |
| DNI | 30.111.222, 32.444.555 |
| CUIL | 20-30111222-0, 20-32444555-3, 27-35666777-3 (dígito verificador válido) |
| N.º de afiliado | 123456/01 |
| Teléfono | 381-4556677, 0381-155667788 |
| Email | maria.gomez@ejemplo.test (dominio reservado `.test`) |
| Domicilio | calle Falsa 123 |
| Matrícula | M.P. 4521 |
| Dato de salud | insuficiencia cardíaca |

**Diferencia con docs/10:** el documento indica el CUIL `20-30111222-5`, pero su dígito verificador correcto es `0`. Como el anonimizador valida el dígito verificador (docs/07), se usa `20-30111222-0`.

## Cambios

**Vuelta 1 de corrección (T-05)**

- C01: se quitó `VERSION_NO_VIGENTE_A_LA_FECHA`; la v1 estaba vigente el 2025-08-10 y ese aviso es solo de EX-06 (docs/06). Queda `version_actual=2` (RF-11). C03, C05 y C06 ya seguían el mismo criterio.
- C15 (EX-10): `estado: "EN_ANALISIS"` y `avisos: ["FUERA_DE_ALCANCE"]` (docs/05).
- C11: lo determinístico es que la Guía no aparezca entre las fuentes (`documento_excluido`); `sin_informacion=true` queda como esperado dependiente del umbral (en `nota`).
- C17 nueva, marcada `"demo": true`: muestra el aviso de versión actual con un DNI ficticio.
- Versión solapada `numero` 3 y duplicado `numero` 4 (antes ambas 3).
- `manifiesto.json`: `resultado_esperado` en texto libre se reemplazó por `estado_esperado`, `rechazo`, `requiere_ocr`, `estado_esperado_sin_ocr` y `celdas_escapadas`; la nota del duplicado aclara el orden de validación y que la v2 sigue con `vigencia_hasta` NULL.
- Versiones fijadas de las dependencias de generación y autocontrol ampliado.

**Alineación con el seed (T-07)**

- `tipo_documento` pasa a los códigos aprobados de `TIPO_DOCUMENTO`: `MANUAL` → `MANUAL_USUARIO`, `GUIA` → `GUIA_USO`, `CIRCULAR` → `MEMORANDUM` (circular PNG) u `OTROS` (`pdf_vacio.pdf`, `imagen_ruidosa.png`), `PLANILLA` → `OTROS`; `NORMATIVA` no cambia.
- `consultas.jsonl`: `canal` pasa de nombre a código (`Teléfono` → `TELEFONO`, etc.) y `area` a los códigos de `AREA` (`Delegación` → `FILIALES`, `Centro de Atención` → `CASA_CENTRAL`, `Prestador` → `PRESTADORES`).
- El autocontrol valida esos códigos, los módulos y las secciones contra `backend/app/scripts/seed_datos.py` (fuente única que también usa `seed.py`). El autocontrol corre antes de tocar `data/sinteticos/`: el set se genera en un directorio temporal y solo se mueve si pasa.
- Solo cambiaron `manifiesto.json` y `consultas.jsonl`; los documentos (PDF, TXT, PNG, CSV) y sus SHA-256 son idénticos.
