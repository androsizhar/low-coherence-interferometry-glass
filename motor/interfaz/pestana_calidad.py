import json
import traceback

from motor.estado import condicion_pose
from motor.interfaz.componentes import (
    agregar_fila,
    boton,
    info,
    numero,
    seccion,
    tabla,
    texto,
    zona_texto,
)
from motor.interfaz.qt import QtWidgets as W


def _nota(texto_nota, detalle):
    fila = W.QHBoxLayout()
    etiqueta = W.QLabel(texto_nota)
    etiqueta.setObjectName("nota")
    etiqueta.setWordWrap(True)
    fila.addWidget(etiqueta, 1)
    fila.addWidget(info(detalle))
    return fila


def _porcentaje(fraccion):
    return texto(fraccion * 100 if fraccion is not None else None)


class PestanaCalidad:
    def _crear_calidad(self, disposicion):
        capas, interior = seccion("Capas del vidrio laminado (exterior → interior)")
        interior.addLayout(
            _nota(
                "Una fila por capa, en el orden en que la luz las atraviesa: vidrio exterior, "
                "lámina de PVB y vidrio interior.",
                "Espesor nominal: espesor de diseño de la capa (µm). En modo automático se lee "
                "del CAD y no se edita aquí.\nTolerancia ±: desviación admitida respecto del "
                "nominal (µm). Un punto está fuera si la probabilidad de exceder la tolerancia "
                "supera el 5 %.",
            )
        )
        self.tolerancias = tabla(
            ["Capa", "Espesor nominal (µm)", "Tolerancia ± (µm)"], editable=True
        )
        for nombre in ("Vidrio exterior", "PVB", "Vidrio interior"):
            agregar_fila(self.tolerancias, [nombre, "", ""])
        self.tolerancias.setMaximumHeight(150)
        interior.addWidget(self.tolerancias)
        disposicion.addWidget(capas)

        cuna, interior = seccion("Cuña del PVB")
        interior.addLayout(
            _nota(
                "Variación de espesor del PVB a lo ancho del vidrio, que evita la imagen doble "
                "del HUD.",
                "Cuña nominal: pendiente de diseño, con signo (mrad). Tolerancia ±: variación "
                "admitida (mrad).",
            )
        )
        formulario = W.QFormLayout()
        self.cuna_nom = numero(0.0, -1000, 1000, 5)
        self.cuna_tol = numero(0.1, 0, 1000, 5)
        for control in (self.cuna_nom, self.cuna_tol):
            control.setMaximumWidth(180)
        formulario.addRow("Cuña nominal firmada (mrad)", self.cuna_nom)
        formulario.addRow("Tolerancia de cuña ± (mrad)", self.cuna_tol)
        interior.addLayout(formulario)
        disposicion.addWidget(cuna)

        fila = W.QHBoxLayout()
        aplicar = boton("Aplicar y volver a analizar", self.aplicar_tolerancias, fila)
        aplicar.setObjectName("primario")
        fila.addWidget(
            info("Guarda estas tolerancias en la configuración del proyecto y repite el análisis.")
        )
        fila.addStretch()
        disposicion.addLayout(fila)

        resumen, interior = seccion("Resumen de tolerancias")
        interior.addLayout(
            _nota(
                "Qué parte de la zona medida queda fuera de tolerancia.",
                "Capas y cuña: porcentaje de puntos de la rejilla cuya probabilidad de estar "
                "fuera de tolerancia supera el 5 %.\n"
                "interfaz_0 a interfaz_3 (superficie exterior → interior): probabilidad media "
                "de que la superficie se aleje del CAD más que su tolerancia. Valores "
                "diminutos (p. ej. 1e-20) significan prácticamente cero.\n"
                "Pose: cómo se colocó la pieza respecto del CAD; con covarianza 0 es un caso "
                "ideal que no incluye el error de montaje real.",
            )
        )
        self.calidad_resumen = zona_texto(pista="Fracción de nodos fuera de tolerancia")
        interior.addWidget(self.calidad_resumen)
        disposicion.addWidget(resumen, 1)

    def _mostrar_calidad(self, informe):
        lineas = []
        for nombre, valores in informe.get("espesor", {}).items():
            fraccion = valores.get("fraccion_zona_fuera_de_tolerancia")
            lineas.append(f"{nombre}: {_porcentaje(fraccion)} % de nodos fuera de tolerancia")
        cuna = informe.get("cuna_pvb_mrad", {})
        lineas.append(
            "Cuña PVB: "
            f"{_porcentaje(cuna.get('fraccion_zona_fuera_de_tolerancia'))} % de nodos fuera de tolerancia"
        )
        for nombre, valores in informe.get("desviacion_vs_cad_um", {}).items():
            lineas.append(
                f"{nombre}: probabilidad puntual media = {texto(valores.get('P_fuera_media'))}"
            )
        lineas += ["", "Pose: " + condicion_pose(informe)]
        self.calidad_resumen.setPlainText("\n".join(lineas))

    def aplicar_tolerancias(self):
        try:
            ruta = self._preparar_config()
            cfg = json.loads(ruta.read_text(encoding="utf-8"))
            capas = cfg.setdefault("capas", {})
            capas["d_nom"] = [float(self.tolerancias.item(j, 1).text()) for j in range(3)]
            capas["tol_d"] = [float(self.tolerancias.item(j, 2).text()) for j in range(3)]
            if any(x <= 0 for x in capas["d_nom"] + capas["tol_d"]):
                raise ValueError("Escriba espesores y tolerancias positivos en µm.")
            cfg.setdefault("cuna", {}).update(
                w_nom=self.cuna_nom.value(), tol=self.cuna_tol.value()
            )
            ruta.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
            self._rutas["config"].setText(str(ruta))
            self.analizar()
        except Exception as exc:
            self._error(f"Revise las tolerancias: {exc}", traceback.format_exc())
