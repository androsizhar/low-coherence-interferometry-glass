from pathlib import Path
import numpy as np
import pytest

from motor.salida.visualizacion import (
    _capas_vista,
    _triangulos_mask,
    cargar_mapas,
    crear_corte,
    crear_mapas,
    crear_comparaciones,
    crear_vista_3d,
    figura_comparacion,
    figura_corte,
    figura_mapa,
    geometria_vista_3d,
    perfil_corte,
)


def test_corte_espesores_coinciden_con_d_media(datos_visual):
    perfil = perfil_corte(datos_visual, n=7)
    np.testing.assert_allclose(
        perfil["d_media_um"], datos_visual["d_media"][:, 2, :].T, atol=1e-6, rtol=0
    )
    np.testing.assert_allclose(
        np.diff(perfil["interfaces_um"], axis=1), perfil["d_media_um"], atol=1e-6, rtol=0
    )


def test_corte_no_puentea_hueco(datos_visual):
    datos_visual["mascara_soporte"][2, 3] = False
    perfil = perfil_corte(datos_visual, n=61)
    centro = 30
    assert not perfil["soporte"][centro]
    assert np.isnan(perfil["interfaces_um"][centro]).all()
    assert not perfil["soporte"][25:36].any()
    assert perfil["soporte"][0] and perfil["soporte"][-1]


def test_corte_incluye_zonas_cuna_fuera_tolerancia(datos_visual):
    datos_visual["P_fuera_w"] = np.where(datos_visual["X"] > 0, 0.9, 0.01)
    perfil = perfil_corte(datos_visual, n=7)
    np.testing.assert_allclose(perfil["P_fuera_w"], datos_visual["P_fuera_w"][2])
    assert (perfil["P_fuera_w"] > 0.05).sum() == 3


def test_malla_no_cubre_huecos(datos_visual):
    mask = datos_visual["mascara_soporte"]
    mask[2, 3] = False
    tri = _triangulos_mask(mask)
    assert mask.ravel()[tri].all()
    assert not np.isin(2 * 7 + 3, tri).any()


def test_exageracion_conserva_curvatura_nominal(datos_visual):
    datos_visual["interfaces_nominales"][..., 0] += 10
    S = geometria_vista_3d(datos_visual, exageracion=5)
    np.testing.assert_allclose(S[..., 2], datos_visual["interfaces"][..., 2] + 8)
    np.testing.assert_allclose(S[..., :2], datos_visual["interfaces"][..., :2])
    np.testing.assert_allclose(
        np.diff(S[0, :, :, 2], axis=1),
        np.diff(datos_visual["interfaces_nominales"][0, :, :, 2], axis=1),
    )
    capas = _capas_vista(S, datos_visual, True)
    for j, capa in enumerate(capas):
        np.testing.assert_allclose(capa[1] - capa[0], S[j + 1] - S[j])


def test_exageracion_no_inventa_baseline(datos_visual):
    datos_visual.pop("interfaces_nominales")
    with pytest.raises(ValueError, match="interfaces_nominales"):
        geometria_vista_3d(datos_visual, exageracion=2)


def test_mapa_divergente_simetrico_y_mascara(datos_visual, informe_visual):
    datos_visual["mascara_soporte"][2, 3] = False
    datos_visual["w"][0, 0] = -0.1
    fig = figura_mapa(informe_visual, datos_visual, mapa="cuna")
    imagen = fig.axes[0].collections[0]
    assert imagen.get_clim() == (-0.35, 0.35)
    assert np.ma.getmaskarray(imagen.get_array())[2, 3]
    texto = " ".join(t.get_text() for t in fig.texts)
    assert (
        "no concluyente" in texto
        and "pose sintética exacta" in texto
        and "predicción exploratoria" in texto
    )


def test_capturas_locales_reales_no_uniformes(tmp_path, datos_visual, informe_visual):
    from PIL import Image

    for nombre, funcion in (("mapas", crear_mapas), ("corte", crear_corte)):
        ruta = funcion(informe_visual, datos_visual, tmp_path / f"{nombre}.png")
        imagen = np.asarray(Image.open(ruta))
        assert imagen.std() > 5
        assert "pose sintética exacta" in Image.open(ruta).info["Description"]
    fig = crear_vista_3d(informe_visual, datos_visual, usar_pyvista=False)
    assert fig.backend_vitro == "matplotlib_estatico"
    ruta = crear_vista_3d(
        informe_visual, datos_visual, tmp_path / "vista3d.png", usar_pyvista=False
    )
    assert np.asarray(Image.open(ruta)).std() > 5


def test_npz_seguro(tmp_path, datos_visual):
    ruta = tmp_path / "mapas.npz"
    np.savez(ruta, **datos_visual)
    assert cargar_mapas(ruta)["X"].shape == (5, 7)


def test_pyvista_offscreen_no_uniforme(tmp_path, datos_visual, informe_visual):
    pytest.importorskip("pyvista")
    from PIL import Image

    ruta = crear_vista_3d(informe_visual, datos_visual, tmp_path / "vtk.png", off_screen=True)
    assert np.asarray(Image.open(ruta)).std() > 5


def test_pyvista_escalares_fortran(datos_visual, informe_visual):
    pytest.importorskip("pyvista")
    plotter = crear_vista_3d(informe_visual, datos_visual, mapa="espesor", capa=1, off_screen=True)
    try:
        for actor in plotter.actors.values():
            mapper = getattr(actor, "mapper", None)
            if (
                mapper is not None
                and mapper.dataset is not None
                and "resultado" in mapper.dataset.point_data
            ):
                mesh = mapper.dataset
                np.testing.assert_allclose(
                    mesh.point_data["resultado"], 760 + mesh.points[:, 0] * 1000 * 0.00035
                )
    finally:
        plotter.close()


def test_corte_automatico_declara_factor_y_fijo_respeta_escala(
    datos_visual, informe_visual, tmp_path
):
    from motor.salida.visualizacion import figura_corte

    for clave in ("X", "Y"):
        datos_visual[clave] = datos_visual[clave] * 15
    datos_visual["interfaces"][..., :2] *= 15
    datos_visual["interfaces_nominales"][..., :2] *= 15
    auto = figura_corte(informe_visual, datos_visual, n=7)
    assert auto.exageracion_vertical > 1
    titulos = [a.get_title() for a in auto.axes]
    assert any(
        f"escala vertical ×{auto.exageracion_vertical:.3g}" in t and "automático" in t
        for t in titulos
    )
    real = figura_corte(informe_visual, datos_visual, n=7, exageracion=1)
    assert real.exageracion_vertical == 1
    assert any(
        "escala vertical ×1" in a.get_title() and "automático" not in a.get_title()
        for a in real.axes
    )
    with pytest.raises(ValueError):
        figura_corte(informe_visual, datos_visual, exageracion=0)
    png = crear_corte(informe_visual, datos_visual, tmp_path / "c.png")
    assert png.stat().st_size > 10_000


def test_pyvista_no_emite_aviso_de_algoritmo(datos_visual, informe_visual, tmp_path):
    pytest.importorskip("pyvista")
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ruta = crear_vista_3d(informe_visual, datos_visual, tmp_path / "v.png", off_screen=True)
    assert ruta.stat().st_size > 5_000


def _con_silueta_y_nominales(datos):
    datos["contorno_cad"] = np.array(
        [[[-9000, -6000], [9000, -6000]], [[9000, -6000], [9000, 6000]],
         [[9000, 6000], [-9000, 6000]], [[-9000, 6000], [-9000, -6000]]], float
    )
    datos["d_nominal"] = datos["d_media"] * 0 + np.array([2100.0, 760.0, 1600.0])[:, None, None]
    datos["w_nominal"] = datos["w"] * 0 + 0.3
    return datos


def test_mapa_con_silueta_tiene_dos_paneles(datos_visual, informe_visual):
    from matplotlib.collections import LineCollection

    fig = figura_mapa(informe_visual, _con_silueta_y_nominales(datos_visual))
    silueta, zona = [ax for ax in fig.axes if ax.get_label() != "<colorbar>"]
    assert any(isinstance(c, LineCollection) for c in silueta.collections)
    assert silueta.get_xlim()[1] - silueta.get_xlim()[0] > zona.get_xlim()[1] - zona.get_xlim()[0]


def test_mapa_sin_silueta_conserva_un_panel(datos_visual, informe_visual):
    fig = figura_mapa(informe_visual, datos_visual)
    assert len([ax for ax in fig.axes if ax.get_label() != "<colorbar>"]) == 1


def test_mapa_ideal_desviacion_cero_y_misma_escala(datos_visual, informe_visual):
    datos = _con_silueta_y_nominales(datos_visual)
    medido = figura_mapa(informe_visual, datos, mapa="desviacion").axes[1].collections[0]
    ideal = figura_mapa(informe_visual, datos, mapa="desviacion", ideal=True).axes[1].collections[0]
    assert np.all(np.ma.compressed(ideal.get_array()) == 0)
    assert ideal.get_clim() == medido.get_clim()


def test_mapa_ideal_espesor_usa_nominal_y_escala_comun(datos_visual, informe_visual):
    datos = _con_silueta_y_nominales(datos_visual)
    ideal = figura_mapa(informe_visual, datos, mapa="espesor", capa=1, ideal=True)
    imagen = ideal.axes[1].collections[0]
    assert np.allclose(np.ma.compressed(imagen.get_array()), 760.0)
    bajo, alto = imagen.get_clim()
    assert bajo <= 760.0 <= alto and alto >= datos["d_media"][1].max()


def test_mapa_ideal_sin_nominales_pide_reanalizar(datos_visual, informe_visual):
    with pytest.raises(ValueError, match="Vuelva a analizar"):
        figura_mapa(informe_visual, datos_visual, ideal=True)


def test_mapa_ideal_incertidumbre_no_aplica(datos_visual, informe_visual):
    datos = _con_silueta_y_nominales(datos_visual)
    with pytest.raises(ValueError, match="No aplica al vidrio perfecto"):
        figura_mapa(informe_visual, datos, mapa="incertidumbre", ideal=True)


def test_figuras_sin_estado_no_dicen_no_concluyente(datos_visual, informe_visual):
    datos = _con_silueta_y_nominales(datos_visual)
    for fig in (
        figura_mapa(informe_visual, datos, con_estado=False),
        figura_corte(informe_visual, datos, con_estado=False),
        crear_vista_3d(informe_visual, datos, usar_pyvista=False, con_estado=False),
    ):
        textos = " ".join(t.get_text() for t in fig.texts) + fig._suptitle.get_text()
        assert "no concluyente" not in textos


def test_servicio_genera_mapa_perfecto_para_la_interfaz(tmp_path, datos_visual, informe_visual, monkeypatch):
    from motor import servicio
    from motor.salida import visualizacion

    np.savez(tmp_path / "mapas.npz", **_con_silueta_y_nominales(datos_visual))
    llamadas = []
    original = visualizacion.figura_mapa

    def espia(*args, **kwargs):
        llamadas.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(visualizacion, "figura_mapa", espia)
    ruta = servicio._generar_vistas(
        tmp_path / "informe.json", informe_visual,
        {"mapa": "desviacion", "ideal": True, "para_interfaz": True}, "mapa", tmp_path / "v.png",
    )
    assert Path(ruta).is_file()
    assert llamadas[0]["ideal"] is True and llamadas[0]["con_estado"] is False


def _ejes_datos(fig):
    return [ax for ax in fig.axes if ax.get_label() != "<colorbar>"]


def test_comparacion_pone_silueta_medido_y_perfecto_con_misma_escala(datos_visual, informe_visual):
    fig = figura_comparacion(informe_visual, _con_silueta_y_nominales(datos_visual), mapa="desviacion")
    silueta, medido, perfecto = _ejes_datos(fig)
    m, p = medido.collections[0], perfecto.collections[0]
    assert m.get_clim() == p.get_clim()
    assert np.all(np.ma.compressed(p.get_array()) == 0)
    assert np.allclose(np.ma.compressed(m.get_array()), 2.0)
    assert "perfecto" in perfecto.get_title().lower() and "medido" in medido.get_title().lower()


def test_comparacion_sin_silueta_tiene_dos_paneles(datos_visual, informe_visual):
    datos = _con_silueta_y_nominales(datos_visual)
    datos.pop("contorno_cad")
    assert len(_ejes_datos(figura_comparacion(informe_visual, datos))) == 2


def test_comparacion_sin_nominales_pide_reanalizar(datos_visual, informe_visual):
    with pytest.raises(ValueError, match="Vuelva a analizar"):
        figura_comparacion(informe_visual, datos_visual)


def test_crear_comparaciones_escribe_siete_png(tmp_path, datos_visual, informe_visual):
    rutas = crear_comparaciones(informe_visual, _con_silueta_y_nominales(datos_visual), tmp_path / "comparacion")
    assert [r.name for r in rutas] == [
        "espesor_capa_1.png",
        "espesor_capa_2.png",
        "espesor_capa_3.png",
        "cuna_pvb.png",
        "desviacion_interfaz_0.png",
        "desviacion_interfaz_3.png",
        "probabilidad_capa_2.png",
    ]
    assert all(r.is_file() and r.stat().st_size > 0 for r in rutas)


def test_exportar_comparacion_crea_subcarpeta_en_manifiesto(tmp_path, datos_visual, informe_visual):
    import json

    from motor import servicio

    np.savez(tmp_path / "mapas.npz", **_con_silueta_y_nominales(datos_visual))
    (tmp_path / "informe.json").write_text(json.dumps(informe_visual), encoding="utf-8")
    destino = tmp_path / "exportacion"
    servicio._trabajar(
        "exportar",
        {"informe_path": str(tmp_path / "informe.json"), "destino": str(destino), "formatos": ["comparacion"]},
    )
    assert len(list((destino / "comparacion").glob("*.png"))) == 7
    manifiesto = json.loads((destino / "manifest.json").read_text(encoding="utf-8"))
    assert "comparacion/cuna_pvb.png" in manifiesto["archivos_sha256"]


def test_exportar_comparacion_sin_nominales_avisa_antes_de_escribir(tmp_path, datos_visual, informe_visual):
    import json

    from motor import servicio

    np.savez(tmp_path / "mapas.npz", **datos_visual)
    (tmp_path / "informe.json").write_text(json.dumps(informe_visual), encoding="utf-8")
    destino = tmp_path / "exportacion"
    with pytest.raises(Exception, match="Vuelva a analizar"):
        servicio._trabajar(
            "exportar",
            {"informe_path": str(tmp_path / "informe.json"), "destino": str(destino),
             "formatos": ["json", "comparacion"]},
        )
    assert not (destino / "informe.json").exists()


def _textos(fig):
    return " ".join(t.get_text() for t in fig.texts) + " " + fig._suptitle.get_text()


def test_titulo_lleva_nombre_y_papel_de_la_capa(datos_visual, informe_visual):
    fig = figura_mapa(informe_visual, datos_visual, mapa="espesor", capa=2)
    assert "vidrio_int · vidrio interior" in _textos(fig)


def test_titulo_de_desviacion_nombra_la_superficie(datos_visual, informe_visual):
    textos = [
        _textos(figura_mapa(informe_visual, datos_visual, mapa="desviacion", interfaz=k))
        for k in (0, 1, 3)
    ]
    assert "cara exterior (aire / vidrio exterior)" in textos[0]
    assert "vidrio exterior / PVB" in textos[1]
    assert "cara interior (vidrio interior / aire)" in textos[2]


def test_comparacion_tambien_nombra_la_capa(datos_visual, informe_visual):
    fig = figura_comparacion(informe_visual, _con_silueta_y_nominales(datos_visual), mapa="cuna")
    assert "pvb · PVB" in _textos(fig)


def test_cuadricula_de_mapas_nombra_cada_panel(tmp_path, datos_visual, informe_visual, monkeypatch):
    from motor.salida import visualizacion

    titulos = []
    original = visualizacion._figura

    def espia(tamano):
        fig = original(tamano)
        espia.fig = fig
        return fig

    monkeypatch.setattr(visualizacion, "_figura", espia)
    crear_mapas(informe_visual, datos_visual, tmp_path / "m.png")
    titulos = [ax.get_title() for ax in espia.fig.axes]
    assert any("vidrio exterior" in t for t in titulos)
    assert any("cara interior" in t for t in titulos)
