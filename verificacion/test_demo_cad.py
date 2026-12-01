import json

import numpy as np

from motor.analisis.demo import UM
from motor.analisis.demo_cad import generar_desde_cad
from motor.analisis.pipeline import ejecutar_desde_config
from motor.geometria.cad import escribir_stl, malla_desde_grilla


def _parabrisas(ruta):
    """Superficie inclinada y curva de 400x300 mm en mm, como un parabrisas en coordenadas coche."""
    xs, ys = np.linspace(-200, 200, 81) * UM, np.linspace(-150, 150, 61) * UM
    X, Y = np.meshgrid(xs, ys)
    Z = 0.55 * X + X**2 / (2 * 3000 * UM) + Y**2 / (2 * 2500 * UM)
    escribir_stl(str(ruta), malla_desde_grilla(X / UM, Y / UM, Z / UM))


def test_ejemplo_sobre_cad_se_analiza_y_recupera_la_verdad(tmp_path):
    cad = tmp_path / "parabrisas_mm.stl"
    _parabrisas(cad)
    config = generar_desde_cad(str(tmp_path / "ej"), str(cad), escala_stl=1000.0, semilla=3, n_lado=8)
    c = json.loads(open(config, encoding="utf-8").read())
    assert c["origen_datos"] == "simulado" and c["escala_cad"] == 1000.0
    assert c["cad"] == str(cad)
    # la cuña crece "hacia arriba" del vidrio inclinado: z aumenta con x
    assert c["direccion_cuna"][0] > 0.95
    _, inf = ejecutar_desde_config(config, verbose=False)
    verdad = np.load(tmp_path / "ej" / "verdad.npz")
    mapas = np.load(tmp_path / "ej" / "salida" / "mapas.npz")
    ids = mapas["ids_validos"]
    assert np.abs(mapas["d_puntos"] - verdad["d"][ids]).max() < 2.0
    assert abs(inf["cuna_pvb_mrad"]["media"] - verdad["w"].mean()) < 0.03
    np.testing.assert_allclose(inf["calibracion"]["ng"], verdad["ng_verdadero"], atol=2e-3)
    resumen = json.loads((tmp_path / "ej" / "escenario.json").read_text(encoding="utf-8"))
    assert "SINTÉTICO" in resumen["aviso"] and resumen["semilla"] == 3


def test_semillas_distintas_dan_piezas_distintas_pero_cercanas_al_nominal(tmp_path):
    cad = tmp_path / "parabrisas_mm.stl"
    _parabrisas(cad)
    zonas, cunas = [], []
    for semilla in (1, 2):
        carpeta = tmp_path / f"s{semilla}"
        generar_desde_cad(str(carpeta), str(cad), escala_stl=1000.0, semilla=semilla, n_lado=5, N=2**12)
        r = json.loads((carpeta / "escenario.json").read_text(encoding="utf-8"))
        zonas.append(r["zona"]["centro_xy_mm"])
        cunas.append(r["verdad"]["cuna_real_um_por_mm"])
        assert abs(r["verdad"]["cuna_real_um_por_mm"] - 0.35) <= 0.08
        assert max(abs(np.array(r["verdad"]["desfase_medio_espesores_um"]))) < 20
    assert zonas[0] != zonas[1] and cunas[0] != cunas[1]
