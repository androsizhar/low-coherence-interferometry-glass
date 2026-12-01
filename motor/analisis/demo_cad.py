"""Escenario sintético sobre el CAD que sube la persona (STL o STEP).

Elige al azar una zona interior de la cara exterior del CAD, inventa una pieza "verdadera"
cercana al nominal (espesores, cuña del PVB, forma y materiales con variaciones moderadas) y
simula lo que mediría el interferómetro: mediciones, muestras de referencia A/B y config.
La verdad usada se guarda aparte (verdad.npz, escenario.json) para comparar con el análisis.
Nada de esto son mediciones reales.
"""

from __future__ import annotations

import json
import os
from typing import Callable, Optional

import numpy as np

from motor.analisis.demo import INSTR, LAM0, MATERIALES_APRIORI, STANDOFF, UM
from motor.geometria.cad import ErrorDeEntrada, Malla, Transformacion, _rodrigues
from motor.medicion.materiales import BK7, Cauchy, Desplazado
from motor.medicion.modelo_directo import Capa
from motor.medicion.simulador import fuente_gauss, interferograma, rejilla_k

N_LADO = 11
MARGEN_MM = 25.0
LADO_MM = (70.0, 100.0)
LADO_MINIMO_MM = 40.0
W_NOM = 0.35
CATALOGO_VIDRIO_EXT = (2100.0, 2300.0)
CATALOGO_VIDRIO_INT = (1600.0, 1800.0)
D_PVB = 760.0
PROB_DEFECTO = 0.3


def _evaluar(malla: Malla, X, Y):
    from motor.analisis.pipeline import evaluar_malla_en_xy

    return evaluar_malla_en_xy(malla, X, Y)


def _campo(rng, amplitud, n=2, lam_mm=(40.0, 120.0)):
    """Ondulación suave: suma de senos con longitud de onda en lam_mm y dirección al azar."""
    ondas = []
    for _ in range(n):
        ang = rng.uniform(0, 2 * np.pi)
        lam = rng.uniform(*lam_mm)
        ondas.append((np.cos(ang) / lam, np.sin(ang) / lam, rng.uniform(0, 2 * np.pi)))
    amp = amplitud * rng.uniform(0.5, 1.0) / np.sqrt(n)

    def f(a, b):
        return amp * sum(np.sin(2 * np.pi * (fa * a + fb * b) + fi) for fa, fb, fi in ondas)

    return f


def _gauss(a, b, a0, b0, r):
    return np.exp(-((a - a0) ** 2 + (b - b0) ** 2) / r**2)


def elegir_zona(malla: Malla, rng, lado_mm: float):
    """Centro (µm) de un cuadrado XY de lado_mm con MARGEN_MM de CAD alrededor."""
    candidatos = malla.muestrear(400, rng)[:, :2]
    while lado_mm >= LADO_MINIMO_MM:
        semi = (lado_mm / 2 + MARGEN_MM) * UM
        s = np.linspace(-semi, semi, 9)
        A, B = np.meshgrid(s, s)
        X = candidatos[:, 0, None] + A.ravel()[None]
        Y = candidatos[:, 1, None] + B.ravel()[None]
        Z, _ = _evaluar(malla, X, Y)
        validos = np.flatnonzero(np.isfinite(Z).all(axis=1))
        if len(validos):
            return candidatos[rng.choice(validos)], lado_mm
        lado_mm *= 0.75
    raise ErrorDeEntrada(
        "El CAD no tiene una zona continua de al menos "
        f"{LADO_MINIMO_MM:.0f} mm (+{MARGEN_MM:.0f} mm de margen) vista desde z: "
        "no se puede simular un barrido sobre él."
    )


def generar_desde_cad(
    carpeta: str,
    cad: str,
    *,
    cuerpo: Optional[str] = None,
    cara: str = "auto",
    tolerancia_um: float = 1.0,
    escala_stl: float = 1.0,
    semilla: int = 0,
    n_lado: int = N_LADO,
    N: int = 2**14,
    progreso: Optional[Callable[[float, str], None]] = None,
    malla: Optional[Malla] = None,
) -> str:
    from motor.geometria.step import (
        capas_desde_step,
        config_capas_desde_cad,
        es_step,
        leer_cad,
        nominal_cad,
    )

    avisar = progreso or (lambda f, t: None)
    rng = np.random.default_rng(semilla)
    cad = os.path.abspath(cad)
    step = es_step(cad)
    if malla is None:
        avisar(0.02, "Leyendo el CAD")
        malla, info_cad = leer_cad(
            cad,
            cuerpo=cuerpo,
            cara=cara,
            tolerancia_um=tolerancia_um,
            escala_stl=escala_stl,
            progreso=lambda t: avisar(0.05, t),
        )
        if step:
            cuerpo = info_cad.get("cuerpo", cuerpo)
    info_capas = None
    if step:
        avisar(0.25, "Leyendo las capas del CAD para usarlas como diseño")
        try:
            info_capas = capas_desde_step(cad, cuerpo, cara, progreso=lambda t: avisar(0.3, t))
        except ErrorDeEntrada:
            info_capas = None
        if info_capas and (len(info_capas["capas"]) != 3 or info_capas["idx_pvb"] != 1):
            info_capas = None  # el simulador supone vidrio / PVB / vidrio

    avisar(0.40, "Eligiendo una zona de barrido al azar sobre el CAD")
    centro, lado = elegir_zona(malla, rng, rng.uniform(*LADO_MM))
    semi = lado / 2 * UM
    s = np.linspace(-semi, semi, n_lado)
    A, B = np.meshgrid(s, s)
    jitter = rng.normal(0.0, 0.3 * UM, (2, A.size))
    x = centro[0] + A.ravel() + jitter[0]
    y = centro[1] + B.ravel() + jitter[1]
    Z, n_out = _evaluar(malla, x, y)
    if not np.all(np.isfinite(Z)):
        raise ErrorDeEntrada("la zona elegida se sale del CAD; vuelva a generar")
    Q = np.column_stack([x, y, Z])

    n_media = n_out.mean(axis=0)
    if info_capas:
        u = np.array(info_capas["cuna"]["direccion_cuna"], float)
    else:
        u = -n_media[:2]
        u = u / np.linalg.norm(u) if np.linalg.norm(u) > 0.1 else np.array([1.0, 0.0])
        u = np.round(u, 4)
    u /= np.linalg.norm(u)
    v = np.array([-u[1], u[0]])

    def locales(xu, yu):
        rel = np.stack([np.asarray(xu) - centro[0], np.asarray(yu) - centro[1]], -1) / UM
        return rel @ u, rel @ v

    # --- diseño nominal: el del CAD si trae las capas; si no, valores de catálogo ---
    if info_capas:

        def nominal(xu, yu):
            zs, _ = _evaluar(malla, xu, yu)
            return nominal_cad(info_capas, np.stack([xu, yu, zs], axis=-1))

        d_nom = nominal(np.array([centro[0]]), np.array([centro[1]]))[0]
    else:
        d_nom = np.array([rng.choice(CATALOGO_VIDRIO_EXT), D_PVB, rng.choice(CATALOGO_VIDRIO_INT)])

        def nominal(xu, yu):
            a, _ = locales(xu, yu)
            return d_nom + np.stack([0 * a, W_NOM * a, 0 * a], axis=-1)

    # --- pieza "verdadera" cercana al nominal ---
    error_cuna = float(np.clip(rng.normal(0.0, 0.03), -0.08, 0.08))
    curv_w = rng.uniform(-4e-4, 4e-4)
    off = rng.normal(0.0, [2.0, 4.0, 2.0])
    inclin = [rng.normal(0.0, 0.015, 2), None, rng.normal(0.0, 0.015, 2)]
    campos = [_campo(rng, 2.0), _campo(rng, 0.6, lam_mm=(70.0, 150.0)), _campo(rng, 1.5)]
    semi_mm = lado / 2
    defecto = None
    if rng.random() < PROB_DEFECTO:
        defecto = {
            "tipo": "adelgazamiento_local_PVB",
            "a_mm": float(rng.uniform(-0.6, 0.6) * semi_mm),
            "b_mm": float(rng.uniform(-0.6, 0.6) * semi_mm),
            "radio_mm": float(rng.uniform(8.0, 14.0)),
            "profundidad_um": float(rng.uniform(8.0, 14.0)),
        }

    def espesores(xu, yu):
        a, b = locales(xu, yu)
        nom = nominal(xu, yu)
        d1 = nom[..., 0] + off[0] + inclin[0][0] * a + inclin[0][1] * b + campos[0](a, b)
        d2 = nom[..., 1] + off[1] + error_cuna * a + 0.5 * curv_w * a**2 + campos[1](a, b)
        if defecto:
            d2 = d2 - defecto["profundidad_um"] * _gauss(
                a, b, defecto["a_mm"], defecto["b_mm"], defecto["radio_mm"]
            )
        d3 = nom[..., 2] + off[2] + inclin[2][0] * a + inclin[2][1] * b + campos[2](a, b)
        return np.stack([d1, d2, d3], axis=-1)

    forma = {
        "a_mm": float(rng.uniform(-0.5, 0.5) * semi_mm),
        "b_mm": float(rng.uniform(-0.5, 0.5) * semi_mm),
        "radio_mm": float(rng.uniform(25.0, 40.0)),
        "amplitud_um": float(rng.uniform(-8.0, 8.0)),
        "constante_um": float(rng.normal(0.0, 2.0)),
    }
    campo_forma = _campo(rng, 1.5)

    def delta_frente(xu, yu):
        a, b = locales(xu, yu)
        return (
            forma["constante_um"]
            + forma["amplitud_um"] * _gauss(a, b, forma["a_mm"], forma["b_mm"], forma["radio_mm"])
            + campo_forma(a, b)
        )

    vidrio = Desplazado(BK7, float(rng.uniform(0.003, 0.008)))
    pvb = Cauchy(A=float(rng.uniform(1.468, 1.475)), B=0.0060, nombre="pvb_verdadero")
    materiales = [vidrio, pvb, vidrio]
    ruido = float(rng.uniform(0.008, 0.014))

    def capas(d):
        return [Capa(m, float(e)) for m, e in zip(materiales, d)]

    # --- medición simulada ---
    k = rejilla_k(N=N)
    S = fuente_gauss(k, LAM0)
    d_true = espesores(x, y)
    delta0 = delta_frente(x, y)
    distancia = STANDOFF + rng.normal(0.0, 150.0, len(x))
    tips = Q + n_out * distancia[:, None]
    T = Transformacion(
        _rodrigues(rng.normal(0.0, 4e-4, 3)),
        np.array([centro[0], centro[1], float(np.mean(Z))]) + rng.uniform(-3000, 3000, 3),
    )
    I = np.empty((len(x), k.size))
    for i in range(len(x)):
        if i % 10 == 0:
            avisar(0.45 + 0.40 * i / len(x), f"Simulando interferogramas ({i}/{len(x)})")
        theta0 = abs(rng.normal(0.0, 0.5e-3))
        I[i] = interferograma(
            capas(d_true[i]),
            k,
            S,
            INSTR.offset + distancia[i] - delta0[i],
            ruido=ruido,
            rng=rng,
            theta0=theta0,
        )
    posicion = (tips - T.t) @ T.R
    normal = (-n_out) @ T.R
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)

    os.makedirs(carpeta, exist_ok=True)
    np.savez(
        os.path.join(carpeta, "mediciones.npz"),
        k=k,
        I=I,
        posicion=posicion,
        normal=normal,
        id=np.arange(len(x)),
    )

    avisar(0.88, "Simulando muestras de referencia A (calibración) y B (validación)")
    sd = np.ones(3)
    d_a = np.round(d_nom + rng.normal(0.0, 3.0, 3), 1)
    d_b = np.round(d_nom + rng.uniform([-60, -40, -60], [60, 40, 60]), 1)
    for nombre, d_ref, m in (("calibracion.npz", d_a, 30), ("validacion.npz", d_b, 10)):
        Is = [interferograma(capas(d_ref), k, S, INSTR.offset + STANDOFF, ruido=ruido, rng=rng)
              for _ in range(m)]
        np.savez(os.path.join(carpeta, nombre), k=k, I=np.array(Is), d_ref=d_ref, sigma_d_ref=sd)

    # --- verdad para comparar ---
    gradiente = np.array([[0.0, 0.0], W_NOM * u, [0.0, 0.0]])
    dnom_pts = nominal(x, y)
    D_cum = np.concatenate([np.zeros((len(x), 1)), np.cumsum(d_true, 1)], 1)
    N_cum = np.concatenate([np.zeros((len(x), 1)), np.cumsum(dnom_pts, 1)], 1)
    verdad_delta = delta0[None] - (D_cum - N_cum).T
    h = 0.5 * UM
    w_puntos = (
        espesores(x + h * u[0], y + h * u[1])[:, 1] - espesores(x - h * u[0], y - h * u[1])[:, 1]
    ) / (2 * h / UM)
    w_nominal = (
        nominal(x + h * u[0], y + h * u[1])[:, 1] - nominal(x - h * u[0], y - h * u[1])[:, 1]
    ) / (2 * h / UM)
    np.savez(
        os.path.join(carpeta, "verdad.npz"),
        xy_cad=np.column_stack([x, y]),
        d=d_true,
        delta=verdad_delta,
        w=w_puntos,
        ng_verdadero=np.array([float(m.n_grupo(LAM0)) for m in materiales]),
    )

    config = {
        "origen_datos": "simulado",
        "mediciones": "mediciones.npz",
        "calibracion": {
            "archivo": "calibracion.npz",
            "validacion": "validacion.npz",
            "muestra_id": f"sintetica-A-{semilla}",
            "validacion_muestra_id": f"sintetica-B-{semilla}",
        },
        "cad": cad,
        "instrumento": {"lam0": LAM0, "offset": INSTR.offset},
        "capas": {
            "d_nom": d_nom.tolist(),
            "tol_d": [10.0, 25.0, 10.0],
            "ng_prior": [float(m.n_grupo(LAM0)) for m in MATERIALES_APRIORI],
            "grupos": ["vidrio", "pvb", "vidrio"],
            "nombres": ["vidrio_ext", "pvb", "vidrio_int"],
            "idx_pvb": 1,
            "gradiente_nominal": gradiente.tolist(),
            "origen_nominal_xy": centro.tolist(),
        },
        "cuna": {"w_nom": W_NOM, "tol": 0.10},
        "rango_frontal": [STANDOFF - 1500.0, STANDOFF + 1500.0],
        "prior_montaje": [150.0, 1e-3],
        "registro": {
            "modo": "fijo",
            "R": T.R.tolist(),
            "t": T.t.tolist(),
            "covarianza": np.zeros((6, 6)).tolist(),
            "fuente": "pose exacta del escenario sintetico sobre el CAD",
        },
        "tol_delta": [15.0] * 4,
        "direccion_cuna": u.tolist(),
        "materiales_apriori": ["BK7", "PVB_SUPUESTO", "BK7"],
        "hud": {"theta_i_deg": 62.0, "Rp": 600000.0, "Rv": 900000.0},
        "salida": "salida",
        "semilla": int(semilla),
        "escala_cad": 1.0 if step else float(escala_stl),
    }
    if step:
        config.update(
            {"cad_cuerpo": cuerpo, "cad_cara": cara, "cad_tolerancia_um": float(tolerancia_um)}
        )
    if info_capas:
        desde_cad = config_capas_desde_cad(info_capas)
        config["capas"].update(desde_cad["capas"])
        config["cuna"].update(desde_cad["cuna"])
        config["direccion_cuna"] = desde_cad["direccion_cuna"]
        config["capas_origen"] = "cad"
        config["capas_desde_cad"] = info_capas
    else:
        config["capas_origen"] = "manual"
    ruta = os.path.join(carpeta, "config.json")
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=2, ensure_ascii=False)

    resumen = {
        "aviso": "Escenario SINTÉTICO generado sobre el CAD: no son mediciones reales.",
        "semilla": int(semilla),
        "cad": cad,
        "cuerpo": cuerpo,
        "zona": {
            "centro_xy_mm": (centro / UM).round(2).tolist(),
            "lado_mm": round(float(lado), 1),
            "puntos": int(len(x)),
            "normal_media": (n_media / np.linalg.norm(n_media)).round(3).tolist(),
            "direccion_cuna_xy": u.tolist(),
        },
        "verdad": {
            "diseno": "capas del CAD" if info_capas else "catálogo (el CAD no trae las capas)",
            "d_nominal_centro_um": np.round(d_nom, 2).tolist(),
            "desfase_medio_espesores_um": off.round(2).tolist(),
            "cuna_real_um_por_mm": round(float(w_nominal.mean()) + error_cuna, 4),
            "cuna_nominal_um_por_mm": round(float(w_nominal.mean()), 4),
            "error_cuna_vs_diseno_um_por_mm": round(error_cuna, 4),
            "cuna_en_puntos_min_max": [round(float(w_puntos.min()), 3), round(float(w_puntos.max()), 3)],
            "defecto": defecto,
            "desviacion_forma_frente": forma,
            "ng_vidrio": round(float(vidrio.n_grupo(LAM0)), 5),
            "ng_pvb": round(float(pvb.n_grupo(LAM0)), 5),
            "ruido_interferograma": round(ruido, 4),
            "muestra_A_d_ref_um": d_a.tolist(),
            "muestra_B_d_ref_um": d_b.tolist(),
        },
        "archivos_verdad": "verdad.npz: d (µm), delta (µm, 4 interfaces), w (µm/mm) en xy_cad (µm)",
    }
    with open(os.path.join(carpeta, "escenario.json"), "w", encoding="utf-8") as fh:
        json.dump(resumen, fh, indent=2, ensure_ascii=False)
    avisar(0.98, "Escenario sintético listo")
    return ruta
