"""Nombres legibles de capas y superficies, compartidos por figuras e interfaz."""

from __future__ import annotations

from typing import List, Optional


def indice_pvb(informe: dict, n: int) -> Optional[int]:
    indice = (informe.get("cuna_pvb_mrad") or {}).get("indice_capa")
    if isinstance(indice, int) and 0 <= indice < n:
        return indice
    return 1 if n == 3 else None


def papeles(informe: dict, n: int) -> List[str]:
    """Papel de cada capa en el laminado: vidrio exterior, PVB, vidrio interior."""
    pvb = indice_pvb(informe, n)
    if pvb is None:
        return [f"capa {j + 1}" for j in range(n)]
    return [
        "PVB" if j == pvb else ("vidrio exterior" if j < pvb else "vidrio interior")
        for j in range(n)
    ]


def nombres(informe: dict, n: int) -> List[str]:
    """Nombre de cada capa en el CAD o la configuración (p. ej. HUD_Aussenscheibe…)."""
    claves = list((informe.get("espesor") or {}).keys())
    return claves if len(claves) == n else papeles(informe, n)


def describir_capa(informe: dict, n: int, j: int) -> str:
    nombre, papel = nombres(informe, n)[j], papeles(informe, n)[j]
    return papel if nombre == papel else f"{nombre} · {papel}"


def describir_interfaz(informe: dict, n: int, k: int) -> str:
    p = papeles(informe, n)
    if k == 0:
        return f"cara exterior (aire / {p[0]})"
    if k == n:
        return f"cara interior ({p[-1]} / aire)"
    return f"{p[k - 1]} / {p[k]}"


def describir(informe: dict, n: int, mapa: str, capa: int, interfaz: int) -> str:
    """Línea bajo el título de una figura: qué capa o superficie se muestra."""
    if mapa == "desviacion":
        return describir_interfaz(informe, n, interfaz) if 0 <= interfaz <= n else ""
    if mapa == "cuna":
        pvb = indice_pvb(informe, n)
        return describir_capa(informe, n, pvb) if pvb is not None else ""
    return describir_capa(informe, n, capa) if 0 <= capa < n else ""


def etiquetas_capas(informe: dict, n: int) -> List[str]:
    return [f"{j + 1} · {nombre} ({papel})" for j, (nombre, papel) in
            enumerate(zip(nombres(informe, n), papeles(informe, n)))]


def etiquetas_interfaces(informe: dict, n: int) -> List[str]:
    return [f"{k} · {describir_interfaz(informe, n, k)}" for k in range(n + 1)]
