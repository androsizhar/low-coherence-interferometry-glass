"""Carpetas que la interfaz crea sola para los datos sintéticos."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

BASE_SINTETICA = Path.home() / "Documents" / "Inspector de Calidad - Datos Sintéticos"


def carpeta_sintetica(
    etiqueta: str, base: Optional[Path] = None, ahora: Optional[datetime] = None
) -> Path:
    """Crea y devuelve una carpeta nueva ``<base>/<etiqueta>_<AAAA-MM-DD_HH-MM-SS>``.

    Crea la carpeta madre si falta. La subcarpeta se crea aquí mismo para reservarla:
    si ya existe una con el mismo nombre (dos clics en el mismo segundo) añade _2, _3…
    """
    base = Path(base if base is not None else BASE_SINTETICA)
    base.mkdir(parents=True, exist_ok=True)
    nombre = f"{etiqueta}_{(ahora or datetime.now()):%Y-%m-%d_%H-%M-%S}"
    n = 1
    while True:
        ruta = base / (nombre if n == 1 else f"{nombre}_{n}")
        try:
            ruta.mkdir()
            return ruta
        except FileExistsError:
            n += 1
