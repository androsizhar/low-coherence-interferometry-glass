# Inspector de Calidad y Geometría · vidrio laminado

Reconstruye de forma no destructiva el espesor y el índice de refracción de cada capa de un vidrio laminado (vidrio / PVB / vidrio) a partir de interferometría de baja coherencia, genera la geometría 3D de cada interfaz y la compara con el CAD nominal.

Desde la línea de comandos (`main.py receta`) también estima, sin fabricarlas, si una receta alternativa de materiales y espesores sería distinguible con el interferómetro y qué imagen doble produciría en un HUD (predicción del modelo, no validada). El objetivo principal del proyecto es, sin embargo, la reconstrucción del vidrio laminado.

## Requisitos de software

- **Python 3.11, 3.12 o 3.13.** Con versiones más nuevas pueden faltar paquetes (en particular VTK en macOS, que usa la vista 3D).
- **Sistema operativo:** macOS o Windows (hay lanzadores para ambos).
- La interfaz necesita Qt (PySide6) y VTK (pyvista). El análisis y el PDF funcionan sin ellos desde la línea de comandos.

## Dependencias y licencias

Las dependencias están en `requirements.txt`. Versiones probadas y licencia de cada una:

| Paquete | Versión mínima | Versión probada | Uso | Licencia |
| --- | --- | --- | --- | --- |
| numpy | 1.24 | 2.5.4 | cálculo numérico | BSD-3-Clause |
| scipy | 1.10 | 1.18.1 | ajuste, interpolación, señales | BSD-3-Clause |
| matplotlib | 3.7 | 3.11.2 | figuras PNG | Licencia de matplotlib (tipo PSF, permisiva) |
| PySide6 | 6.8 | 6.12.0 | interfaz gráfica (Qt) | LGPL-3.0 / GPL |
| pyvista | 0.44 | 0.49.2 | vista 3D | MIT |
| reportlab | 4.0 | 5.1.0 | reporte PDF | BSD |
| gmsh | 4.11 | 4.15.2 | lectura y triangulación de STEP | **GPL-2.0 o posterior** |
| pypdf | 5.0 | 7.1.0 | pruebas del reporte PDF (no necesario para usar el programa) | BSD-3-Clause |
| pytest | 7.0 | 9.2.0 | pruebas automáticas (no necesario para usar el programa) | MIT |

**Licencia del proyecto:** este repositorio no declara licencia. Es un proyecto universitario desarrollado con Vitro; la titularidad y las condiciones de uso del código dependen del acuerdo entre la universidad y la empresa. Sin licencia, no se concede permiso para copiar, modificar ni redistribuir el código.

Avisos sobre las licencias de terceros:
- **gmsh es GPL.** Para redistribuir el programa junto con gmsh, el conjunto debe distribuirse bajo una licencia compatible con GPL. Si eso no es posible, gmsh puede quitarse: solo se usa para leer CAD en STEP, y con CAD en STL el programa funciona sin él.
- **PySide6 es LGPL.** Puede usarse instalado con `pip` (enlace dinámico) sin imponer su licencia al resto del programa.

## Instalación

Doble clic en `iniciar.command` (macOS) o `iniciar.bat` (Windows): crea `.venv`, instala `requirements.txt` la primera vez y abre la interfaz.

A mano:

```bash
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

Instalación sin red y otros detalles: `documentacion/INSTALACION.md`.

## Entradas

Una carpeta de datos contiene:

| Archivo | Contenido |
| --- | --- |
| `config.json` | Configuración: rutas de los demás archivos, capas (espesores nominales, gradientes, tolerancias), cuña, registro/pose, máscara y zonas de tolerancia |
| `mediciones.npz` | Por punto medido: espectro `I` sobre el eje `k`, `posicion`, `normal` e `id` (opcionalmente `cov_normal`) |
| `calibracion.npz` | Muestra A: espectros (`k`, `I`) de una referencia de espesor conocido (`d_ref`, `sigma_d_ref`) para calibrar el índice de grupo |
| `validacion.npz` | Muestra B: mismo formato que la muestra A; comprobación independiente sin recalibrar |
| CAD nominal | `.stl` (sin unidades; se declaran con `escala_cad`) o `.stp`/`.step` (se elige sólido y cara) |
| `mascara.npz` (opcional) | Máscara booleana de adquisición sobre la rejilla de resultados |

El formato de cada campo está en `documentacion/FORMATOS_DE_ENTRADA.md`.

## Salidas

`python main.py analizar config.json` escribe en `salida/`, junto a `config.json`:

| Archivo | Contenido |
| --- | --- |
| `informe.json` | Resultado completo: veredicto, espesor por capa (media, mín., máx., incertidumbres), índices calibrados, cuña del PVB, desviación contra el CAD, banderas y trazabilidad (versión, semilla) |
| `mapas.npz` | Rejillas de espesor, índice, superficies e incertidumbre por capa (`NaN` fuera del soporte medido) |
| `mapas.png` | Mapas de espesor por capa |
| `cad/*.stl` | Superficie de cada interfaz (`interfaz_0…3.stl`) y sólido de cada capa (`capa_*.stl`), en µm |

Desde la interfaz, la pestaña **Exportar** produce además `informe.pdf`, `vista_3d.png`, `corte.png`, la comparación con el vidrio perfecto (`comparacion/`) y `manifest.json` con SHA-256 de cada archivo. El PDF también se genera con `python main.py pdf informe.json mapas.npz informe.pdf`.

## Ejemplo reproducible

Genera una pieza sintética dentro de tolerancia (semilla fija 0) y la analiza:

```bash
python main.py ejemplo datos/pieza_ok --variante conforme
python main.py analizar datos/pieza_ok/config.json
```

Tarda unos 15 s en total. La terminal debe mostrar:

```
Estado: no concluyente
vidrio_ext: 2099.59 ± 0.125 µm
pvb: 759.70 ± 0.176 µm
vidrio_int: 1600.38 ± 0.128 µm
Cuña PVB: 0.349 mrad
```

(± es la incertidumbre aleatoria; «no concluyente» es lo esperado con datos simulados, ver «Estado»). El resultado queda en `datos/pieza_ok/salida/` y coincide con `ejemplos/casos/conforme/informe.json`. Con `--variante defecto` se obtiene la pieza con defectos de `ejemplos/casos/defecto`. Cambiar `--semilla` genera otra pieza.

En cambio, el botón **Generar datos sintéticos** de la interfaz usa una semilla nueva en cada clic; la semilla usada queda en el `config.json` de cada carpeta (clave `semilla`) y la verdad simulada en `escenario.json` y `verdad.npz`.

## Uso

En la pestaña **Proyecto** elija **Datos reales** o **Datos sintéticos**:

1. **CAD nominal**: suba primero el STEP o STL de la pieza (y, si es STEP, su cuerpo y cara).
2. **Datos reales**: pulse **Seleccionar carpeta de datos…** y elija la carpeta con `config.json`; se llenan solos la configuración, las mediciones, las muestras A y B, la pose y la máscara. Los resultados se guardan en esa carpeta.
   **Datos sintéticos**: pulse **Generar datos sintéticos**. Cada clic crea una carpeta nueva `~/Documents/Inspector de Calidad - Datos Sintéticos/<pieza>_<AAAA-MM-DD_HH-MM-SS>/` con datos simulados sobre el CAD.
3. **Analizar proyecto**.

Cada sección tiene un ícono **i**: al pasar el ratón explica qué es y de dónde sale.

| Pestaña | Contenido |
| --- | --- |
| Proyecto | CAD nominal, datos reales o sintéticos y análisis |
| Calibración | Muestra A (índice de grupo) y Muestra B (comprobación sin recalibrar) |
| Calidad | Tolerancias por capa y de cuña, y fracción de la zona fuera de tolerancia |
| Resultados | Mapas sobre la silueta del parabrisas (resultado medido o vidrio perfecto), vista 3D y corte |
| Exportar | STL (µm), PDF, JSON, NPZ, PNG y comparación con el vidrio perfecto (`comparacion/`, 7 PNG), con manifiesto SHA-256 |

El STL no guarda unidades: está en µm, así que al importarlo en milímetros se aplica el factor 0.001.

El CAD nominal también puede ser un STEP (`.stp`/`.step`): se elige el sólido del ensamble y su cara, y se triangula con gmsh. Ver `documentacion/FORMATOS_DE_ENTRADA.md`.

**Datos de capas: Manual / Automático**: en modo automático, con un STEP que tenga un sólido por capa (vidrio exterior, PVB, vidrio interior), los espesores nominales, su variación y la cuña se leen del CAD y rellenan la pestaña Calidad; las tolerancias siguen siendo editables. Ver `documentacion/FORMATOS_DE_ENTRADA.md`.

**Datos sintéticos**: con un CAD seleccionado (y, si es STEP, su cuerpo y cara), el botón **Generar datos sintéticos** crea una carpeta nueva en `~/Documents/Inspector de Calidad - Datos Sintéticos/` con mediciones, muestras de referencia A/B y `config.json` simulados sobre una zona elegida al azar de esa pieza. Cada pulsación usa una semilla nueva: cambian la zona (70–100 mm), la pieza respecto del diseño (que sale de las capas del STEP si las trae; si no, de valores de catálogo), un error de cuña de ±~0.03 µm/mm, ondulaciones de pocos µm, la forma, los índices y el ruido, y en ~30 % de los casos aparece un adelgazamiento local del PVB. La verdad usada queda en `escenario.json` y `verdad.npz` para compararla con el análisis. Son datos sintéticos, no mediciones.

## Línea de comandos

```bash
python main.py                                   # abre la ventana (equivale a `interfaz`)
python main.py interfaz --informe informe.json   # abre la ventana con un resultado ya calculado
python main.py interfaz --proyecto CARPETA       # o con un proyecto (carpeta o proyecto.vitro.json)
python main.py demo --salida salidas/demo
python main.py ejemplo datos/pieza_ok --variante conforme
python main.py ejemplo datos/pieza_defecto --variante defecto
python main.py analizar config.json
python main.py receta ejemplos/recetas/recetas.json --salida salidas/recetas.json
python main.py pdf informe.json mapas.npz informe.pdf
```

## Estructura

```
main.py              punto de entrada (interfaz y línea de comandos)
iniciar.command/.bat doble clic para abrir la interfaz
motor/
  medicion/          lectura de señales, picos, modelo óptico y simulador
  metrologia/        calibración, espesor y diagnósticos
  geometria/         CAD (STL/STEP), superficies, soporte y exportación STL
  analisis/          pipeline, calidad, gemelo, recetas y escenarios sintéticos
  salida/            figuras, nombres de capas y reporte PDF
  interfaz/          ventana y pestañas (Qt)
verificacion/        pruebas automáticas, agrupadas como motor/
  medicion/ metrologia/ geometria/ analisis/ salida/ interfaz/
ejemplos/
  casos/             dos piezas simuladas ya analizadas (conforme y defecto)
  resultados_demo/   resultado de la demostración
  recetas/           receta de ejemplo para `main.py receta` y su resultado
documentacion/
  INSTALACION.md, FORMATOS_DE_ENTRADA.md, ALCANCE_Y_LIMITES.md, VALIDACION_REAL.md
  capturas/          capturas de la interfaz actual
  comprobaciones/    resultados de la suite de pruebas por entorno
  desarrollo/        diseño y plan de los cambios de la interfaz
```

Los datos sintéticos que genera la interfaz no se guardan aquí, sino en `~/Documents/Inspector de Calidad - Datos Sintéticos/`.

## Piezas simuladas para presentar

`ejemplos/casos/conforme` y `ejemplos/casos/defecto` contienen el resultado ya analizado de dos piezas sintéticas: una dentro de tolerancia y otra con una burbuja en el vidrio exterior, una depresión en el PVB y una cuña fuera de especificación. Se abren en la ventana con **Abrir resultado** (`informe.json`) y cada carpeta incluye PDF, mapas, vista 3D, corte y STL. Los datos crudos (~38 MB por pieza) se regeneran con `python main.py ejemplo` y luego `python main.py analizar CARPETA/config.json`.

## Pruebas

```bash
python -m pytest -q verificacion
```

## Estado

Todos los datos incluidos son simulados. Hasta validar con mediciones reales (`documentacion/VALIDACION_REAL.md`) el resultado se declara **no concluyente**, y la desviación contra el CAD debe leerse junto con la condición de pose que informa el programa.
