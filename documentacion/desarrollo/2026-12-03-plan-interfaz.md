# Inspector de Calidad y Geometría — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rediseñar la interfaz Qt (título, pestañas, Proyecto con datos reales/sintéticos, ayudas ⓘ) y mostrar los mapas de Resultados sobre la silueta del parabrisas con un modo «Vidrio perfecto».

**Architecture:** El análisis guarda en `mapas.npz` tres campos nuevos (contorno del CAD, espesor nominal y cuña nominal). `visualizacion.figura_mapa` dibuja dos paneles (silueta + acercamiento) y acepta `ideal`. La interfaz se reorganiza en las clases-pestaña existentes (mixins de `VentanaPrincipal`); se elimina `PestanaGemelo`.

**Tech Stack:** Python 3.11–3.13, PySide6/PyQt6, numpy, matplotlib, pytest (`QT_QPA_PLATFORM=offscreen`).

**Spec:** `documentacion/desarrollo/2026-12-03-diseno-interfaz.md`

## Global Constraints

- Título visible y de ventana/aplicación: `Inspector de Calidad y Geometría`.
- Orden de pestañas: `Proyecto`, `Calibración`, `Calidad`, `Resultados`, `Exportar`.
- Carpeta sintética: `~/Documents/Inspector de Calidad - Datos Sintéticos/<pieza>_<AAAA-MM-DD_HH-MM-SS>/`, una subcarpeta nueva por clic.
- Selector Proyecto: `Datos reales` / `Datos sintéticos`. Selector Resultados: `Resultado medido` / `Vidrio perfecto`.
- Títulos de Calibración: `Muestra A`, `Muestra B`. Título de Calidad: `Capas del vidrio laminado (exterior → interior)`.
- «no concluyente» desaparece de la cabecera y de las figuras generadas para la interfaz; el PDF y lo exportado lo conservan.
- Sin dependencias nuevas. Resultados antiguos (sin campos nuevos en `mapas.npz`) siguen abriéndose.
- No se toca `motor/analisis/gemelo.py`, `recetas.py` ni el comando `main.py receta`.
- Todo texto visible en español.

## Review Focus

1. Resultado antiguo sin `contorno_cad`/`d_nominal`: el mapa medido se dibuja sin silueta y «Vidrio perfecto» da un aviso claro (no traza un error). → Task 2.
2. Dos clics seguidos en «Generar datos sintéticos» dentro del mismo segundo: no deben escribir en la misma carpeta. → Task 4.
3. Carpeta de datos reales sin `config.json` ni `proyecto.vitro.json`: mensaje claro, campos sin tocar. → Task 4.
4. `proyecto.vitro.json` viejo con claves del Gemelo (`receta`, `receta_tabla`, `w_base`…): se abre sin error. → Task 3.
5. Mapa «incertidumbre» en «Vidrio perfecto»: muestra «no aplica al vidrio perfecto» en lugar de fallar. → Task 2.

---

### Task 1: Contorno del CAD y nominales en `mapas.npz`

**Files:**
- Modify: `motor/geometria/cad.py` (nueva función tras `malla_desde_grilla`)
- Modify: `motor/analisis/pipeline.py` (`Resultado`, `ejecutar` ≈l.644-690, `guardar` ≈l.849)
- Test: `verificacion/test_cad.py`, `verificacion/test_pipeline_e2e.py`

**Interfaces:**
- Produces: `contorno_xy(malla: Malla) -> np.ndarray` forma `(M, 2, 2)` en µm (aristas usadas por un solo triángulo, coordenadas x,y). `Resultado.d_nominal_mapa: Optional[np.ndarray]` `(N, ny, nx)`, `Resultado.contorno_cad: Optional[np.ndarray]`. Claves nuevas en `mapas.npz`: `contorno_cad`, `d_nominal` (enmascarado con `soportado`), `w_nominal` (enmascarado).

- [ ] **Step 1: Tests que fallan**

```python
def test_contorno_xy_de_grilla_es_su_perimetro():
    X, Y = np.meshgrid(np.arange(4.0), np.arange(3.0))
    c = contorno_xy(malla_desde_grilla(X, Y, X * 0))
    assert c.shape == (2 * (3 + 2), 2, 2)          # 10 aristas de borde
    assert set(map(tuple, c.reshape(-1, 2))) <= {(x, y) for x in range(4) for y in range(3) if x in (0, 3) or y in (0, 2)}
```

En `test_pipeline_e2e.py`, en la prueba existente que llama a `guardar(...)` y lee `mapas.npz`, añadir:

```python
assert m["contorno_cad"].ndim == 3 and m["contorno_cad"].shape[1:] == (2, 2)
assert m["d_nominal"].shape == m["d_media"].shape
assert m["w_nominal"].shape == m["w"].shape
```

- [ ] **Step 2:** `.venv/bin/python -m pytest -q verificacion/test_cad.py verificacion/test_pipeline_e2e.py` → FAIL (`contorno_xy` no existe / `KeyError`).
- [ ] **Step 3:** Implementar `contorno_xy` (contar aristas ordenadas con `np.unique(..., return_counts=True)`, quedarse con count == 1). En `ejecutar` guardar `nominal_grilla` como `d_nominal_mapa` (mover eje capa al frente) y `contorno_xy(malla_cad)` en el `Resultado`; en `guardar` escribir las tres claves (`w_nominal` desde `w_nom_mapa`, o `np.full` con `cfg.w_nom` si es `None`).
- [ ] **Step 4:** Mismo comando → PASS.
- [ ] **Step 5:** Commit `feat: guardar contorno del CAD y mapas nominales`.

### Task 2: Figura de mapa con silueta, acercamiento y vidrio perfecto

**Files:**
- Modify: `motor/salida/visualizacion.py` (`_encabezado`, `_campo`, `figura_mapa`)
- Modify: `motor/servicio.py` (`_generar_vistas` ≈l.469-482: pasar `ideal` y `con_estado=False` cuando viene de la interfaz, es decir con `destino` explícito)
- Test: `verificacion/test_visualizacion.py`

**Interfaces:**
- Produces: `figura_mapa(informe, mapas, mapa="espesor", capa=1, interfaz=1, ideal=False, con_estado=True) -> Figure`. Con `contorno_cad` presente: 2 ejes (`fig.axes` incluye silueta y acercamiento + barra de color); sin él: solo el acercamiento. `_campo_ideal(datos, mapa, capa, interfaz)` devuelve `(valor, titulo, unidad, cmap, clim)` como `_campo`, o lanza `ValueError("Vuelva a analizar el proyecto para ver el vidrio perfecto")` si faltan `d_nominal`/`w_nominal`, y `ValueError("No aplica al vidrio perfecto")` para `incertidumbre`. Opción del servicio: `opciones["ideal"]: bool`.

- [ ] **Step 1: Tests que fallan** (fixture `datos_visual` + `contorno_cad`, `d_nominal = d_media*0 + [[2100],[760],[1600]]`, `w_nominal = w`):

```python
def test_mapa_con_silueta_tiene_dos_paneles(datos_visual, informe_visual): ...
    # figura_mapa(...).axes: 2 ejes de datos + 1 barra de color; el primero tiene una LineCollection
def test_mapa_ideal_desviacion_cero_y_misma_escala(datos_visual, informe_visual): ...
    # ideal=True, mapa="desviacion": todos los valores 0 y clim == clim del medido
def test_mapa_ideal_sin_nominales_pide_reanalizar(datos_visual, informe_visual): ...
    # pytest.raises(ValueError, match="Vuelva a analizar")
def test_mapa_ideal_incertidumbre_no_aplica(datos_visual, informe_visual): ...
def test_mapa_sin_estado_no_dice_no_concluyente(datos_visual, informe_visual):
    fig = figura_mapa(informe_visual, datos_visual, con_estado=False)
    assert "no concluyente" not in fig._suptitle.get_text()
```

- [ ] **Step 2:** `pytest -q verificacion/test_visualizacion.py` → FAIL.
- [ ] **Step 3:** Implementar. Panel izquierdo: `LineCollection(contorno/1000, color="#9aa7b4")`, relleno de la zona con `pcolormesh`, rectángulo de la zona; `set_aspect("equal")`. Panel derecho: el mapa actual. Ideal: espesor → `d_nominal[capa]`, cuña → `w_nominal`, desviación/probabilidad → ceros dentro del soporte. Límites compartidos: unión de medido e ideal (para divergentes, el máximo absoluto del medido). `_encabezado(..., con_estado)` omite `| veredicto` si `False`.
- [ ] **Step 4:** PASS; además `pytest -q verificacion/test_servicio_app.py`.
- [ ] **Step 5:** Commit `feat: mapas sobre la silueta del parabrisas y vidrio perfecto`.

### Task 3: Cabecera, tema, pestañas y adiós al Gemelo

**Files:**
- Modify: `motor/interfaz/ventana.py`, `motor/interfaz/tema.py`, `motor/interfaz/componentes.py`, `motor/interfaz/pestana_proyecto.py` (`guardar`, `_restaurar_estado`, `_cargar_config`, `_analizado`)
- Delete: `motor/interfaz/pestana_gemelo.py`
- Test: `verificacion/test_gui.py`

**Interfaces:**
- Produces: `componentes.info(texto: str) -> W.QLabel` (texto «ⓘ», `objectName` `"info"`, tooltip = texto). `ventana.titulo` (`QLabel`, objectName `"titulo"`). `ventana._indice(nombre: str) -> int` (índice de pestaña por texto). `ventana.veredicto` deja de existir en la cabecera; `_mostrar_estado` se elimina.

- [ ] **Step 1: Tests que fallan** — reescribir `test_seis_pestanas…` como `test_cinco_pestanas_titulo_y_tema`:

```python
assert [ventana.tabs.tabText(i) for i in range(ventana.tabs.count())] == ["Proyecto", "Calibración", "Calidad", "Resultados", "Exportar"]
assert ventana.titulo.text() == "Inspector de Calidad y Geometría"
assert ventana.windowTitle() == "Inspector de Calidad y Geometría"
assert "QTabBar" in ventana.styleSheet() and "#ffffff" in ventana.styleSheet()
assert not hasattr(ventana, "veredicto")
```

`test_proyecto_viejo_con_claves_de_gemelo_se_abre` (crea `proyecto.vitro.json` con `receta`, `receta_tabla`, `w_base`, `gemelo_resultado` y llama `ventana.restaurar(tmp_path)` sin error). Borrar `test_gemelo_usa_covarianza…`, `test_gemelo_bloquea_coeficientes…` y las aserciones sobre `veredicto` (tests de pose/estado pasan a comprobar `motor.estado` directamente en `test_estado_app.py` si no lo hacen ya). Ajustar `setCurrentIndex(4)` del test del trabajador.

- [ ] **Step 2:** `pytest -q verificacion/test_gui.py` → FAIL.
- [ ] **Step 3:** Implementar. Cabecera: `titulo` a la izquierda, botón de tema a la derecha. `PESTAÑAS_BLOQUEADAS` por nombre (`"Proyecto"`, `"Calidad"`, `"Exportar"`). `_analizado` abre `self._indice("Resultados")`. Hoja de estilo: `QTabWidget::pane`, `QTabBar` y `QTabBar::tab` con `background: {panel}` en ambos temas; `QLabel#info` circular pequeño en `ACENTO`; `QPushButton#primario` relleno `ACENTO` y texto blanco; `QPushButton#modo:checked` relleno `ACENTO`. `setApplicationName` con el título.
- [ ] **Step 4:** PASS en `test_gui.py`.
- [ ] **Step 5:** Commit `feat: título, pestañas reordenadas y sin Gemelo`.

### Task 4: Proyecto — datos reales / datos sintéticos

**Files:**
- Modify: `motor/interfaz/pestana_proyecto.py` (`_crear_proyecto`, `generar_ejemplo_cad`, `_ejemplo_generado`; nuevas `seleccionar_carpeta_datos`, `abrir_en_finder`)
- Create: `motor/interfaz/carpetas.py`
- Test: `verificacion/test_gui.py`, `verificacion/test_carpetas.py`

**Interfaces:**
- Produces: `carpetas.BASE_SINTETICA = Path.home() / "Documents" / "Inspector de Calidad - Datos Sintéticos"`; `carpetas.carpeta_sintetica(etiqueta: str, base: Path = BASE_SINTETICA, ahora: datetime | None = None) -> Path` (crea la madre, devuelve una subcarpeta nueva que no existe: `<etiqueta>_<AAAA-MM-DD_HH-MM-SS>`, con sufijo `_2`, `_3`… si ya existe; no la crea). En la ventana: `modo_reales`, `modo_sinteticos` (`QPushButton` checkables, exclusivos, objectName `"modo"`), `pila_modo` (`QStackedWidget`, índice 0 reales, 1 sintéticos), `carpeta_sintetica_label`, `avanzadas` (`QGroupBox` checkable, plegado por defecto), `seleccionar_carpeta_datos()`, `abrir_en_finder()`. Se eliminan `generar_ejemplo` y el botón «Abrir carpeta…» (el atajo Ctrl+O pasa a `seleccionar_carpeta_datos`).

- [ ] **Step 1: Tests que fallan**

```python
def test_carpeta_sintetica_nueva_en_cada_llamada(tmp_path):
    t = datetime(2026, 12, 3, 22, 5, 9)
    a = carpeta_sintetica("HUD", base=tmp_path, ahora=t); a.mkdir()
    b = carpeta_sintetica("HUD", base=tmp_path, ahora=t)
    assert a.name == "HUD_2026-12-03_22-05-09" and b.name == "HUD_2026-12-03_22-05-09_2"
    assert a.parent == tmp_path
```

En `test_gui.py`: `test_selector_de_modo_cambia_la_pila` (clic en `modo_sinteticos` → `pila_modo.currentIndex() == 1`); `test_generar_sinteticos_usa_carpeta_automatica` (monkeypatch `carpetas.BASE_SINTETICA` a `tmp_path` y `servicio.generar_ejemplo_cad` capturando `carpeta`; con un STL de prueba como CAD, tras `generar_ejemplo_cad()` la carpeta capturada tiene `parent == tmp_path` y no se abrió ningún `QFileDialog`); `test_carpeta_de_datos_sin_config_avisa` (monkeypatch `QFileDialog.getExistingDirectory` → carpeta vacía; `validacion_texto` menciona `config.json` y `_rutas["mediciones"]` sigue vacío); los tests existentes de «Ejemplo sobre el CAD» se adaptan a la nueva carpeta.

- [ ] **Step 2:** `pytest -q verificacion/test_carpetas.py verificacion/test_gui.py` → FAIL.
- [ ] **Step 3:** Implementar el diseño del spec, punto 4: barra superior (`Abrir resultado…`, `Guardar`), selector, `1 · CAD nominal` (controles actuales de CAD, STEP y «Datos de capas»), pila con `2 · Carpeta de datos` (botón «Seleccionar carpeta de datos…» + rejilla de archivos actual sin la fila CAD) y `2 · Generar datos sintéticos` (botón, `carpeta_sintetica_label`, «Abrir en Finder» con `QDesktopServices.openUrl`), `3 · Analizar` (`analizar_btn` con objectName `"primario"`, «Revisar archivos», `validacion_texto`), y `avanzadas` (huecos, tolerancia de triangulación, semilla). `generar_ejemplo_cad` usa `carpeta_sintetica(etiqueta)` y `_ejemplo_generado` fija `self.proyecto` en esa carpeta. `seleccionar_carpeta_datos` llama a `restaurar`; si no hay `config.json` ni `proyecto.vitro.json`, escribe en `validacion_texto`: «La carpeta no tiene config.json. Elija la carpeta que contiene la configuración y las mediciones.»
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: proyecto con datos reales y sintéticos`.

### Task 5: Calibración y Calidad

**Files:**
- Modify: `motor/interfaz/pestana_calibracion.py`, `motor/interfaz/pestana_calidad.py`
- Test: `verificacion/test_gui.py` (`test_calibracion_muestra_compatibilidad…`)

**Interfaces:**
- Produces: `tabla_b` con columnas `["Capa", "Error (µm)", "σ combinada (µm)", "Compatible"]`; sin atributo `covarianza`.

- [ ] **Step 1: Test que falla**

```python
compat = [ventana.tabla_b.item(j, 3).text() for j in range(3)]
assert compat == ["sí", "no", "sí"]
assert ventana.tabla_b.columnCount() == 4
assert not hasattr(ventana, "covarianza")
titulos = [g.title() for g in ventana.findChildren(W.QGroupBox)]
assert "Muestra A" in titulos and "Muestra B" in titulos
assert "Capas del vidrio laminado (exterior → interior)" in titulos
```

- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementar; en Calidad envolver tabla en la sección titulada, la cuña en «Cuña del PVB» y el resumen en «Resumen de tolerancias».
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: calibración y calidad más claras`.

### Task 6: Resultados — medido / perfecto

**Files:**
- Modify: `motor/interfaz/pestana_resultados.py`
- Test: `verificacion/test_gui.py`

**Interfaces:**
- Consumes: opción `ideal` del servicio (Task 2).
- Produces: `vista_medido`, `vista_perfecto` (`QPushButton` checkables exclusivos, objectName `"modo"`). Con `tipo_vista` en «Mapas 2D», cambiar `mapa_selector`, `capa_selector`, `interfaz_selector` o el modo llama a `actualizar_vista()`; `actualizar_vista` pasa `ideal=self.vista_perfecto.isChecked()`. Los botones de modo solo están habilitados en «Mapas 2D».

- [ ] **Step 1: Test que falla** — `test_vidrio_perfecto_regenera_con_ideal` (monkeypatch `servicio.generar_visualizacion` capturando kwargs; con un `resultado_actual` falso, clic en `vista_perfecto` → última llamada con `ideal=True`, `tipo="mapa"`).
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implementar (si hay un cálculo en curso, `_tarea` ya lo rechaza; no encolar).
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: comparar resultado medido con vidrio perfecto`.

### Task 7: Ayudas ⓘ, README y verificación completa

**Files:**
- Modify: todas las `motor/interfaz/pestana_*.py`, `README.md`
- Test: `verificacion/test_gui.py`

- [ ] **Step 1: Test que falla** — `test_cada_pestana_tiene_ayudas`: para cada pestaña, `tabs.widget(i).findChildren(W.QLabel, "info")` tiene al menos 2 elementos y todos con `toolTip()` no vacío.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Añadir `info(...)` junto a cada sección y campo con explicación llana (qué es, de dónde sale, unidades). Actualizar `README.md`: tabla de pestañas (sin Gemelo, nuevo orden), flujo Datos reales / Datos sintéticos y ubicación de la carpeta sintética.
- [ ] **Step 4:** `.venv/bin/python -m pytest -q verificacion` → todo PASS. Abrir la app (`.venv/bin/python main.py`), generar datos sintéticos sobre un STEP, analizar y revisar a ojo cada pestaña en modo claro y oscuro.
- [ ] **Step 5:** Commit `docs: ayudas en la interfaz y README`.
