import traceback
from pathlib import Path

from motor.estado import condicion_pose
from motor.interfaz.componentes import (
    Imagen,
    Selector,
    boton,
    info,
    numero,
    texto,
    zona_texto,
)
from motor.interfaz.qt import QtCore as C
from motor.interfaz.qt import QtWidgets as W
from motor.salida.nombres import etiquetas_capas, etiquetas_interfaces

MAPAS_CON_CAPA = ("espesor", "incertidumbre", "probabilidad")

VISTAS = (("mapa", "mapas.png"), ("3d", "vista_3d.png"), ("corte", "corte.png"))
MAPAS = (
    ("Espesor (µm)", "espesor"),
    ("Desviación CAD (µm)", "desviacion"),
    ("Cuña (mrad)", "cuna"),
    ("Incertidumbre (µm)", "incertidumbre"),
    ("Probabilidad puntual", "probabilidad"),
)


def _coordenadas(entrada):
    cadena = entrada.text().strip()
    if not cadena:
        return None
    valores = [float(x.strip()) * 1000 for x in cadena.split(",")]
    if len(valores) != 2:
        raise ValueError("Escriba las coordenadas x,y en mm, por ejemplo -30,0.")
    return valores


class PestanaResultados:
    def _crear_resultados(self, disposicion):
        fila = W.QHBoxLayout()
        self.vista_medido = W.QPushButton("Resultado medido")
        self.vista_perfecto = W.QPushButton("Vidrio perfecto")
        self._grupo_vista = W.QButtonGroup(self)
        self._grupo_vista.setExclusive(True)
        for boton_vista, ayuda in (
            (self.vista_medido, "Lo que se reconstruyó a partir de las mediciones."),
            (
                self.vista_perfecto,
                "Cómo se vería una pieza idéntica al CAD: espesores y cuña nominales, "
                "desviación y probabilidad cero. Usa la misma escala de color que el medido.",
            ),
        ):
            boton_vista.setObjectName("modo")
            boton_vista.setCheckable(True)
            boton_vista.setToolTip(ayuda)
            self._grupo_vista.addButton(boton_vista)
            fila.addWidget(boton_vista)
        self.vista_medido.setChecked(True)
        self._grupo_vista.buttonClicked.connect(lambda _: self._regenerar_mapa())
        fila.addWidget(
            info(
                "Compare el resultado medido con el vidrio perfecto del CAD. El PVB perfecto no "
                "es de un solo color porque su cuña de diseño hace variar el espesor."
            )
        )
        fila.addStretch()
        disposicion.addLayout(fila)

        fila = W.QHBoxLayout()
        self.tipo_vista = Selector()
        self.tipo_vista.addItems(["Mapas 2D", "Vista 3D", "Corte transversal"])
        self.tipo_vista.currentIndexChanged.connect(self._tipo_vista_cambiado)
        self.mapa_selector = Selector()
        for etiqueta, clave in MAPAS:
            self.mapa_selector.addItem(etiqueta, clave)
        self.capa_selector = Selector()
        self.interfaz_selector = Selector()
        self._rellenar_selectores({}, 3)
        self.mapa_selector.currentIndexChanged.connect(lambda _: self._mapa_cambiado())
        self.capa_selector.currentIndexChanged.connect(lambda _: self._regenerar_mapa())
        self.interfaz_selector.currentIndexChanged.connect(lambda _: self._regenerar_mapa())
        self.exageracion = numero(1, 1, 1000, 2)
        self.exageracion.valueChanged.connect(lambda _: self._temporizador_vista.start())
        self.explotada = W.QCheckBox("Separar capas")
        self.explotada.toggled.connect(lambda _: self._regenerar_mapa())
        self.corte_inicio = W.QLineEdit()
        self.corte_inicio.setPlaceholderText("x,y inicial (mm); vacío = centro")
        self.corte_fin = W.QLineEdit()
        self.corte_fin.setPlaceholderText("x,y final (mm)")
        for entrada in (self.corte_inicio, self.corte_fin):
            entrada.editingFinished.connect(self._regenerar_mapa)
        self._temporizador_vista = C.QTimer(self)
        self._temporizador_vista.setSingleShot(True)
        self._temporizador_vista.setInterval(350)
        self._temporizador_vista.timeout.connect(self._regenerar_mapa)

        self._grupos_control = {}
        for clave, etiqueta, controles, ayuda in (
            ("vista", "Vista", (self.tipo_vista,),
             "Mapas 2D: el valor sobre la planta del parabrisas, con un acercamiento de la "
             "zona medida. Vista 3D: las capas reconstruidas. Corte: perfil a lo largo de una "
             "línea."),
            ("mapa", "Mapa", (self.mapa_selector,),
             "Magnitud que se colorea: espesor, desviación respecto del CAD, cuña del PVB, "
             "incertidumbre o probabilidad de estar fuera de tolerancia."),
            ("capa", "Capa", (self.capa_selector,),
             "Capa que se muestra en espesor, incertidumbre y probabilidad."),
            ("interfaz", "Superficie", (self.interfaz_selector,),
             "Superficie que se compara con el CAD en el mapa de desviación: la cara exterior, "
             "las dos uniones vidrio/PVB o la cara interior."),
            ("escala", "Escala vertical ×", (self.exageracion,),
             "Exagera las diferencias respecto al CAD para poder verlas: son de pocos µm y el "
             "vidrio mide milímetros. Con ×1 todo se ve igual al CAD; pruebe ×100 o ×200."),
            ("separar", "", (self.explotada,),
             "Aleja las capas entre sí en la vista 3D para verlas por separado. Es solo un "
             "efecto visual."),
            ("corte", "Línea de corte", (self.corte_inicio, self.corte_fin),
             "Puntos inicial y final del corte, en mm del marco CAD, como x,y (p. ej. 400,380). "
             "Vacío: corta por el centro de la zona medida, de izquierda a derecha."),
        ):
            grupo = W.QWidget()
            interior = W.QHBoxLayout(grupo)
            interior.setContentsMargins(0, 0, 8, 0)
            if etiqueta:
                interior.addWidget(W.QLabel(etiqueta))
            interior.addWidget(info(ayuda))
            for control in controles:
                interior.addWidget(control, 1 if clave == "corte" else 0)
            self._grupos_control[clave] = grupo
            fila.addWidget(grupo, 2 if clave == "corte" else 0)
        fila.addStretch()
        boton("Abrir 3D interactiva", self.abrir_3d, fila)
        boton("Guardar PNG…", self.guardar_captura, fila)
        disposicion.addLayout(fila)
        self._actualizar_controles()

        self.imagen = Imagen()
        disposicion.addWidget(self.imagen, 1)
        self.resumen_resultados = zona_texto(altura=130, pista="Espesores, cuña y condiciones")
        disposicion.addWidget(self.resumen_resultados)

    def _mostrar_resumen(self, informe):
        self._rellenar_selectores(informe, max(1, len(informe.get("espesor") or {}) or 3))
        lineas = ["Espesor · media ± σ aleatoria ± σ sistemática (µm)"]
        for nombre, valores in informe.get("espesor", {}).items():
            lineas.append(
                f"{nombre}: {texto(valores.get('media_um'))} ± "
                f"{texto(valores.get('sigma_aleatoria_um'))} ± "
                f"{texto(valores.get('sigma_sistematica_um'))}"
            )
        cuna = informe.get("cuna_pvb_mrad", {})
        lineas.append(
            f"Cuña PVB firmada: {texto(cuna.get('media'))} ± {texto(cuna.get('sigma_media'))} mrad"
        )
        lineas += ["", "Pose: " + condicion_pose(informe)]
        self.resumen_resultados.setPlainText("\n".join(lineas))

    def _rellenar_selectores(self, informe, n):
        """Capas y superficies con su nombre del CAD; conserva la elección actual."""
        for selector, etiquetas, defecto in (
            (self.capa_selector, etiquetas_capas(informe, n), min(1, n - 1)),
            (self.interfaz_selector, etiquetas_interfaces(informe, n), min(1, n)),
        ):
            anterior = selector.currentIndex()
            selector.blockSignals(True)
            selector.clear()
            for indice, etiqueta in enumerate(etiquetas):
                selector.addItem(etiqueta, indice)
            selector.setCurrentIndex(anterior if 0 <= anterior < len(etiquetas) else defecto)
            selector.blockSignals(False)

    def _actualizar_controles(self):
        """Muestra solo los controles que afectan a la vista y al mapa elegidos."""
        vista = self.tipo_vista.currentIndex()
        mapa = self.mapa_selector.currentData()
        visibles = {
            "vista": True,
            "mapa": vista in (0, 1),
            "capa": vista in (0, 1) and mapa in MAPAS_CON_CAPA,
            "interfaz": vista in (0, 1) and mapa == "desviacion",
            "escala": vista in (1, 2),
            "separar": vista == 1,
            "corte": vista == 2,
        }
        for clave, grupo in self._grupos_control.items():
            grupo.setVisible(visibles[clave])
        for boton_vista in (self.vista_medido, self.vista_perfecto):
            boton_vista.setEnabled(vista == 0)

    def _tipo_vista_cambiado(self, *_):
        self._actualizar_controles()
        self._mostrar_imagen()

    def _mapa_cambiado(self):
        self._actualizar_controles()
        self._regenerar_mapa()

    def _regenerar_mapa(self):
        """Vuelve a dibujar la vista actual al cambiar cualquiera de sus controles."""
        if not self.resultado_actual:
            return
        if self.trabajador and self.trabajador.isRunning():
            if self._pendiente is None:  # nunca pisar un análisis en espera
                self._pendiente = self.actualizar_vista
        else:
            self.actualizar_vista()

    def _mostrar_imagen(self, *_):
        if not self.resultado_actual:
            return
        indice = self.tipo_vista.currentIndex()
        ruta = self._imagenes_vista.get(indice)
        if ruta is not None and ruta.exists():
            self.imagen.cargar(ruta)
            return
        carpeta = Path(self.resultado_actual["informe_path"]).parent
        if (carpeta / "mapas.npz").is_file():
            self.imagen.vaciar("Generando la vista…")
            self._regenerar_mapa()
        else:
            self.imagen.vaciar("No hay mapas para este resultado. Vuelva a analizar el proyecto.")

    def actualizar_vista(self):
        if not self.resultado_actual:
            self._error("Primero analice un proyecto o abra un resultado.")
            return
        try:
            tipo = VISTAS[self.tipo_vista.currentIndex()][0]
            carpeta = Path(self.resultado_actual["informe_path"]).parent
            self._tarea(
                self._servicio().generar_visualizacion,
                self._vista_generada,
                self.resultado_actual["informe_path"],
                tipo=tipo,
                destino=str(carpeta / f"vista_interfaz_{tipo}.png"),
                mapa=self.mapa_selector.currentData(),
                capa=self.capa_selector.currentData(),
                interfaz=self.interfaz_selector.currentData(),
                inicio=_coordenadas(self.corte_inicio),
                fin=_coordenadas(self.corte_fin),
                exageracion=self.exageracion.value(),
                explotada=self.explotada.isChecked(),
                ideal=self.vista_perfecto.isChecked(),
                para_interfaz=True,
            )
        except Exception as exc:
            self._error(str(exc), traceback.format_exc())

    def _vista_generada(self, resultado):
        ruta = Path(resultado["imagen_path"])
        self._imagenes_vista[self.tipo_vista.currentIndex()] = ruta
        self.imagen.cargar(ruta)

    def guardar_captura(self):
        if not self.imagen.original:
            self._error("Primero genere una visualización.")
            return
        ruta, _ = W.QFileDialog.getSaveFileName(self, "Guardar figura", "mapa.png", "PNG (*.png)")
        if ruta:
            self.imagen.original.save(ruta)

    def abrir_3d(self):
        if not self.resultado_actual:
            self._error("Primero analice un proyecto o abra un resultado.")
            return
        try:
            self._servicio().abrir_vista_3d(
                self.resultado_actual["informe_path"],
                mapa=self.mapa_selector.currentData(),
                capa=self.capa_selector.currentData(),
                interfaz=self.interfaz_selector.currentData(),
                exageracion=self.exageracion.value(),
                explotada=self.explotada.isChecked(),
            )
            self.estado.setText("Abriendo vista 3D")
        except Exception as exc:
            self._error(str(exc), traceback.format_exc())
