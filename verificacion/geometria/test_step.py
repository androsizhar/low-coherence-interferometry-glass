import re

import numpy as np
import pytest

from motor.geometria.step import leer_cad, leer_step, listar_cuerpos_step
from motor.medicion.lectura import ErrorDeEntrada

gmsh = pytest.importorskip("gmsh")


def _escribir_step(ruta, construir, nombres):
    """STEP generado con gmsh y renombrado como lo haria CATIA (nombre en el BREP)."""
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("prueba")
        construir(gmsh.model.occ)
        gmsh.model.occ.synchronize()
        gmsh.write(str(ruta))
    finally:
        gmsh.finalize()
    texto = ruta.read_text(encoding="latin-1")
    it = iter(nombres)
    texto, n = re.subn(
        r"MANIFOLD_SOLID_BREP\('[^']*'", lambda _: f"MANIFOLD_SOLID_BREP('{next(it)}'", texto
    )
    assert n == len(nombres)
    ruta.write_text(texto, encoding="latin-1")
    return ruta


@pytest.fixture(scope="module")
def ensamble(tmp_path_factory):
    # vidrio exterior z 2..4 mm, PVB z 1..2 mm y un soporte debajo: el exterior es la cara +z
    def construir(occ):
        occ.addBox(0, 0, 2, 100, 80, 2)
        occ.addBox(0, 0, 1, 100, 80, 1)
        occ.addBox(40, 30, -5, 20, 20, 5)

    ruta = tmp_path_factory.mktemp("step") / "parabrisas.stp"
    return _escribir_step(ruta, construir, ["HUD_Aussenscheibe", "HUD_PVB-Folie", "Klammer"])


def test_lista_cuerpos_con_nombres_del_step(ensamble):
    cuerpos = listar_cuerpos_step(ensamble)
    assert [c.nombre for c in cuerpos] == ["HUD_Aussenscheibe", "HUD_PVB-Folie", "Klammer"]
    assert cuerpos[0].n_caras == 6
    assert np.allclose(cuerpos[0].bbox_mm, [[0, 0, 2], [100, 80, 4]])


def test_cara_automatica_es_la_exterior_en_um_con_normal_hacia_fuera(ensamble):
    malla, info = leer_step(ensamble, "HUD_Aussenscheibe")
    assert info["cara_usada"] == "+"
    assert info["evidencia_cara_automatica"]["criterio"] == "lejos_del_resto_del_ensamble"
    assert np.allclose(malla.v[:, 2], 4000.0)
    assert np.allclose(malla.normales_cara(), [0, 0, 1])
    assert malla.areas().sum() == pytest.approx(100e3 * 80e3, rel=1e-9)
    assert info["tolerancia_cumplida"]
    malla.normales_vertice()  # superficie sin vertices aislados ni caras opuestas


def test_cara_forzada_y_cuerpo_inexistente(ensamble):
    malla, info = leer_step(ensamble, "HUD_Aussenscheibe", cara="-")
    assert info["cara_usada"] == "-" and info["cara_automatica"] == "+"
    assert np.allclose(malla.v[:, 2], 2000.0)
    assert np.allclose(malla.normales_cara(), [0, 0, -1])
    with pytest.raises(ErrorDeEntrada, match="no existe"):
        leer_step(ensamble, "Innenscheibe")
    with pytest.raises(ErrorDeEntrada, match="varios cuerpos"):
        leer_step(ensamble)


def test_superficie_curva_cumple_tolerancia_cordal(tmp_path):
    # lamina cilindrica R=200 mm, 2 mm de espesor: la triangulacion se refina hasta 0.5 µm
    def construir(occ):
        exterior = occ.addCylinder(0, -40, 0, 0, 80, 0, 200)
        interior = occ.addCylinder(0, -40, 0, 0, 80, 0, 198)
        anillo = occ.cut([(3, exterior)], [(3, interior)])[0]
        caja = occ.addBox(-60, -40, 150, 120, 80, 60)
        occ.intersect(anillo, [(3, caja)])

    ruta = _escribir_step(tmp_path / "curvo.step", construir, ["Vidrio curvo"])
    malla, info = leer_step(ruta, cara="+", tolerancia_um=0.5)
    assert info["desviacion_cordal_estimada_um"] <= 0.5 and info["tolerancia_cumplida"]
    assert len(info["refinamiento"]) >= 2  # la malla inicial no bastaba
    r = np.hypot(malla.v[:, 0], malla.v[:, 2])
    assert np.allclose(r, 200e3, atol=1e-3)  # nodos sobre la superficie exacta (µm)
    radial = np.c_[malla.v[:, 0], np.zeros(len(malla.v)), malla.v[:, 2]] / r[:, None]
    assert np.all(np.einsum("ij,ij->i", malla.normales_vertice(), radial) > 0.99)


def test_leer_cad_despacha_stl_con_escala(tmp_path):
    from motor.geometria.cad import Malla, escribir_stl

    p = tmp_path / "plano.stl"
    escribir_stl(str(p), Malla([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]]))
    malla, info = leer_cad(p, escala_stl=1000.0)
    assert info["formato"] == "STL" and np.allclose(malla.v.max(0), [1000, 1000, 0])


W_CUNA = 0.0005  # rad = 0.5 µm/mm


@pytest.fixture(scope="module")
def laminado(tmp_path_factory):
    """Exterior z -2.1..0 (cara medida en z=-2.1), PVB con cuña en x, interior inclinado y un clip."""

    def construir(occ):
        occ.addBox(0, 0, -2.1, 100, 50, 2.1)
        pvb = occ.addBox(0, 0, 0, 100, 50, 3)
        tapa = occ.addBox(-50, -10, 0.76, 300, 70, 10)
        occ.rotate([(3, tapa)], 0, 0, 0.76, 0, 1, 0, -W_CUNA)
        occ.cut([(3, pvb)], [(3, tapa)])
        interior = occ.addBox(0, 0, 0.76, 100, 50, 1.6)
        occ.rotate([(3, interior)], 0, 0, 0.76, 0, 1, 0, -W_CUNA)
        occ.addBox(40, 20, 3, 5, 5, 5)

    ruta = tmp_path_factory.mktemp("lam") / "laminado.stp"
    return _escribir_step(
        ruta, construir, ["HUD_Aussenscheibe", "HUD_A-PVB-Folie", "HUD_Innenscheibe", "Klammer"]
    )


def test_capas_desde_step_mide_orden_espesores_y_cuna(laminado):
    from motor.geometria.step import capas_desde_step, config_capas_desde_cad

    info = capas_desde_step(laminado, "HUD_Aussenscheibe", n_muestras=400)
    assert [c["cuerpo"] for c in info["capas"]] == [
        "HUD_Aussenscheibe", "HUD_A-PVB-Folie", "HUD_Innenscheibe"
    ]  # el clip no cubre el vidrio
    assert [c["grupo"] for c in info["capas"]] == ["vidrio", "pvb", "vidrio"]
    ext, pvb, inte = info["capas"]
    assert abs(ext["d_nom_um"] - 2100) < 0.5 and abs(inte["d_nom_um"] - 1600) < 0.5
    # PVB: 760 µm en x=0 y +0.5 µm/mm en x → en el centro (x≈50) ≈ 785 µm
    x0 = info["origen_um"][0] / 1000
    assert abs(pvb["d_nom_um"] - (760 + 0.5 * x0)) < 1.0
    assert abs(pvb["gradiente_um_por_mm"][0] - 0.5) < 0.01
    assert abs(info["cuna"]["w_nom_xy_mrad"] - 0.5) < 0.01
    assert info["cuna"]["direccion_cuna"][0] > 0.99
    assert all(abs(c["hueco_con_anterior_um"] or 0) < 0.5 for c in info["capas"])
    cfg = config_capas_desde_cad(info)
    assert cfg["capas"]["idx_pvb"] == 1 and len(cfg["capas"]["gradiente_nominal"][0]) == 3
    assert cfg["cuna"]["w_nom"] == info["cuna"]["w_nom_xy_mrad"]


def test_nominal_3d_en_pipeline_reproduce_el_cad_inclinado():
    from motor.analisis.pipeline import ConfigPipeline
    from motor.medicion.lectura import Instrumento

    # vidrio inclinado z = 0.5 x; espesor lineal en 3D: d = 1000 + 0.4 x + 0.3 z (µm, mm)
    cfg = ConfigPipeline(
        instrumento=Instrumento(lam0=1.55, offset=10000.0), d_nom=[1000.0], tol_d=[10.0],
        ng_prior=[1.48], grupos=["pvb"], nombres_capas=["pvb"], idx_pvb=0, w_nom=0.55, tol_w=0.1,
        gradiente_nominal=[[0.4, 0.0, 0.3]],
    )
    x = np.array([0.0, 100.0]) * 1000
    d = cfg.nominal_en_xy(np.column_stack([x, [0, 0]]), 0.5 * x)[:, 0]
    np.testing.assert_allclose(d, [1000.0, 1000 + 40 + 15])
    n = np.array([-0.5, 0.0, 1.0]) / np.hypot(0.5, 1.0)
    assert abs(cfg.cuna_nominal_mapa(n[None])[0] - (0.4 + 0.3 * 0.5)) < 1e-12
    with pytest.raises(ErrorDeEntrada):
        cfg.nominal_en_xy(np.zeros((1, 2)))
