# Inspector de Calidad y Geometría — rediseño de la interfaz

Fecha: 2026-12-03

## Intención

Hacer la interfaz más clara y con un flujo coherente para quien la presenta o la usa por
primera vez: primero el CAD, luego los datos (reales o sintéticos), analizar, revisar calidad y
resultados. Quitar lo que no aporta (Gemelo, etiquetas y matrices técnicas) y mostrar los
resultados sobre la forma del parabrisas, con un caso "vidrio perfecto" para comparar.

## Objetivos

1. **Cabecera**: título «Inspector de Calidad y Geometría» arriba de las pestañas (y como título de
   ventana/aplicación). Se quita la etiqueta «Estado: no concluyente». Se conserva el botón de tema.
2. **Barra de pestañas blanca** en modo claro (hoy macOS la pinta negra por `documentMode`): estilo
   explícito para `QTabWidget::pane`, `QTabBar` y `QTabBar::tab` en ambos temas.
3. **Pestañas**: Proyecto → Calibración → Calidad → Resultados → Exportar. Se elimina «Gemelo».
4. **Proyecto** con selector de dos botones (opción A elegida): `Datos reales` / `Datos sintéticos`,
   con un `QStackedWidget` debajo. Pasos numerados:
   - **1 · CAD nominal** (común a ambos modos): ruta + Buscar…, unidades STL, cuerpo y cara del
     STEP, «Datos de capas» Manual/Automático y su resumen.
   - **2 (reales) · Carpeta de datos**: botón «Seleccionar carpeta de datos…» que lee
     `proyecto.vitro.json` o `config.json` y llena configuración, mediciones, Muestra A, Muestra B,
     pose y máscara; cada campo sigue editable con «Buscar…». Los resultados se guardan en esa carpeta.
   - **2 (sintéticos) · Generar datos sintéticos**: crea
     `~/Documents/Inspector de Calidad - Datos Sintéticos/<pieza>_<AAAA-MM-DD_HH-MM-SS>/`
     (la carpeta madre se crea si no existe; cada clic crea una subcarpeta nueva), genera ahí el
     escenario sobre el CAD, llena los campos y la toma como carpeta del proyecto. Se muestra la ruta
     y un botón «Abrir en Finder».
   - **3 · Analizar proyecto**: botón primario (color de acento), con «Revisar archivos» y el texto
     de validación.
   - **▸ Opciones avanzadas** (plegable): huecos del soporte, tolerancia de triangulación, semilla.
   - Barra superior pequeña: «Abrir resultado…» y «Guardar».
   - Se quitan «Abrir carpeta…», «Generar ejemplo» (genérico, sin CAD) y el selector de carpeta vacía.
5. **Calibración**: títulos «Muestra A» y «Muestra B»; se elimina el cuadro de covarianza; la tabla
   de la Muestra B pierde la columna «z» (la compatibilidad se sigue calculando).
6. **Calidad**: título «Capas del vidrio laminado (exterior → interior)» sobre la tabla de
   tolerancias, y un título para la sección de cuña y para el resumen.
7. **Ayuda ⓘ**: componente `info(texto)` (etiqueta circular pequeña con tooltip) junto a cada
   sección y campo relevante de todas las pestañas, en español y en lenguaje llano.
8. **Resultados — forma del parabrisas** (opción 1 elegida): la vista «Mapas 2D» muestra el mapa
   seleccionado en dos paneles: a la izquierda la silueta completa del CAD en planta x,y (gris
   claro) con la zona medida coloreada en su posición; a la derecha un acercamiento de la zona con
   su barra de color. Solo se colorea donde hay medición.
9. **Resultados — vidrio perfecto**: selector `Resultado medido` / `Vidrio perfecto`. En perfecto:
   espesor = nominal del CAD por capa, cuña = nominal, desviación = 0, probabilidad = 0;
   incertidumbre muestra «no aplica al vidrio perfecto». Misma escala de color que el medido
   (límites de la unión de ambos) para comparar. Cambiar mapa, capa, interfaz o modo regenera la
   figura automáticamente.

## No objetivos

- Simular o colorear el parabrisas completo (opción 2 descartada).
- Cambiar el cálculo metrológico, el PDF o los PNG exportados (siguen con su veredicto).
- Borrar el motor del gemelo (`motor/analisis/gemelo.py`, `recetas.py`, `main.py receta`): el
  análisis lo sigue usando; solo se quita la pestaña.

## Restricciones

- PySide6/PyQt6 como hoy; sin dependencias nuevas.
- Resultados antiguos sin los mapas nuevos deben seguir abriéndose: sin silueta se dibuja solo la
  zona; sin nominales, «Vidrio perfecto» pide volver a analizar.

## Enfoques considerados

- **Selector de modo**: A) dos botones grandes + contenido que cambia (**elegido**: claro y
  reversible); B) sub-pestañas (descartado: dos barras de pestañas confunden); C) diálogo al abrir
  (descartado: oculta la elección).
- **Forma del parabrisas**: 1) silueta del CAD + zona coloreada + acercamiento (**elegido**: fiel a
  los datos, costo moderado); 2) simular toda la pieza (descartado: cambia generador y análisis,
  mucho más lento, y con datos reales exige escanear toda la pieza).

## Cambios técnicos (decisiones del constructor)

- `pipeline.py`: guardar en `mapas.npz` `contorno_cad` (aristas de borde de la malla CAD
  proyectadas a x,y, µm, forma (M,2,2)), `d_nominal` (N,ny,nx) y `w_nominal` (ny,nx).
- `visualizacion.py`: `figura_mapa(..., ideal=False)` con los dos paneles y límites compartidos;
  `servicio._generar_vistas` pasa `ideal`.
- `ventana.py`: título, sin Gemelo, índices de pestañas por widget (no números fijos),
  `PESTAÑAS_BLOQUEADAS` recalculado; tras analizar se abre Resultados.
- `pestana_gemelo.py` se elimina; `guardar`/`restaurar` dejan de escribir/leer sus campos (los
  proyectos viejos con esas claves se abren igual).
- `verificacion/test_gui.py`: actualizar las pruebas de pestañas, veredicto y calibración; quitar
  las del gemelo de interfaz; añadir pruebas de carpeta sintética, selector de modo, columnas de la
  Muestra B y figura ideal/silueta.

## Pendiente / a revisar

- **Decidido**: las figuras que se muestran en Resultados (mapa, corte, 3D generadas para la
  interfaz) no llevan «no concluyente» en el título; el PDF y los PNG/JSON exportados lo conservan.
- La planta x,y del CAD está inclinada respecto al vidrio (≈30°), así que la silueta se ve
  ligeramente acortada; es el mismo marco que usan hoy los mapas.
