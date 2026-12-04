import json
import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    import PySide6
except ImportError:
    pytest.importorskip("PyQt6", reason="GUI opcional: no hay binding Qt local")

from motor.estado import aplicar_estado
from motor.interfaz.componentes import Trabajador
from motor.interfaz.qt import QtWidgets as W
from motor.interfaz.ventana import VentanaPrincipal


@pytest.fixture(scope="module")
def app():
    return W.QApplication.instance() or W.QApplication([])


@pytest.fixture(autouse=True)
def carpeta_sintetica_temporal(tmp_path, monkeypatch):
    from motor.interfaz import carpetas

    base = tmp_path / "sinteticos"
    monkeypatch.setattr(carpetas, "BASE_SINTETICA", base)
    return base


@pytest.fixture
def ventana(app):
    ventana = VentanaPrincipal()
    ventana.show()
    app.processEvents()
    yield ventana
    if ventana.trabajador and ventana.trabajador.isRunning():
        ventana.cancelar()
        ventana.trabajador.wait(5000)
    ventana.close()
    app.processEvents()


def esperar(app, condicion, segundos=5):
    limite = time.monotonic() + segundos
    while not condicion() and time.monotonic() < limite:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert condicion(), "El flujo de la GUI no terminó dentro del límite"


def test_cinco_pestanas_titulo_temas_y_atajos(ventana, app):
    assert [ventana.tabs.tabText(i) for i in range(ventana.tabs.count())] == [
        "Proyecto",
        "Calibración",
        "Calidad",
        "Resultados",
        "Exportar",
    ]
    assert ventana.titulo.text() == "Inspector de Calidad y Geometría"
    assert ventana.windowTitle() == "Inspector de Calidad y Geometría"
    assert "QTabBar" in ventana.styleSheet() and "#ffffff" in ventana.styleSheet()
    assert not hasattr(ventana, "veredicto")
    assert ventana.minimumWidth() == 1280
    assert ventana.minimumHeight() == 800
    assert len(ventana.actions()) >= 9  # 4 atajos + Alt+1..5
    ventana.aplicar_tema(True)
    assert ventana._tema_oscuro
    assert "#edf3fb" in ventana.styleSheet()
    ventana.aplicar_tema(False)
    assert not ventana._tema_oscuro


def test_resultado_sintetico_nunca_aprueba_y_pose_visible(ventana, tmp_path):
    informe = aplicar_estado(
        {
            "estado_validacion": {
                "origen_datos": "simulado",
                "validacion_experimental_completa": False,
            },
            "registro": {"modo": "fijo", "covarianza": [[0] * 6 for _ in range(6)]},
            "calibracion": {"ng": [1.5, 1.48, 1.5], "ok": True, "banderas": []},
        }
    )
    ventana.mostrar_resultado(
        {
            "informe": informe,
            "informe_path": str(tmp_path / "informe.json"),
            "carpeta": str(tmp_path),
        }
    )
    assert "pose sintética exacta" in ventana.resumen_resultados.toPlainText()
    assert ventana.tabla_a.rowCount() == 3
    assert ventana.tabla_a.item(0, 2).text() == "no disponible"


def test_proyecto_se_guarda_y_restaura(ventana, tmp_path):
    ventana.restaurar(tmp_path)
    ventana.semilla.setValue(42)
    ventana.aplicar_tema(True)
    ventana.guardar()
    assert (tmp_path / "proyecto.vitro.json").is_file()
    estado = json.loads((tmp_path / "proyecto.vitro.json").read_text(encoding="utf-8"))["estado"]
    assert "receta" not in estado and "gemelo_resultado" not in estado
    ventana.semilla.setValue(0)
    ventana.restaurar(tmp_path)
    assert ventana.semilla.value() == 42
    assert ventana._tema_oscuro
    assert ventana._rutas["pose"].text() == ""
    assert ventana._rutas["mascara"].text() == ""


def test_proyecto_viejo_con_claves_de_gemelo_se_abre(ventana, tmp_path):
    (tmp_path / "proyecto.vitro.json").write_text(
        json.dumps(
            {"version": 1, "estado": {
                "semilla": 7,
                "receta": "{}",
                "receta_tabla": [["BK7", "(catálogo)", "", "", "2100", "2100"]],
                "w_base": 0.35,
                "w_alt": 0.4,
                "usar_json": True,
                "usar_cov_a": False,
                "gemelo_resultado": {"base": {}},
            }}
        ),
        encoding="utf-8",
    )
    ventana.restaurar(tmp_path)
    assert ventana.semilla.value() == 7


def test_errores_de_entrada_visibles_en_espanol(ventana, tmp_path):
    assert not ventana.validar()
    assert "Falta config.json" in ventana.validacion_texto.toPlainText()
    ruta = tmp_path / "mal.json"
    ruta.write_text("{}")
    ventana._rutas["config"].setText(str(ruta))
    assert not ventana.validar()
    assert ventana.validacion_texto.toPlainText()


def test_trabajador_progreso_cancelacion_y_ventana_responde(ventana, app):
    observado = []

    def trabajo(progreso=None, cancelar=None):
        for i in range(500):
            if cancelar():
                return {"cancelado": True}
            progreso(i / 500, "Calculando")
            time.sleep(0.002)
        return {"cancelado": False}

    ventana._tarea(trabajo, observado.append)
    esperar(app, lambda: ventana.barra.value() > 0)
    ventana.tabs.setCurrentIndex(4)
    assert ventana.tabs.currentIndex() == 4
    ventana.cancelar()
    esperar(app, lambda: bool(observado))
    assert observado == [{"cancelado": True}]
    esperar(app, lambda: not ventana.cancelar_btn.isEnabled())


def test_trabajador_error_con_detalle_sin_bloquear(app):
    errores = []

    def trabajo(progreso=None, cancelar=None):
        raise ValueError("Falta la clave instrumento")

    t = Trabajador(trabajo)
    t.error.connect(lambda texto, detalle: errores.append((texto, detalle)))
    t.start()
    esperar(app, lambda: bool(errores))
    t.wait()
    assert errores[0][0] == "Falta la clave instrumento"
    assert "ValueError" in errores[0][1]


def test_config_efectiva_conserva_pose_y_gradiente(ventana, tmp_path):
    cfg = {
        "mediciones": "m.npz",
        "cad": "cad.stl",
        "registro": {"modo": "fijo"},
        "capas": {"gradiente_nominal": [[0, 0], [0.35, 0], [0, 0]]},
        "calibracion": {"archivo": "a.npz"},
    }
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(cfg))
    ventana.proyecto = tmp_path
    ventana._rutas["config"].setText(str(ruta))
    ventana._cargar_config(ruta)
    destino = ventana._preparar_config()
    efectivo = json.loads(destino.read_text())
    assert efectivo["registro"] == cfg["registro"]
    assert efectivo["capas"]["gradiente_nominal"] == cfg["capas"]["gradiente_nominal"]
    assert Path(efectivo["mediciones"]).is_absolute()


def test_mascara_npz_y_rectangulo_preservan_poligonos_y_unidades(ventana, tmp_path):
    mascara = tmp_path / "soporte.npz"
    mascara.touch()
    existente = [[0, 0], [1, 0], [1, 1], [0, 1]]
    cfg = {
        "calibracion": {},
        "capas": {},
        "mascara_adquisicion": {
            "archivo": "soporte.npz",
            "excluir": [existente],
            "incluir": [existente],
        },
    }
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(cfg))
    ventana._rutas["config"].setText(str(ruta))
    ventana._cargar_config(ruta)
    assert ventana._rutas["mascara"].text() == str(mascara)
    for control, valor in zip(ventana.limites_hueco, [-2, 3, -4, 5]):
        control.setValue(valor)
    ventana.agregar_hueco()
    efectivo = ventana._config_efectiva()["mascara_adquisicion"]
    assert efectivo["archivo"] == str(mascara)
    assert efectivo["incluir"] == [existente]
    assert efectivo["excluir"][0] == existente
    assert efectivo["excluir"][1] == [[-2000, -4000], [3000, -4000], [3000, 5000], [-2000, 5000]]
    ventana.proyecto = tmp_path
    ventana.guardar()
    ventana._huecos = []
    ventana.restaurar(tmp_path)
    assert len(ventana._huecos) == 1


def test_valida_rutas_seleccionadas_aunque_original_no_exista(ventana, tmp_path):
    for nombre in ("medicion_nueva.npz", "a.npz", "cad.stl"):
        (tmp_path / nombre).touch()
    cfg = {
        "mediciones": "archivo_anterior_inexistente.npz",
        "cad": "cad.stl",
        "calibracion": {"archivo": "a.npz"},
        "instrumento": {},
        "capas": {},
        "cuna": {},
        "rango_frontal": [1, 2],
        "registro": {"modo": "fijo"},
    }
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(cfg))
    ventana._rutas["config"].setText(str(ruta))
    ventana._cargar_config(ruta)
    assert not ventana.validar()
    ventana._rutas["mediciones"].setText(str(tmp_path / "medicion_nueva.npz"))
    assert ventana.validar()
    assert not (
        tmp_path / "config_interfaz.json"
    ).exists(), "La revisión inmediata no debe escribir archivos del proyecto"


def _informe_con_validacion(**extra):
    base = {
        "registro": {"modo": "fijo", "covarianza": [[0.0] * 6 for _ in range(6)]},
        "estado_validacion": {
            "origen_datos": "simulado",
            "validacion_experimental_completa": False,
            "segunda_muestra": "compatible",
            "independencia_documentada": False,
        },
        "calibracion": {
            "ok": True,
            "banderas": [],
            "ng": [1.52, 1.48, 1.52],
            "sigma_a_um": [0.1, 0.1, 0.1],
            "u_rel_sistematica": [1e-4, 1e-4, 1e-4],
            "cov_ng": [
                [3.3e-7, -7e-10, 3.3e-7],
                [-7e-10, 3.8e-6, -7e-10],
                [3.3e-7, -7e-10, 3.3e-7],
            ],
        },
        "validacion_cruzada": {
            "ok": False,
            "z": [0.1, 4.2, -0.3],
            "error_um": [0.1, 5.0, -0.3],
            "sigma_combinada_um": [1.0, 1.2, 1.0],
        },
        "espesor": {},
        "banderas": [],
    }
    base.update(extra)
    return aplicar_estado(base)


def test_calibracion_y_calidad_con_titulos_claros(ventana, app):
    informe = _informe_con_validacion()
    ventana.mostrar_resultado(
        {"informe": informe, "informe_path": "/tmp/x/informe.json", "carpeta": "/tmp/x"}
    )
    app.processEvents()
    compat = [ventana.tabla_b.item(j, 3).text() for j in range(3)]
    assert compat == ["sí", "no", "sí"]
    assert ventana.tabla_b.columnCount() == 4
    assert "z" not in [ventana.tabla_b.horizontalHeaderItem(c).text() for c in range(4)]
    assert not hasattr(ventana, "covarianza")
    titulos = [g.title() for g in ventana.findChildren(W.QGroupBox)]
    assert "Muestra A" in titulos and "Muestra B" in titulos
    assert "Capas del vidrio laminado (exterior → interior)" in titulos


def test_cada_tipo_de_vista_usa_su_propio_archivo(ventana, tmp_path, monkeypatch):
    informe = _informe_con_validacion()
    ventana.mostrar_resultado(
        {
            "informe": informe,
            "informe_path": str(tmp_path / "informe.json"),
            "carpeta": str(tmp_path),
        }
    )
    destinos = {}
    monkeypatch.setattr(
        ventana,
        "_tarea",
        lambda funcion, callback, *a, **k: destinos.setdefault(
            ventana.tipo_vista.currentIndex(), k["destino"]
        ),
    )
    for indice in range(3):
        ventana.tipo_vista.setCurrentIndex(indice)
        ventana.actualizar_vista()
    assert len(set(destinos.values())) == 3
    assert [Path(destinos[i]).name for i in range(3)] == [
        "vista_interfaz_mapa.png",
        "vista_interfaz_3d.png",
        "vista_interfaz_corte.png",
    ]


def test_exportacion_se_muestra_como_lista_de_archivos(ventana):
    ventana._exportado({"carpeta": "/x", "archivos": ["a.stl", "b.pdf"], "manifest": "/x/m.json"})
    texto = ventana.exportacion_texto.toPlainText().splitlines()
    assert texto[0] == "Carpeta: /x"
    assert "  a.stl" in texto and "  b.pdf" in texto
    assert texto[-1] == "Manifiesto: /x/m.json"


def test_la_rueda_del_raton_no_cambia_los_selectores(ventana):
    from motor.interfaz.qt import QtCore, QtGui
    from motor.interfaz.qt import QtWidgets as W

    combo = ventana.unidad_stl
    antes = combo.currentText()
    evento = QtGui.QWheelEvent(
        QtCore.QPointF(5, 5),
        QtCore.QPointF(5, 5),
        QtCore.QPoint(0, 0),
        QtCore.QPoint(0, -120),
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
        QtCore.Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    W.QApplication.sendEvent(combo, evento)
    assert combo.currentText() == antes


def test_cad_step_lista_cuerpos_y_viaja_en_config_y_proyecto(ventana, tmp_path):
    gmsh = pytest.importorskip("gmsh")
    import re

    stp = tmp_path / "parabrisas.stp"
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.occ.addBox(0, 0, 0, 10, 10, 1)
        gmsh.model.occ.addBox(0, 0, 1, 10, 10, 1)
        gmsh.model.occ.synchronize()
        gmsh.write(str(stp))
    finally:
        gmsh.finalize()
    nombres = iter(["HUD_Innenscheibe", "HUD_Aussenscheibe"])
    stp.write_text(
        re.sub(
            r"MANIFOLD_SOLID_BREP\('[^']*'",
            lambda _: f"MANIFOLD_SOLID_BREP('{next(nombres)}'",
            stp.read_text(encoding="latin-1"),
        ),
        encoding="latin-1",
    )
    cfg = {"mediciones": "m.npz", "cad": stp.name, "registro": {"modo": "fijo"},
           "calibracion": {"archivo": "a.npz"}}
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(cfg))
    ventana.restaurar(tmp_path)
    ventana._rutas["config"].setText(str(ruta))
    ventana._cargar_config(ruta)
    elementos = [ventana.cuerpo_step.itemText(i) for i in range(ventana.cuerpo_step.count())]
    assert elementos == ["HUD_Innenscheibe", "HUD_Aussenscheibe"]
    assert ventana.cuerpo_step.currentText() == "HUD_Aussenscheibe"  # exterior preseleccionado
    assert ventana.cuerpo_step.isEnabled() and not ventana.unidad_stl.isEnabled()
    ventana.cuerpo_step.setCurrentText("HUD_Innenscheibe")
    ventana.cara_step.setCurrentIndex(ventana.cara_step.findData("-"))
    ventana.tolerancia_step.setValue(0.5)
    efectivo = json.loads(ventana._preparar_config().read_text())
    assert efectivo["cad_cuerpo"] == "HUD_Innenscheibe"
    assert (efectivo["cad_cara"], efectivo["cad_tolerancia_um"], efectivo["escala_cad"]) == ("-", 0.5, 1.0)
    ventana.guardar()
    ventana.cuerpo_step.setCurrentText("HUD_Aussenscheibe")
    ventana.cara_step.setCurrentIndex(0)
    ventana.restaurar(tmp_path)
    assert ventana.cuerpo_step.currentText() == "HUD_Innenscheibe"
    assert ventana.cara_step.currentData() == "-" and ventana.tolerancia_step.value() == 0.5


def test_aviso_largo_se_separa_y_desplaza(ventana, app):
    registro = "\n".join(f'{{"progreso": 0.{i:02d}, "mensaje": "Localizando interfaces"}}' for i in range(150))
    ventana._error("La rejilla sale del CAD.\nDetalle técnico:\n" + registro, "Traceback …")
    app.processEvents()
    caja = ventana._ultimo_error
    assert caja.texto.toPlainText() == "La rejilla sale del CAD."
    assert ventana.validacion_texto.toPlainText() == "La rejilla sale del CAD."
    assert "Localizando interfaces" in caja.detalle.toPlainText()
    assert "Traceback" in caja.detalle.toPlainText()
    assert not caja.detalle.isVisible()
    caja.ver_detalle.click()
    app.processEvents()
    assert caja.detalle.isVisible()
    assert caja.detalle.verticalScrollBar().maximum() > 0  # se desplaza en vez de crecer
    pantalla = caja.screen().availableGeometry()
    assert caja.height() <= pantalla.height()
    caja.accept()


def test_ejemplo_sobre_cad_pide_cad_primero(ventana, app):
    ventana._rutas["cad"].setText("")
    ventana.generar_ejemplo_cad()
    app.processEvents()
    assert "Seleccione primero un archivo CAD" in ventana._ultimo_error.texto.toPlainText()
    ventana._ultimo_error.accept()


def test_ejemplo_sobre_cad_relee_cuerpos_si_la_ruta_se_escribio_a_mano(ventana, tmp_path):
    gmsh = pytest.importorskip("gmsh")
    import re

    stp = tmp_path / "ensamble.stp"
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.occ.addBox(0, 0, 0, 10, 10, 1)
        gmsh.model.occ.addBox(0, 0, 1, 10, 10, 1)
        gmsh.model.occ.synchronize()
        gmsh.write(str(stp))
    finally:
        gmsh.finalize()
    nombres = iter(["HUD_Innenscheibe", "HUD_Aussenscheibe"])
    stp.write_text(
        re.sub(r"MANIFOLD_SOLID_BREP\('[^']*'", lambda _: f"MANIFOLD_SOLID_BREP('{next(nombres)}'",
               stp.read_text(encoding="latin-1")),
        encoding="latin-1",
    )
    ventana.proyecto = tmp_path
    ventana._rutas["cad"].setText(str(stp))  # sin editingFinished: la lista sigue vacía
    llamadas = []
    ventana._tarea = lambda funcion, callback, *a, **k: llamadas.append(k)
    ventana.generar_ejemplo_cad()
    assert llamadas and llamadas[0]["cuerpo"] == "HUD_Aussenscheibe"


def test_datos_de_capas_automaticos_desde_el_cad(ventana, app, tmp_path):
    gmsh = pytest.importorskip("gmsh")
    import re

    stp = tmp_path / "laminado.stp"
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        occ = gmsh.model.occ
        occ.addBox(0, 0, -2.1, 100, 50, 2.1)
        pvb = occ.addBox(0, 0, 0, 100, 50, 3)
        tapa = occ.addBox(-50, -10, 0.76, 300, 70, 10)
        occ.rotate([(3, tapa)], 0, 0, 0.76, 0, 1, 0, -0.0005)
        occ.cut([(3, pvb)], [(3, tapa)])
        interior = occ.addBox(0, 0, 0.76, 100, 50, 1.6)
        occ.rotate([(3, interior)], 0, 0, 0.76, 0, 1, 0, -0.0005)
        occ.synchronize()
        gmsh.write(str(stp))
    finally:
        gmsh.finalize()
    nombres = iter(["HUD_Aussenscheibe", "HUD_A-PVB-Folie", "HUD_Innenscheibe"])
    stp.write_text(
        re.sub(r"MANIFOLD_SOLID_BREP\('[^']*'", lambda _: f"MANIFOLD_SOLID_BREP('{next(nombres)}'",
               stp.read_text(encoding="latin-1")),
        encoding="latin-1",
    )
    cfg = {"mediciones": "m.npz", "cad": stp.name, "registro": {"modo": "fijo"},
           "calibracion": {"archivo": "a.npz"}, "cuna": {"w_nom": 0.35, "tol": 0.1},
           "capas": {"d_nom": [2000, 700, 1500], "tol_d": [10, 25, 10], "ng_prior": [1.5, 1.48, 1.5],
                     "grupos": ["vidrio", "pvb", "vidrio"]}}
    ruta = tmp_path / "config.json"
    ruta.write_text(json.dumps(cfg))
    ventana.restaurar(tmp_path)
    ventana._rutas["config"].setText(str(ruta))
    ventana._cargar_config(ruta)
    assert ventana.tolerancias.item(1, 1).text() == "700"

    ventana._fijar_origen_capas("cad")  # dispara la lectura en segundo plano
    esperar(app, lambda: ventana._capas_cad_vigentes() is not None, segundos=120)
    esperar(app, lambda: not ventana.trabajador.isRunning(), segundos=10)
    assert ventana._capas_cad_vigentes() is not None
    assert float(ventana.tolerancias.item(0, 1).text()) == pytest.approx(2100, abs=0.5)
    assert float(ventana.tolerancias.item(2, 1).text()) == pytest.approx(1600, abs=0.5)
    assert not ventana.tolerancias.item(1, 1).flags() & ventana.tolerancias.item(1, 1).flags().ItemIsEditable
    assert ventana.cuna_nom.value() == pytest.approx(0.5, abs=0.01) and not ventana.cuna_nom.isEnabled()
    assert "HUD_A-PVB-Folie" in ventana.capas_cad_resumen.text()
    efectivo = ventana._config_efectiva()
    assert efectivo["capas_origen"] == "cad"
    assert len(efectivo["capas"]["gradiente_nominal"][1]) == 3
    assert efectivo["capas"]["tol_d"] == [10, 25, 10]  # las tolerancias siguen siendo las suyas
    assert efectivo["cuna"]["tol"] == 0.1

    ventana._fijar_origen_capas("manual")
    assert ventana.tolerancias.item(1, 1).text() == "700" and ventana.cuna_nom.isEnabled()
    assert ventana._config_efectiva()["capas"]["d_nom"] == [2000, 700, 1500]


def _stl_plano(ruta):
    from motor.geometria.cad import escribir_stl, malla_desde_grilla
    import numpy as np

    X, Y = np.meshgrid(np.linspace(0, 1000, 3), np.linspace(0, 1000, 3))
    escribir_stl(str(ruta), malla_desde_grilla(X, Y, X * 0))
    return ruta


def test_selector_de_modo_cambia_la_pila(ventana, app):
    assert ventana.modo_reales.isChecked() and ventana.pila_modo.currentIndex() == 0
    ventana.modo_sinteticos.click()
    app.processEvents()
    assert ventana.pila_modo.currentIndex() == 1
    assert not ventana.modo_reales.isChecked()
    ventana.modo_reales.click()
    assert ventana.pila_modo.currentIndex() == 0


def test_generar_sinteticos_usa_carpeta_automatica(ventana, tmp_path, carpeta_sintetica_temporal, monkeypatch):
    ventana._rutas["cad"].setText(str(_stl_plano(tmp_path / "pieza.stl")))
    monkeypatch.setattr(
        W.QFileDialog, "getExistingDirectory", lambda *a, **k: pytest.fail("no debe pedir carpeta")
    )
    llamadas = []
    ventana._tarea = lambda funcion, callback, carpeta, *a, **k: llamadas.append(Path(carpeta))
    ventana.generar_ejemplo_cad()
    ventana.generar_ejemplo_cad()
    assert len(llamadas) == 2 and llamadas[0] != llamadas[1]
    assert all(c.parent == carpeta_sintetica_temporal for c in llamadas)
    assert llamadas[0].name.startswith("pieza_")


def test_ejemplo_generado_toma_la_carpeta_como_proyecto(ventana, tmp_path, monkeypatch):
    carpeta = tmp_path / "pieza_2026"
    carpeta.mkdir()
    (carpeta / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(ventana, "_cargar_config", lambda ruta: None)
    monkeypatch.setattr(ventana, "validar", lambda: True)
    ventana._ejemplo_generado({"config_path": str(carpeta / "config.json"), "semilla": 5})
    assert ventana.proyecto == carpeta.resolve()
    assert str(carpeta) in ventana.carpeta_sintetica_label.text()


def test_carpeta_de_datos_sin_config_avisa(ventana, tmp_path, monkeypatch):
    vacia = tmp_path / "vacia"
    vacia.mkdir()
    monkeypatch.setattr(W.QFileDialog, "getExistingDirectory", lambda *a, **k: str(vacia))
    ventana.seleccionar_carpeta_datos()
    assert "no tiene config.json" in ventana.validacion_texto.toPlainText()
    assert ventana._rutas["mediciones"].text() == ""


def test_carpeta_de_datos_con_config_llena_los_campos(ventana, tmp_path, monkeypatch):
    datos = tmp_path / "medicion"
    datos.mkdir()
    (datos / "config.json").write_text(
        json.dumps({"mediciones": "m.npz", "calibracion": {"archivo": "a.npz", "validacion": "b.npz"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(W.QFileDialog, "getExistingDirectory", lambda *a, **k: str(datos))
    ventana.seleccionar_carpeta_datos()
    assert ventana.proyecto == datos.resolve()
    assert ventana._rutas["mediciones"].text() == str((datos / "m.npz").resolve())
    assert ventana._rutas["validacion"].text() == str((datos / "b.npz").resolve())


def test_proyecto_sin_botones_viejos(ventana):
    textos = {b.text() for b in ventana.findChildren(W.QPushButton)}
    assert "Generar ejemplo" not in textos and "Abrir carpeta…" not in textos
    assert "Seleccionar carpeta de datos…" in textos and "Generar datos sintéticos" in textos
    assert ventana.analizar_btn.objectName() == "primario"
    assert not ventana.avanzadas_btn.isChecked()
    assert not ventana.avanzadas_contenido.isVisibleTo(ventana.avanzadas)
    ventana.avanzadas_btn.click()
    assert ventana.avanzadas_contenido.isVisibleTo(ventana.avanzadas)
    assert ventana.avanzadas_contenido.isEnabled()


def _con_resultado(ventana, tmp_path, monkeypatch):
    ventana.mostrar_resultado(
        {
            "informe": _informe_con_validacion(),
            "informe_path": str(tmp_path / "informe.json"),
            "carpeta": str(tmp_path),
        }
    )
    llamadas = []
    monkeypatch.setattr(ventana, "_tarea", lambda funcion, callback, *a, **k: llamadas.append(k))
    return llamadas


def test_vidrio_perfecto_regenera_con_ideal(ventana, tmp_path, monkeypatch):
    llamadas = _con_resultado(ventana, tmp_path, monkeypatch)
    assert ventana.vista_medido.isChecked()
    ventana.vista_perfecto.click()
    assert llamadas and llamadas[-1]["ideal"] is True and llamadas[-1]["tipo"] == "mapa"
    assert llamadas[-1]["para_interfaz"] is True
    ventana.vista_medido.click()
    assert llamadas[-1]["ideal"] is False


def test_cambiar_mapa_o_capa_regenera_la_figura(ventana, tmp_path, monkeypatch):
    llamadas = _con_resultado(ventana, tmp_path, monkeypatch)
    ventana.mapa_selector.setCurrentIndex(1)
    ventana.capa_selector.setCurrentIndex(2)
    assert [k["mapa"] for k in llamadas[-2:]] == ["desviacion", "desviacion"]
    assert llamadas[-1]["capa"] == 2


def test_modo_perfecto_solo_en_mapas_2d(ventana, tmp_path, monkeypatch):
    _con_resultado(ventana, tmp_path, monkeypatch)
    ventana.tipo_vista.setCurrentIndex(1)
    assert not ventana.vista_perfecto.isEnabled()
    ventana.tipo_vista.setCurrentIndex(0)
    assert ventana.vista_perfecto.isEnabled()


def test_reanalizar_mismo_proyecto_no_muestra_imagen_vieja(ventana, tmp_path, monkeypatch):
    llamadas = _con_resultado(ventana, tmp_path, monkeypatch)
    (tmp_path / "mapas.npz").write_bytes(b"")
    vieja = tmp_path / "vista_interfaz_mapa.png"
    vieja.write_bytes(b"")
    ventana._imagenes_vista[0] = vieja
    ventana.mostrar_resultado(
        {"informe": _informe_con_validacion(), "informe_path": str(tmp_path / "informe.json"),
         "carpeta": str(tmp_path)}
    )
    assert llamadas and llamadas[-1]["tipo"] == "mapa"


def test_cada_pestana_tiene_ayudas(ventana):
    for indice in range(ventana.tabs.count()):
        ayudas = ventana.tabs.widget(indice).findChildren(W.QLabel, "info")
        nombre = ventana.tabs.tabText(indice)
        assert len(ayudas) >= 2, nombre
        assert all(a.toolTip().strip() for a in ayudas), nombre


def test_exportar_ofrece_comparacion_con_vidrio_perfecto(ventana):
    casilla = ventana.formatos["comparacion"]
    assert casilla.isChecked() and "vidrio perfecto" in casilla.text()



def _visible(ventana, control):
    return control.isVisibleTo(ventana.tabs.widget(ventana._indice("Resultados")))


def test_controles_visibles_segun_vista_y_mapa(ventana, tmp_path, monkeypatch):
    _con_resultado(ventana, tmp_path, monkeypatch)
    ventana.tipo_vista.setCurrentIndex(0)
    ventana.mapa_selector.setCurrentIndex(0)  # espesor
    assert _visible(ventana, ventana.capa_selector)
    assert not _visible(ventana, ventana.interfaz_selector)
    assert not _visible(ventana, ventana.exageracion)
    assert not _visible(ventana, ventana.explotada)
    assert not _visible(ventana, ventana.corte_inicio)
    ventana.mapa_selector.setCurrentIndex(1)  # desviación
    assert _visible(ventana, ventana.interfaz_selector)
    assert not _visible(ventana, ventana.capa_selector)
    ventana.mapa_selector.setCurrentIndex(2)  # cuña
    assert not _visible(ventana, ventana.capa_selector)
    assert not _visible(ventana, ventana.interfaz_selector)
    ventana.tipo_vista.setCurrentIndex(1)  # 3D
    assert _visible(ventana, ventana.exageracion) and _visible(ventana, ventana.explotada)
    assert not _visible(ventana, ventana.corte_inicio)
    ventana.tipo_vista.setCurrentIndex(2)  # corte
    assert _visible(ventana, ventana.corte_inicio) and _visible(ventana, ventana.corte_fin)
    assert _visible(ventana, ventana.exageracion)
    assert not _visible(ventana, ventana.explotada)
    assert not _visible(ventana, ventana.mapa_selector)
    textos = {b.text() for b in ventana.findChildren(W.QPushButton)}
    assert "Actualizar" not in textos


def test_cambiar_escala_o_corte_regenera_sin_boton(ventana, app, tmp_path, monkeypatch):
    llamadas = _con_resultado(ventana, tmp_path, monkeypatch)
    ventana.tipo_vista.setCurrentIndex(1)
    antes = len(llamadas)
    ventana.exageracion.setValue(200)
    esperar(app, lambda: len(llamadas) > antes)
    assert llamadas[-1]["tipo"] == "3d" and llamadas[-1]["exageracion"] == 200
    ventana.tipo_vista.setCurrentIndex(2)
    antes = len(llamadas)
    ventana.corte_inicio.setText("400,380")
    ventana.corte_inicio.editingFinished.emit()
    esperar(app, lambda: len(llamadas) > antes)
    assert llamadas[-1]["tipo"] == "corte" and llamadas[-1]["inicio"] == [400000.0, 380000.0]


def test_selectores_de_capa_e_interfaz_muestran_nombres(ventana, tmp_path, monkeypatch):
    informe = _informe_con_validacion(
        espesor={"HUD_Aussen": {}, "HUD_PVB": {}, "HUD_Innen": {}},
        cuna_pvb_mrad={"indice_capa": 1},
    )
    ventana.mostrar_resultado(
        {"informe": informe, "informe_path": str(tmp_path / "informe.json"), "carpeta": str(tmp_path)}
    )
    capas = [ventana.capa_selector.itemText(i) for i in range(ventana.capa_selector.count())]
    assert capas == [
        "1 · HUD_Aussen (vidrio exterior)",
        "2 · HUD_PVB (PVB)",
        "3 · HUD_Innen (vidrio interior)",
    ]
    interfaces = [ventana.interfaz_selector.itemText(i) for i in range(ventana.interfaz_selector.count())]
    assert interfaces[0] == "0 · cara exterior (aire / vidrio exterior)"
    assert interfaces[3] == "3 · cara interior (vidrio interior / aire)"
    assert ventana.capa_selector.currentIndex() == 1


def test_cuerpo_del_step_en_opciones_avanzadas(ventana):
    assert ventana.avanzadas.isAncestorOf(ventana.cuerpo_step)
    assert ventana.avanzadas.isAncestorOf(ventana.cara_step)
    etiquetas = {e.text() for e in ventana.avanzadas.findChildren(W.QLabel)}
    assert "Superficie de referencia (cuerpo del STEP .stp)" in etiquetas
    assert hasattr(ventana, "referencia_label")


class _TrabajoEnCurso:
    def isRunning(self):
        return True

    def cancelar(self):
        pass

    def wait(self, *_):
        return True


def test_analizar_durante_una_vista_queda_en_espera(ventana):
    ventana.trabajador = _TrabajoEnCurso()
    ventana.analizar()
    assert ventana._pendiente == ventana.analizar
    assert "análisis" in ventana.estado.text().lower()
    ventana.trabajador = None


def test_regenerar_vista_no_pisa_un_analisis_en_espera(ventana, tmp_path, monkeypatch):
    _con_resultado(ventana, tmp_path, monkeypatch)
    ventana.trabajador = _TrabajoEnCurso()
    ventana._pendiente = ventana.analizar
    ventana._regenerar_mapa()
    assert ventana._pendiente == ventana.analizar
    ventana.trabajador = None


def test_terminar_de_leer_capas_no_borra_un_analisis_en_espera(ventana, monkeypatch):
    monkeypatch.setattr(ventana, "_capas_cad_vigentes", lambda: {"info": {}})
    monkeypatch.setattr(ventana, "_llenar_capas_desde_cad", lambda: None)
    monkeypatch.setattr(ventana, "validar", lambda: True)
    ventana._pendiente = ventana.analizar
    ventana._despues_capas = None
    ventana._capas_cad_listas({})
    assert ventana._pendiente == ventana.analizar
