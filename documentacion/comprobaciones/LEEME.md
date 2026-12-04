# Comprobaciones

Salida de `python -m pytest -q -rs verificacion` con la interfaz en modo `offscreen`.

## Versión actual (rediseño de la interfaz, diciembre de 2026)

| Sistema | Python | Pruebas | Resultado | Archivos |
| --- | --- | --- | --- | --- |
| macOS 27.2 (arm64) | 3.13.18 | 382 | todas pasan | `pytest_python313_macos.txt`, `entorno_python313_macos.json` |

## Registro anterior (versión 0.4.1, antes del rediseño)

Carpeta `v0.4.1_linux/`, en Linux x86-64:

| Python | Pruebas | Resultado |
| --- | --- | --- |
| 3.11.18 | 323 | todas pasan |
| 3.12.3 | 323 | todas pasan |
| 3.13.18 | 323 | todas pasan |

Estas pruebas usan datos simulados y no sustituyen la validación con mediciones reales (`documentacion/VALIDACION_REAL.md`). La versión actual no se ha probado todavía en Linux, en Windows ni con Python 3.11, 3.12 o 3.14.
