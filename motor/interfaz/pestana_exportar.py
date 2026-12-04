import json

from motor.interfaz.componentes import boton, con_info, info, seccion, zona_texto
from motor.interfaz.qt import QtWidgets as W

FORMATOS = (
    ("stl", "STL · interfaces y sólidos por capa (µm)",
     "Superficies y sólidos de cada capa para abrir en CAD. Están en µm: al importarlos en mm "
     "aplique el factor 0.001."),
    ("pdf", "PDF · informe A4 horizontal",
     "Informe para imprimir o compartir, con mapas, tolerancias y las condiciones del análisis."),
    ("json", "JSON · resultados y condiciones",
     "Todos los números del análisis en un archivo legible por otros programas."),
    ("npz", "NPZ · mapas y máscara de soporte",
     "Mapas completos (espesor, cuña, desviación, incertidumbre) para analizarlos con Python."),
    ("png", "PNG · mapas, vista 3D y corte", "Imágenes de los mapas, la vista 3D y el corte."),
    ("comparacion", "PNG · comparación con vidrio perfecto",
     "Siete figuras en la subcarpeta «comparacion»: espesor de cada capa, cuña, desviación de "
     "las caras exterior e interior y probabilidad del PVB. Cada una muestra la silueta del "
     "parabrisas, el resultado medido y el vidrio perfecto con la misma escala de color."),
)


class PestanaExportar:
    def _crear_exportar(self, disposicion):
        formatos, interior = seccion("Formatos")
        self.formatos = {}
        for clave, etiqueta, ayuda in FORMATOS:
            casilla = W.QCheckBox(etiqueta)
            casilla.setChecked(True)
            interior.addWidget(con_info(casilla, ayuda))
            self.formatos[clave] = casilla
        disposicion.addWidget(formatos)
        destino, interior = seccion("Destino")
        fila = W.QHBoxLayout()
        self.destino = W.QLineEdit()
        self.destino.setPlaceholderText("Carpeta de exportación")
        fila.addWidget(self.destino)
        boton("Elegir…", self.elegir_destino, fila)
        fila.addWidget(
            info(
                "Carpeta donde se escriben los archivos. Junto a ellos se guarda un manifiesto "
                "con la huella SHA-256 de cada uno para comprobar que no cambian."
            )
        )
        interior.addLayout(fila)
        disposicion.addWidget(destino)
        exportar = boton("Exportar selección", self.exportar, disposicion)
        exportar.setObjectName("primario")
        self.exportacion_texto = zona_texto(pista="Manifiesto de la exportación")
        disposicion.addWidget(self.exportacion_texto, 1)

    def elegir_destino(self):
        carpeta = W.QFileDialog.getExistingDirectory(
            self, "Carpeta de exportación", self.destino.text() or str(self.proyecto or ".")
        )
        if carpeta:
            self.destino.setText(carpeta)

    def exportar(self):
        if not self.resultado_actual:
            self._error("Primero analice un proyecto o abra un resultado.")
            return
        formatos = tuple(clave for clave, casilla in self.formatos.items() if casilla.isChecked())
        if not formatos:
            self._error("Seleccione al menos un formato.")
            return
        destino = self.destino.text().strip()
        if not destino:
            self.elegir_destino()
            destino = self.destino.text().strip()
        if destino:
            self._tarea(
                self._servicio().exportar_resultados,
                self._exportado,
                self.resultado_actual["informe_path"],
                destino,
                formatos=formatos,
            )

    def _exportado(self, resultado):
        if "archivos" in resultado:
            lineas = [f"Carpeta: {resultado.get('carpeta', '')}", ""]
            lineas += [f"  {archivo}" for archivo in resultado["archivos"]]
            lineas += ["", f"Manifiesto: {resultado.get('manifest', '')}"]
            self.exportacion_texto.setPlainText("\n".join(lineas))
        else:
            self.exportacion_texto.setPlainText(
                json.dumps(resultado, ensure_ascii=False, indent=2, default=str)
            )
        self._mostrar_imagen()
