"""Lectura de CAD STEP (AP203/AP214/AP242) mediante gmsh.

El STEP de un parabrisas suele ser un ensamble (vidrios, PVB, soportes, clips).
El motor necesita una sola superficie: la cara de un cuerpo elegido. Aqui:

1. Se leen los nombres de los solidos directamente del texto STEP (rapido y sin
   gmsh), porque gmsh/OpenCASCADE no conserva los nombres que pone CATIA.
2. gmsh importa la geometria exacta y triangula solo el cuerpo elegido.
3. Las caras B-rep del cuerpo se separan en dos lados opuestos (y bordes); se
   usa el lado pedido o, en modo automatico, el que mira lejos del resto del
   ensamble.
4. La malla se refina hasta que la desviacion cordal estimada contra la
   superficie exacta cumple la tolerancia pedida (µm).

La malla resultante esta en µm, con normales hacia fuera del solido.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, List, Optional, Tuple

import numpy as np
from scipy.spatial import cKDTree

from motor.geometria.cad import Malla
from motor.medicion.lectura import ErrorDeEntrada

EXTENSIONES_STEP = (".stp", ".step")
CARAS = ("auto", "+", "-")
TOLERANCIA_UM = 1.0
_TAMANO_INICIAL_MM = 5.0
_TAMANO_MINIMO_MM = 0.3
_MUESTRA_DESVIACION = 20000
_UMBRAL_LADO = 0.5


def es_step(ruta) -> bool:
    return str(ruta).lower().endswith(EXTENSIONES_STEP)


@dataclass(frozen=True)
class CuerpoStep:
    nombre: str
    n_caras: int
    bbox_mm: Tuple[Tuple[float, float, float], Tuple[float, float, float]]
    puntos_mm: np.ndarray  # vertices topologicos, para el criterio automatico


# --------------------------------------------------------------------------- texto STEP

_ENTIDAD = re.compile(r"#(\d+)\s*=\s*([A-Z0-9_]*)\s*\(")
_REF = re.compile(r"#(\d+)")
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?")
_NOMBRE = re.compile(r"\s*'((?:[^']|'')*)'")


def _entidades(texto: str) -> dict:
    try:
        datos = texto[texto.index("DATA;") + 5 : texto.rindex("ENDSEC;")]
    except ValueError as exc:
        raise ErrorDeEntrada("STEP corrupto: falta la seccion DATA") from exc
    ent = {}
    acumulado = ""
    for trozo in datos.split(";"):
        acumulado += trozo
        if acumulado.count("'") % 2:  # ';' dentro de una cadena
            acumulado += ";"
            continue
        limpio = acumulado.strip()
        m = _ENTIDAD.match(limpio)
        if m:
            ent[int(m.group(1))] = (m.group(2), limpio[m.end() :])
        acumulado = ""
    return ent


def _decodificar_nombre(crudo: str) -> str:
    # \X2\00E1\X0\ (UTF-16 hex) es la forma estandar de codificar no-ASCII en STEP.
    def x2(m):
        h = m.group(1)
        return "".join(chr(int(h[i : i + 4], 16)) for i in range(0, len(h), 4))

    nombre = re.sub(r"\\X2\\([0-9A-Fa-f]+)\\X0\\", x2, crudo.replace("''", "'"))
    return re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), nombre)


@lru_cache(maxsize=4)
def _listar(ruta: str, _mtime: float, _tam: int) -> Tuple[CuerpoStep, ...]:
    with open(ruta, "rb") as fh:
        texto = fh.read().decode("latin-1")
    if not texto.lstrip().startswith("ISO-10303-21"):
        raise ErrorDeEntrada("El archivo no es STEP (falta la cabecera ISO-10303-21)")
    ent = _entidades(texto)

    def refs(i):
        return [int(x) for x in _REF.findall(ent[i][1])] if i in ent else []

    cuerpos = []
    for i, (tipo, args) in ent.items():
        if tipo not in ("MANIFOLD_SOLID_BREP", "BREP_WITH_VOIDS"):
            continue
        m = _NOMBRE.match(args)
        nombre = _decodificar_nombre(m.group(1)) if m else ""
        r = refs(i)
        caras = refs(r[0]) if r else []
        puntos = []
        for f in caras:
            for b in refs(f):
                if ent.get(b, ("",))[0] not in ("FACE_OUTER_BOUND", "FACE_BOUND"):
                    continue
                for oe in refs(refs(b)[0]) if refs(b) else []:
                    ec = refs(oe)[-1] if refs(oe) else None
                    if ent.get(ec, ("",))[0] != "EDGE_CURVE":
                        continue
                    for vp in refs(ec)[:2]:
                        cp = refs(vp)
                        if cp and ent.get(cp[0], ("",))[0] == "CARTESIAN_POINT":
                            xyz = _NUM.findall(ent[cp[0]][1].split("(", 1)[-1])
                            if len(xyz) >= 3:
                                puntos.append([float(v) for v in xyz[:3]])
        P = np.unique(np.array(puntos, float).reshape(-1, 3), axis=0)
        if not len(P):
            continue
        bbox = (tuple(P.min(0).tolist()), tuple(P.max(0).tolist()))
        cuerpos.append(CuerpoStep(nombre or f"Cuerpo {len(cuerpos) + 1}", len(caras), bbox, P))
    # nombres repetidos o vacios: se desambiguan por orden
    vistos = {}
    for k, c in enumerate(cuerpos):
        vistos.setdefault(c.nombre, []).append(k)
    for nombre, idx in vistos.items():
        if len(idx) > 1:
            for j, k in enumerate(idx, 1):
                c = cuerpos[k]
                cuerpos[k] = CuerpoStep(f"{nombre} [{j}]", c.n_caras, c.bbox_mm, c.puntos_mm)
    return tuple(cuerpos)


def listar_cuerpos_step(ruta) -> List[CuerpoStep]:
    """Solidos del STEP en el orden del archivo, sin necesitar gmsh."""
    ruta = os.path.abspath(str(ruta))
    try:
        st = os.stat(ruta)
    except OSError as exc:
        raise ErrorDeEntrada(f"No se puede abrir el STEP: {exc}") from exc
    cuerpos = list(_listar(ruta, st.st_mtime, st.st_size))
    if not cuerpos:
        raise ErrorDeEntrada(
            "El STEP no contiene solidos (MANIFOLD_SOLID_BREP); exporte el vidrio como solido"
        )
    return cuerpos


def _indice_cuerpo(cuerpos: List[CuerpoStep], nombre: Optional[str]) -> int:
    nombres = [c.nombre for c in cuerpos]
    if not nombre:
        if len(cuerpos) == 1:
            return 0
        raise ErrorDeEntrada(
            "El STEP tiene varios cuerpos; elija la capa en 'cad_cuerpo'. Disponibles: "
            + ", ".join(nombres)
        )
    if nombre not in nombres:
        raise ErrorDeEntrada(
            f"El cuerpo '{nombre}' no existe en el STEP. Disponibles: " + ", ".join(nombres)
        )
    return nombres.index(nombre)


# --------------------------------------------------------------------------- gmsh


def _gmsh():
    try:
        import gmsh
    except ImportError as exc:
        raise ErrorDeEntrada(
            "Para leer STEP se necesita gmsh: ejecute 'pip install -r requirements.txt'"
        ) from exc
    return gmsh


def _asociar(gmsh, cuerpos: List[CuerpoStep], k: int) -> int:
    """Volumen gmsh del cuerpo k. OCC conserva el orden del archivo; se verifica."""
    volumenes = [t for _, t in gmsh.model.getEntities(3)]
    if len(volumenes) != len(cuerpos):
        raise ErrorDeEntrada(
            f"gmsh leyo {len(volumenes)} solidos y el STEP declara {len(cuerpos)}; "
            "no se pueden asociar los nombres. Exporte solo el cuerpo del vidrio."
        )
    v = volumenes[k]
    c = cuerpos[k]
    n = len(gmsh.model.getBoundary([(3, v)], oriented=False))
    caja = np.array(gmsh.model.getBoundingBox(3, v)).reshape(2, 3)
    lo, hi = np.array(c.bbox_mm[0]), np.array(c.bbox_mm[1])
    tol = 1e-3 * np.linalg.norm(caja[1] - caja[0]) + 1e-6
    dentro = np.all(lo >= caja[0] - tol) and np.all(hi <= caja[1] + tol)
    if abs(n - c.n_caras) > max(2, 0.01 * c.n_caras) or not dentro:
        raise ErrorDeEntrada(
            f"No se pudo verificar que el volumen {v} de gmsh sea '{c.nombre}' "
            f"({n} caras frente a {c.n_caras}); exporte solo el cuerpo del vidrio."
        )
    return v


def _nodos(gmsh) -> np.ndarray:
    tags, xyz, _ = gmsh.model.mesh.getNodes()
    X = np.full((int(tags.max()) + 1, 3), np.nan)
    X[tags.astype(int)] = xyz.reshape(-1, 3)
    return X


def _triangulos(gmsh, superficie: int, invertir: bool) -> np.ndarray:
    tipos, _, nodos = gmsh.model.mesh.getElements(2, superficie)
    F = [n.reshape(-1, 3) for t, n in zip(tipos, nodos) if t == 2]
    if len(tipos) and any(t != 2 for t in tipos):
        raise ErrorDeEntrada("gmsh genero elementos no triangulares")
    F = np.vstack(F).astype(int) if F else np.zeros((0, 3), int)
    return F[:, ::-1] if invertir else F


def _clasificar(gmsh, volumen: int):
    """Caras B-rep con su normal exterior media y area; direccion principal.

    gmsh orienta los triangulos de cada cara segun la orientacion de la cara en
    el solido (hacia fuera); se comprueba con el volumen firmado del cuerpo y,
    si saliera negativo, se invierten todas.
    """
    X = _nodos(gmsh)
    mallas = []
    for _, s in gmsh.model.getBoundary([(3, volumen)], oriented=False):
        F = _triangulos(gmsh, abs(s), False)
        if len(F):
            mallas.append((abs(s), F))
    if not mallas:
        raise ErrorDeEntrada("El cuerpo STEP elegido no tiene caras triangulables")
    T = np.vstack([F for _, F in mallas])
    volumen_firmado = np.einsum(
        "ij,ij->i", X[T[:, 0]], np.cross(X[T[:, 1]], X[T[:, 2]])
    ).sum() / 6.0
    invertir = bool(volumen_firmado < 0)
    caras = []
    for s, F in mallas:
        if invertir:
            F = F[:, ::-1]
        a, b, c = X[F[:, 0]], X[F[:, 1]], X[F[:, 2]]
        n = np.cross(b - a, c - a)
        area = 0.5 * np.linalg.norm(n, axis=1).sum()
        suma = n.sum(0)
        if area <= 0 or not np.linalg.norm(suma):
            continue
        caras.append((s, invertir, suma / np.linalg.norm(suma), area, F))
    M = sum(A * np.outer(n, n) for _, _, n, A, _ in caras)
    _, U = np.linalg.eigh(M)
    d = U[:, -1]
    d = d * np.sign(d[np.argmax(np.abs(d))])
    lados = {
        "+": [c for c in caras if c[2] @ d > _UMBRAL_LADO],
        "-": [c for c in caras if c[2] @ d < -_UMBRAL_LADO],
    }
    if not lados["+"] or not lados["-"]:
        raise ErrorDeEntrada(
            "El cuerpo elegido no tiene dos caras principales opuestas (no parece una lamina)"
        )
    return X, d, lados


def _elegir_lado(X, lados, otros_mm: np.ndarray) -> Tuple[str, dict]:
    """Lado con menos geometria del resto del ensamble delante de el."""
    centros, normales, etiqueta = [], [], []
    for lado, caras in lados.items():
        for _, _, _, _, F in caras:
            a, b, c = X[F[:, 0]], X[F[:, 1]], X[F[:, 2]]
            n = np.cross(b - a, c - a)
            centros.append((a + b + c) / 3)
            normales.append(n / np.linalg.norm(n, axis=1, keepdims=True))
            etiqueta.append(np.full(len(F), lado == "+"))
    C, N, E = np.vstack(centros), np.vstack(normales), np.concatenate(etiqueta)
    delante = {"+": 0, "-": 0}
    if len(otros_mm):
        P = otros_mm
        if len(P) > _MUESTRA_DESVIACION:
            P = P[np.random.default_rng(0).choice(len(P), _MUESTRA_DESVIACION, replace=False)]
        _, j = cKDTree(C).query(P)
        s = np.einsum("ij,ij->i", P - C[j], N[j]) > 1e-2  # 10 µm: ignora caras coincidentes
        delante["+"] = int(np.sum(s & E[j]))
        delante["-"] = int(np.sum(s & ~E[j]))
    if delante["+"] == delante["-"]:
        return "+", {"puntos_delante": delante, "criterio": "sin_evidencia_se_usa_+"}
    lado = "+" if delante["+"] < delante["-"] else "-"
    return lado, {"puntos_delante": delante, "criterio": "lejos_del_resto_del_ensamble"}


def _desviacion_um(gmsh, X, caras) -> float:
    """Desviacion cordal estimada: centroides de triangulos frente a la superficie exacta."""
    total = sum(len(c[4]) for c in caras)
    frac = min(1.0, _MUESTRA_DESVIACION / max(total, 1))
    rng = np.random.default_rng(0)
    peor = 0.0
    for s, _, _, _, F in caras:
        if frac < 1:
            F = F[rng.random(len(F)) < frac]
        if not len(F):
            continue
        C = X[F].mean(axis=1)
        q = np.asarray(gmsh.model.getClosestPoint(2, s, C.ravel())[0]).reshape(-1, 3)
        peor = max(peor, float(np.linalg.norm(C - q, axis=1).max()))
    return peor * 1000.0


def leer_step(
    ruta,
    cuerpo: Optional[str] = None,
    cara: str = "auto",
    tolerancia_um: float = TOLERANCIA_UM,
    progreso: Optional[Callable[[str], None]] = None,
) -> Tuple[Malla, dict]:
    """Malla (µm) de una cara principal de un cuerpo del STEP, e informacion de trazabilidad."""
    if cara not in CARAS:
        raise ErrorDeEntrada(f"cad_cara debe ser una de {CARAS}")
    tolerancia_um = float(tolerancia_um)
    if not np.isfinite(tolerancia_um) or tolerancia_um <= 0:
        raise ErrorDeEntrada("cad_tolerancia_um debe ser > 0")
    aviso = progreso or (lambda _t: None)
    ruta = os.path.abspath(str(ruta))
    cuerpos = listar_cuerpos_step(ruta)
    k = _indice_cuerpo(cuerpos, cuerpo)
    gmsh = _gmsh()
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
        aviso("Importando STEP")
        gmsh.model.occ.importShapes(ruta, highestDimOnly=False)
        gmsh.model.occ.synchronize()
        v = _asociar(gmsh, cuerpos, k)
        gmsh.option.setNumber("Mesh.MeshOnlyVisible", 1)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
        gmsh.model.setVisibility(gmsh.model.getEntities(), 0)
        gmsh.model.setVisibility([(3, v)], 1, recursive=True)
        caja = np.array(gmsh.model.getBoundingBox(3, v)).reshape(2, 3)
        tamano = min(_TAMANO_INICIAL_MM, np.linalg.norm(caja[1] - caja[0]) / 20)

        aviso("Identificando caras del cuerpo")
        gmsh.option.setNumber("Mesh.MeshSizeMax", 4 * tamano)
        gmsh.model.mesh.generate(2)
        X, d, lados = _clasificar(gmsh, v)
        otros = [c.puntos_mm for j, c in enumerate(cuerpos) if j != k]
        lado_auto, evidencia = _elegir_lado(X, lados, np.vstack(otros) if otros else np.zeros((0, 3)))
        lado = lado_auto if cara == "auto" else cara
        elegidas = [(s, inv) for s, inv, *_ in lados[lado]]

        gmsh.model.mesh.clear()
        gmsh.model.setVisibility(gmsh.model.getEntities(), 0)
        gmsh.model.setVisibility([(2, s) for s, _ in elegidas], 1, recursive=True)
        historial = []
        for _ in range(5):
            aviso(f"Triangulando cara del STEP (lado {tamano:.2f} mm)")
            gmsh.option.setNumber("Mesh.MeshSizeMax", tamano)
            gmsh.model.mesh.generate(2)
            X = _nodos(gmsh)
            caras = [(s, inv, None, None, _triangulos(gmsh, s, inv)) for s, inv in elegidas]
            dev = _desviacion_um(gmsh, X, caras)
            historial.append({"tamano_mm": round(tamano, 4), "desviacion_um": round(dev, 4)})
            if dev <= tolerancia_um or tamano <= _TAMANO_MINIMO_MM:
                break
            tamano = max(_TAMANO_MINIMO_MM, 0.9 * tamano * np.sqrt(tolerancia_um / dev))
            gmsh.model.mesh.clear()
    finally:
        gmsh.finalize()

    F = np.vstack([c[4] for c in caras])
    usados, Fc = np.unique(F, return_inverse=True)
    malla = Malla(X[usados] * 1000.0, Fc.reshape(-1, 3))  # mm -> µm
    n = malla.normales_cara()
    A = malla.areas()
    normal_media = (A[:, None] * n).sum(0)
    info = {
        "formato": "STEP",
        "archivo": ruta,
        "cuerpo": cuerpos[k].nombre,
        "cuerpos_disponibles": [c.nombre for c in cuerpos],
        "cara_pedida": cara,
        "cara_usada": lado,
        "cara_automatica": lado_auto,
        "evidencia_cara_automatica": evidencia,
        "direccion_principal": [round(float(x), 6) for x in d],
        "normal_media": [round(float(x), 6) for x in normal_media / np.linalg.norm(normal_media)],
        "caras_brep": len(elegidas),
        "triangulos": int(len(malla.f)),
        "area_mm2": float(A.sum() / 1e6),
        "tolerancia_um": tolerancia_um,
        "desviacion_cordal_estimada_um": historial[-1]["desviacion_um"],
        "tolerancia_cumplida": historial[-1]["desviacion_um"] <= tolerancia_um,
        "refinamiento": historial,
        "unidades": "µm (convertido desde las unidades declaradas en el STEP)",
    }
    return malla, info


_COBERTURA_MINIMA = 0.5
_NOMBRE_PVB = re.compile(r"pvb|folie|foil|interlayer|zwischenschicht", re.IGNORECASE)


def _proyectar_en_caras(gmsh, caras: List[int], P0: np.ndarray):
    """Punto y normal exactos (B-rep) más cercanos a cada P0 sobre un conjunto de caras."""
    mejor = np.full(len(P0), np.inf)
    P, N = P0.copy(), np.zeros_like(P0)
    for s in caras:
        q, uv = gmsh.model.getClosestPoint(2, s, P0.ravel())
        q = np.asarray(q).reshape(-1, 3)
        n = np.asarray(gmsh.model.getNormal(s, uv)).reshape(-1, 3)
        d = np.linalg.norm(q - P0, axis=1)
        m = d < mejor
        mejor[m], P[m], N[m] = d[m], q[m], n[m]
    return P, N


def _impactos(gmsh, volumen: int, P: np.ndarray, N: np.ndarray) -> np.ndarray:
    """Distancias (mm) desde P, a lo largo de N, a las caras del volumen que cruzan esa recta.

    Una cara cuenta si su punto más cercano a P cae sobre la recta P + t·N (la cara es
    paralela a la de referencia en ese punto); los bordes del cuerpo no cumplen eso.
    Devuelve (len(P), 2): cara cercana y lejana, o NaN si la recta no atraviesa el cuerpo.
    """
    cerca = np.full(len(P), np.inf)
    lejos = np.full(len(P), -np.inf)
    cuenta = np.zeros(len(P), int)
    for _, s in gmsh.model.getBoundary([(3, volumen)], oriented=False):
        q = np.asarray(gmsh.model.getClosestPoint(2, abs(s), P.ravel())[0]).reshape(-1, 3)
        D = q - P
        t = np.einsum("ij,ij->i", D, N)
        r = np.linalg.norm(D - t[:, None] * N, axis=1)
        ok = (r < 2e-3 + 0.01 * np.abs(t)) & (np.abs(t) < 50.0)
        cerca[ok] = np.minimum(cerca[ok], t[ok])
        lejos[ok] = np.maximum(lejos[ok], t[ok])
        cuenta += ok
    valido = (cuenta >= 2) & (lejos - cerca > 1e-4)
    return np.where(valido[:, None], np.column_stack([cerca, lejos]), np.nan)


def _ajuste_lineal(P_mm: np.ndarray, d_um: np.ndarray, origen_mm: np.ndarray):
    A = np.column_stack([np.ones(len(P_mm)), P_mm - origen_mm])
    c, *_ = np.linalg.lstsq(A, d_um, rcond=None)
    r = d_um - A @ c
    return float(c[0]), c[1:], float(np.sqrt(np.mean(r**2))), float(np.abs(r).max())


@lru_cache(maxsize=4)
def _capas_cache(ruta, _mtime, _tam, cuerpo, cara, n_muestras):
    return _capas_desde_step(ruta, cuerpo, cara, n_muestras, None)


def capas_desde_step(ruta, cuerpo: Optional[str] = None, cara: str = "auto",
                     n_muestras: int = 1500, progreso: Optional[Callable[[str], None]] = None) -> dict:
    """Capas del laminado según el CAD: orden, espesores nominales, gradientes y cuña.

    Toma `cuerpo` (su cara exterior, como en leer_step) como referencia, muestrea puntos sobre
    ella y mide, sobre la geometría exacta del STEP y a lo largo de la normal, dónde entra y
    sale cada cuerpo que la cubre. Son capas los cuerpos que cubren al menos la mitad de la
    cara; el resto del ensamble (marcos, adhesivos, clips) queda fuera.
    """
    ruta = os.path.abspath(str(ruta))
    st = os.stat(ruta)
    if progreso is None:
        return _capas_cache(ruta, st.st_mtime, st.st_size, cuerpo, cara, int(n_muestras))
    return _capas_desde_step(ruta, cuerpo, cara, int(n_muestras), progreso)


def _capas_desde_step(ruta, cuerpo, cara, n_muestras, progreso) -> dict:
    if cara not in CARAS:
        raise ErrorDeEntrada(f"cad_cara debe ser una de {CARAS}")
    aviso = progreso or (lambda _t: None)
    cuerpos = listar_cuerpos_step(ruta)
    k = _indice_cuerpo(cuerpos, cuerpo)
    gmsh = _gmsh()
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
        aviso("Importando STEP")
        gmsh.model.occ.importShapes(ruta, highestDimOnly=False)
        gmsh.model.occ.synchronize()
        v = _asociar(gmsh, cuerpos, k)
        volumenes = [t for _, t in gmsh.model.getEntities(3)]
        gmsh.option.setNumber("Mesh.MeshOnlyVisible", 1)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 0)
        gmsh.model.setVisibility(gmsh.model.getEntities(), 0)
        gmsh.model.setVisibility([(3, v)], 1, recursive=True)
        caja_ref = np.array(gmsh.model.getBoundingBox(3, v)).reshape(2, 3)
        gmsh.option.setNumber("Mesh.MeshSizeMax", min(20.0, np.linalg.norm(caja_ref[1] - caja_ref[0]) / 20))
        aviso("Identificando la cara de referencia")
        gmsh.model.mesh.generate(2)
        X, _, lados = _clasificar(gmsh, v)
        otros = [c.puntos_mm for j, c in enumerate(cuerpos) if j != k]
        lado_auto, _ = _elegir_lado(X, lados, np.vstack(otros) if otros else np.zeros((0, 3)))
        lado = lado_auto if cara == "auto" else cara
        F = np.vstack([c[4] for c in lados[lado]])
        a, b, c = X[F[:, 0]], X[F[:, 1]], X[F[:, 2]]
        n = np.cross(b - a, c - a)
        A = np.linalg.norm(n, axis=1)
        idx = np.random.default_rng(0).choice(len(F), n_muestras, p=A / A.sum())
        P, N = _proyectar_en_caras(gmsh, [c[0] for c in lados[lado]], (a[idx] + b[idx] + c[idx]) / 3)
        hacia_fuera = n[idx] / A[idx, None]
        N = -N * np.sign(np.einsum("ij,ij->i", N, hacia_fuera))[:, None]  # hacia dentro

        extension_ref = np.sort(caja_ref[1] - caja_ref[0])[1:]
        capas = []
        for j, vj in enumerate(volumenes):
            caja = np.array(gmsh.model.getBoundingBox(3, vj)).reshape(2, 3)
            if j != k and (
                np.any(caja[0] > caja_ref[1] + 50) or np.any(caja[1] < caja_ref[0] - 50)
                or np.any(np.sort(caja[1] - caja[0])[1:] < 0.5 * extension_ref)
            ):
                continue
            aviso(f"Midiendo capa candidata: {cuerpos[j].nombre}")
            T = _impactos(gmsh, vj, P, N)
            cobertura = float(np.isfinite(T[:, 0]).mean())
            if cobertura >= _COBERTURA_MINIMA:
                capas.append({"j": j, "T": T, "cobertura": cobertura})
    finally:
        gmsh.finalize()

    if not capas:
        raise ErrorDeEntrada("No se encontró ninguna capa que cubra la cara de referencia")
    comunes = np.all([np.isfinite(c["T"][:, 0]) for c in capas], axis=0)
    if comunes.sum() < 50:
        raise ErrorDeEntrada("Las capas del CAD no se solapan lo suficiente para medir espesores")
    capas.sort(key=lambda c: np.median(c["T"][comunes, 0]))
    Pm = P[comunes]
    origen = Pm.mean(axis=0)
    resultado = []
    for i, c in enumerate(capas):
        T = c["T"][comunes]
        d = (T[:, 1] - T[:, 0]) * 1000.0
        d0, g3, rms3, max3 = _ajuste_lineal(Pm, d, origen)
        _, gxy, rmsxy, _ = _ajuste_lineal(Pm[:, :2], d, origen[:2])
        hueco = None
        if i:
            hueco = float(np.median(T[:, 0] - capas[i - 1]["T"][comunes, 1]) * 1000.0)
        nombre = cuerpos[c["j"]].nombre
        resultado.append({
            "cuerpo": nombre,
            "grupo": "pvb" if _NOMBRE_PVB.search(nombre) else "vidrio",
            "cobertura": round(c["cobertura"], 3),
            "d_nom_um": round(d0, 2),
            "d_min_um": round(float(d.min()), 2),
            "d_max_um": round(float(d.max()), 2),
            "gradiente_um_por_mm": [round(float(x), 6) for x in g3],
            "residuo_lineal_rms_um": round(rms3, 3),
            "residuo_lineal_max_um": round(max3, 3),
            "gradiente_xy_um_por_mm": [round(float(x), 6) for x in gxy],
            "residuo_lineal_xy_rms_um": round(rmsxy, 3),
            "hueco_con_anterior_um": None if hueco is None else round(hueco, 2),
        })
    pvb = [i for i, c in enumerate(resultado) if c["grupo"] == "pvb"]
    idx_pvb = pvb[0] if pvb else None
    cuna = None
    if idx_pvb is not None:
        gxy = np.array(resultado[idx_pvb]["gradiente_xy_um_por_mm"])
        g3 = np.array(resultado[idx_pvb]["gradiente_um_por_mm"])
        n0 = -N[comunes].mean(axis=0)
        n0 /= np.linalg.norm(n0)
        tangente = g3 - (g3 @ n0) * n0
        direccion = gxy / np.linalg.norm(gxy) if np.linalg.norm(gxy) > 1e-3 else np.array([1.0, 0.0])
        cuna = {
            "w_nom_xy_mrad": round(float(np.linalg.norm(gxy)), 5),
            "w_superficie_mrad": round(float(np.linalg.norm(tangente)), 5),
            "direccion_cuna": [round(float(x), 6) for x in direccion],
        }
    return {
        "archivo": ruta,
        "mtime": os.stat(ruta).st_mtime,
        "cuerpo_referencia": cuerpos[k].nombre,
        "cara_pedida": cara,
        "cara": lado,
        "muestras": int(comunes.sum()),
        "origen_um": [round(float(x) * 1000.0, 3) for x in origen],
        "capas": resultado,
        "idx_pvb": idx_pvb,
        "cuna": cuna,
    }


def nominal_cad(info: dict, P_um: np.ndarray) -> np.ndarray:
    """Espesores (µm) del modelo lineal 3D del CAD en puntos P (µm, marco CAD)."""
    d0 = np.array([c["d_nom_um"] for c in info["capas"]])
    G = np.array([c["gradiente_um_por_mm"] for c in info["capas"]])
    return d0 + ((np.asarray(P_um, float) - np.array(info["origen_um"])) / 1000.0) @ G.T


def config_capas_desde_cad(info: dict) -> dict:
    """Claves de config (capas, cuna, direccion_cuna) que salen del CAD."""
    capas = info["capas"]
    out = {
        "capas": {
            "d_nom": [c["d_nom_um"] for c in capas],
            "nombres": [c["cuerpo"] for c in capas],
            "grupos": [c["grupo"] for c in capas],
            "gradiente_nominal": [c["gradiente_um_por_mm"] for c in capas],
            "origen_nominal_xy": info["origen_um"][:2],
            "origen_nominal_z": info["origen_um"][2],
        }
    }
    if info.get("idx_pvb") is not None:
        out["capas"]["idx_pvb"] = info["idx_pvb"]
        out["cuna"] = {"w_nom": info["cuna"]["w_nom_xy_mrad"]}
        out["direccion_cuna"] = info["cuna"]["direccion_cuna"]
    return out


def leer_cad(ruta, cuerpo=None, cara="auto", tolerancia_um=TOLERANCIA_UM, escala_stl=1.0,
             progreso=None) -> Tuple[Malla, dict]:
    """CAD nominal en µm desde STL (con escala declarada) o STEP (unidades propias)."""
    if es_step(ruta):
        return leer_step(ruta, cuerpo, cara, tolerancia_um, progreso)
    from motor.geometria.cad import leer_stl

    escala = float(escala_stl)
    if not np.isfinite(escala) or escala <= 0:
        raise ErrorDeEntrada("escala_cad debe ser > 0")
    malla = leer_stl(str(ruta))
    if escala != 1.0:
        malla = Malla(malla.v * escala, malla.f)
    return malla, {"formato": "STL", "archivo": os.path.abspath(str(ruta)), "escala": escala}
