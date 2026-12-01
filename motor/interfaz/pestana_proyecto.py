import json
import re
import tempfile
import traceback
from pathlib import Path

from motor import RAIZ, __version__
from motor.interfaz.componentes import (
    Entero,
    Selector,
    boton,
    numero,
    seccion,
    zona_texto,
)
from motor.geometria.step import es_step, listar_cuerpos_step
from motor.interfaz.qt import QtCore as C
from motor.interfaz.qt import QtWidgets as W

ARCHIVOS = (
    ("config", "Configuración", "JSON (*.json)"),
    ("mediciones", "Mediciones", "NPZ (*.npz)"),
    ("calibracion", "Calibración A", "NPZ (*.npz)"),
    ("validacion", "Validación B", "NPZ (*.npz)"),
    ("cad", "CAD nominal fijo", "CAD (*.stl *.stp *.step);;STL (*.stl);;STEP (*.stp *.step)"),
    ("pose", "Pose / datums", "JSON (*.json)"),
    ("mascara", "Máscara de adquisición", "NPZ (*.npz)"),
)
RECETA_EJEMPLO = RAIZ / "ejemplos" / "recetas.json"
ORIGENES_CAPAS = (
    ("manual", "Manual (config.json y pestaña Calidad)"),
    ("cad", "Automático: leer capas, espesores y cuña del CAD (STEP)"),
)
CARAS_STEP = (
    ("auto", "Automática (la que mira lejos del resto del ensamble)"),
    ("+", "Lado +"),
    ("-", "Lado −"),
)
_NOMBRE_EXTERIOR = re.compile(r"aussen|außen|exterior|outer|ext\b", re.IGNORECASE)


class PestanaProyecto:
    def _crear_proyecto(self, disposicion):
        fila = W.QHBoxLayout()
        boton("Abrir carpeta…", self.abrir_carpeta, fila)
        boton("Guardar", self.guardar, fila)
        boton("Generar ejemplo", self.generar_ejemplo, fila)
        self.ejemplo_cad_btn = boton("Ejemplo sobre el CAD", self.generar_ejemplo_cad, fila)
        self.ejemplo_cad_btn.setToolTip(
            "Simula mediciones, calibración, validación y config sobre el CAD seleccionado "
            "(STL o STEP, con su cuerpo y cara), con variaciones aleatorias moderadas. "
            "No son mediciones reales; la verdad usada queda en escenario.json y verdad.npz."
        )
        boton("Abrir resultado…", self.abrir_informe, fila)
        disposicion.addLayout(fila)
        self.carpeta_label = W.QLabel("Carpeta: sin seleccionar")
        disposicion.addWidget(self.carpeta_label)

        archivos, interior = seccion("Archivos")
        cuadricula = W.QGridLayout()
        self._rutas = {}
        for numero_fila, (clave, nombre, filtro) in enumerate(ARCHIVOS):
            entrada = W.QLineEdit()
            entrada.setPlaceholderText("Archivo local")
            entrada.editingFinished.connect(
                (lambda: (self._actualizar_cuerpos(), self.validar()))
                if clave == "cad"
                else self.validar
            )
            self._rutas[clave] = entrada
            examinar = W.QPushButton("Buscar…")
            examinar.clicked.connect(lambda _, c=clave, f=filtro: self.buscar_archivo(c, f))
            cuadricula.addWidget(W.QLabel(nombre), numero_fila, 0)
            cuadricula.addWidget(entrada, numero_fila, 1)
            cuadricula.addWidget(examinar, numero_fila, 2)
        self.unidad_stl = Selector()
        self.unidad_stl.addItems(["µm", "mm"])
        fila_cad = len(ARCHIVOS)
        cuadricula.addWidget(W.QLabel("Unidades del STL"), fila_cad, 0)
        cuadricula.addWidget(self.unidad_stl, fila_cad, 1)
        self.cuerpo_step = Selector()
        self.cuerpo_step.setToolTip(
            "Sólido del ensamble STEP que se usa como CAD nominal (p. ej. el vidrio exterior)."
        )
        self.cuerpo_step.currentIndexChanged.connect(lambda _: self.validar())
        cuadricula.addWidget(W.QLabel("Cuerpo del STEP"), fila_cad + 1, 0)
        cuadricula.addWidget(self.cuerpo_step, fila_cad + 1, 1)
        self.cara_step = Selector()
        for valor, etiqueta in CARAS_STEP:
            self.cara_step.addItem(etiqueta, valor)
        self.cara_step.setToolTip(
            "Cara principal del cuerpo que corresponde a la superficie medida. "
            "Automática elige la que no tiene otras piezas del ensamble delante."
        )
        cuadricula.addWidget(W.QLabel("Cara del cuerpo"), fila_cad + 2, 0)
        cuadricula.addWidget(self.cara_step, fila_cad + 2, 1)
        self.tolerancia_step = numero(1.0, 0.01, 100.0, 2)
        self.tolerancia_step.setSuffix(" µm")
        self.tolerancia_step.setToolTip(
            "Desviación máxima admitida entre la malla y la superficie exacta del STEP."
        )
        cuadricula.addWidget(W.QLabel("Tolerancia de triangulación"), fila_cad + 3, 0)
        cuadricula.addWidget(self.tolerancia_step, fila_cad + 3, 1)
        self.origen_capas = Selector()
        for valor, etiqueta in ORIGENES_CAPAS:
            self.origen_capas.addItem(etiqueta, valor)
        self.origen_capas.setToolTip(
            "Manual: espesores nominales, gradientes y cuña de config.json / pestaña Calidad.\n"
            "Automático: se leen del STEP (cuerpos de cada capa que cubren el de referencia); "
            "las tolerancias siguen siendo las de la pestaña Calidad."
        )
        self.origen_capas.currentIndexChanged.connect(lambda _: self._origen_capas_cambiado())
        cuadricula.addWidget(W.QLabel("Datos de capas"), fila_cad + 4, 0)
        cuadricula.addWidget(self.origen_capas, fila_cad + 4, 1)
        self.capas_cad_resumen = W.QLabel("")
        self.capas_cad_resumen.setWordWrap(True)
        self.capas_cad_resumen.setVisible(False)
        cuadricula.addWidget(self.capas_cad_resumen, fila_cad + 5, 0, 1, 3)
        self._capas_cad = None
        self._clave_capas_pedida = None
        self._despues_capas = None
        self.cuerpo_step.currentIndexChanged.connect(lambda _: self._pedir_capas_cad())
        self.cara_step.currentIndexChanged.connect(lambda _: self._pedir_capas_cad())
        self._cuerpos_cargados = None
        self._actualizar_cuerpos()
        interior.addLayout(cuadricula)
        disposicion.addWidget(archivos)

        huecos, interior = seccion("Huecos del soporte (mm, marco CAD)")
        fila = W.QHBoxLayout()
        self.limites_hueco = []
        for nombre, valor in (("xmin", -10), ("xmax", 10), ("ymin", -10), ("ymax", 10)):
            control = numero(valor)
            self.limites_hueco.append(control)
            fila.addWidget(W.QLabel(nombre))
            fila.addWidget(control)
        boton("Excluir rectángulo", self.agregar_hueco, fila)
        boton("Quitar añadidos", self.quitar_huecos, fila)
        interior.addLayout(fila)
        self.huecos_label = W.QLabel("Huecos añadidos: 0")
        interior.addWidget(self.huecos_label)
        disposicion.addWidget(huecos)

        self.validacion_texto = zona_texto(altura=110)
        self.validacion_texto.setPlainText(
            "Falta config.json. Seleccione la configuración o genere un ejemplo sintético."
        )
        disposicion.addWidget(self.validacion_texto)
        fila = W.QHBoxLayout()
        boton("Revisar archivos", self.validar, fila)
        self.analizar_btn = boton("Analizar proyecto", self.analizar, fila)
        fila.addStretch()
        self.semilla = Entero()
        self.semilla.setRange(0, 2147483647)
        fila.addWidget(W.QLabel("Semilla sintética"))
        fila.addWidget(self.semilla)
        disposicion.addLayout(fila)
        disposicion.addStretch()

    def buscar_archivo(self, clave, filtro):
        ruta, _ = W.QFileDialog.getOpenFileName(
            self, "Seleccione un archivo", str(self.proyecto or Path.cwd()), filtro
        )
        if not ruta:
            return
        self._rutas[clave].setText(ruta)
        try:
            if clave == "config":
                self._cargar_config(Path(ruta))
            if clave == "cad":
                self._actualizar_cuerpos()
            self.validar()
        except Exception as exc:
            self._error(f"No se pudo cargar el archivo: {exc}", traceback.format_exc())

    def abrir_carpeta(self):
        carpeta = W.QFileDialog.getExistingDirectory(
            self, "Carpeta del proyecto", str(self.proyecto or Path.cwd())
        )
        if carpeta:
            self.restaurar(carpeta)

    def restaurar(self, carpeta):
        self.proyecto = Path(carpeta).resolve()
        self.proyecto.mkdir(parents=True, exist_ok=True)
        self.carpeta_label.setText(f"Carpeta: {self.proyecto}")
        self.destino.setText(str(self.proyecto / "exportacion"))
        try:
            if (self.proyecto / "proyecto.vitro.json").exists():
                self._restaurar_estado(self._servicio().abrir_proyecto(self.proyecto))
            elif (self.proyecto / "config.json").exists():
                self._rutas["config"].setText(str(self.proyecto / "config.json"))
            config = self._rutas["config"].text()
            if config and Path(config).is_file():
                self._cargar_config(Path(config))
            self.validar()
        except Exception as exc:
            self._error(str(exc), traceback.format_exc())

    def _restaurar_estado(self, estado):
        if estado.get("config_path"):
            self._rutas["config"].setText(estado["config_path"])
        for clave, ruta in estado.get("rutas", {}).items():
            if clave not in self._rutas:
                continue
            if not ruta:
                self._rutas[clave].clear()
                continue
            p = Path(ruta)
            p = p if p.is_absolute() else self.proyecto / p
            opcional_vacia = clave in ("pose", "mascara") and p.is_dir()
            self._rutas[clave].setText("" if opcional_vacia else str(p))
        self.semilla.setValue(int(estado.get("semilla", 0)))
        self.aplicar_tema(bool(estado.get("tema_oscuro", False)))
        self.receta.setPlainText(estado.get("receta", self.receta.toPlainText()))
        for fila, valores in enumerate(estado.get("receta_tabla", [])):
            if fila < self.receta_tabla.rowCount():
                self.receta_tabla.cellWidget(fila, 0).setCurrentText(valores[0])
                for columna, valor in enumerate(valores[1:], 1):
                    self.receta_tabla.setItem(fila, columna, W.QTableWidgetItem(str(valor)))
                self._material_cambiado(fila, valores[0])
        self.w_base.setValue(float(estado.get("w_base", 0.35)))
        self.w_alt.setValue(float(estado.get("w_alt", 0.4)))
        self.usar_json.setChecked(bool(estado.get("usar_json", False)))
        self.usar_cov_a.setChecked(bool(estado.get("usar_cov_a", True)))
        self._huecos = estado.get("huecos_adicionales", [])
        self.huecos_label.setText(f"Huecos añadidos: {len(self._huecos)}")
        if estado.get("gemelo_resultado"):
            self._gemelo_evaluado(estado["gemelo_resultado"])
        self.unidad_stl.setCurrentText(estado.get("unidad_stl", "µm"))
        self._aplicar_step(estado)
        self._fijar_origen_capas(estado.get("capas_origen", "manual"))
        informe = estado.get("informe_path")
        if informe and Path(informe).is_file():
            self.cargar_resultado(informe)

    def _cargar_config(self, ruta):
        cfg = json.loads(ruta.read_text(encoding="utf-8"))
        if not isinstance(cfg, dict):
            raise ValueError("config.json debe contener un objeto JSON con sus claves y valores.")
        for clave in ("calibracion", "capas", "cuna"):
            if clave in cfg and not isinstance(cfg[clave], dict):
                raise ValueError(f"{clave} debe ser un objeto JSON.")
        self._config = cfg
        mascara = cfg.get("mascara_adquisicion")
        valores = {
            "mediciones": cfg.get("mediciones"),
            "calibracion": cfg.get("calibracion", {}).get("archivo"),
            "validacion": cfg.get("calibracion", {}).get("validacion"),
            "cad": cfg.get("cad"),
            "mascara": (mascara or {}).get("archivo") if isinstance(mascara, dict) else mascara,
        }
        for clave, valor in valores.items():
            if isinstance(valor, str):
                self._rutas[clave].setText(str((ruta.parent / valor).resolve()))
        self.unidad_stl.setCurrentText("mm" if cfg.get("escala_cad", 1) == 1000 else "µm")
        self._aplicar_step(cfg)
        self._llenar_capas(cfg)
        self.cuna_tol.setValue(float(cfg.get("cuna", {}).get("tol", 0.1)))
        self._recordar_capas_cad(cfg.get("capas_desde_cad"))
        if cfg.get("capas_origen") in ("manual", "cad"):
            self._fijar_origen_capas(cfg["capas_origen"])
        elif self._modo_capas_cad():
            self._llenar_capas_desde_cad()
        if not self.receta.toPlainText() and RECETA_EJEMPLO.exists():
            self.receta.setPlainText(RECETA_EJEMPLO.read_text(encoding="utf-8"))

    def validar(self):
        if not self._rutas["config"].text().strip():
            self.validacion_texto.setPlainText(
                "Falta config.json. Seleccione la configuración o genere un ejemplo sintético."
            )
            return False
        try:
            cfg = self._config_efectiva()
            with tempfile.TemporaryDirectory(prefix="vitro-revisar-") as carpeta:
                temporal = Path(carpeta) / "config.json"
                temporal.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
                observaciones = self._servicio().validar_proyecto(temporal)
            self.validacion_texto.setPlainText("Archivos válidos.")
            self.validacion_texto.setToolTip("\n".join(observaciones))
            return True
        except Exception as exc:
            self.validacion_texto.setPlainText(str(exc))
            self.validacion_texto.setToolTip("")
            return False

    def guardar(self):
        if self.proyecto is None:
            self.abrir_carpeta()
        if self.proyecto is None:
            return
        receta_tabla = [
            [self.receta_tabla.cellWidget(j, 0).currentText()]
            + [self.receta_tabla.item(j, k).text() for k in range(1, 6)]
            for j in range(self.receta_tabla.rowCount())
        ]
        estado = {
            "rutas": {clave: entrada.text() for clave, entrada in self._rutas.items()},
            "semilla": self.semilla.value(),
            "tema_oscuro": self._tema_oscuro,
            "unidad_stl": self.unidad_stl.currentText(),
            "cad_cuerpo": self.cuerpo_step.currentText() or None,
            "cad_cara": self.cara_step.currentData(),
            "cad_tolerancia_um": self.tolerancia_step.value(),
            "capas_origen": self.origen_capas.currentData(),
            "receta": self.receta.toPlainText(),
            "receta_tabla": receta_tabla,
            "w_base": self.w_base.value(),
            "w_alt": self.w_alt.value(),
            "usar_json": self.usar_json.isChecked(),
            "usar_cov_a": self.usar_cov_a.isChecked(),
            "gemelo_resultado": getattr(self, "_ultimo_gemelo", None),
            "huecos_adicionales": self._huecos,
            "informe_path": (self.resultado_actual or {}).get("informe_path"),
            "version": __version__,
        }
        try:
            ruta = self._servicio().guardar_proyecto(self.proyecto, estado)
            self.estado.setText(f"Proyecto guardado: {ruta}")
        except Exception as exc:
            self._error(str(exc), traceback.format_exc())

    def generar_ejemplo(self):
        if self.proyecto is None:
            self.abrir_carpeta()
        if self.proyecto is None:
            return
        self._tarea(
            self._servicio().generar_ejemplo,
            self._ejemplo_generado,
            str(self.proyecto / "ejemplo_sintetico"),
            semilla=self.semilla.value(),
        )

    def generar_ejemplo_cad(self):
        cad = self._ruta_cad()
        if cad is None or not cad.is_file():
            self._error("Seleccione primero un archivo CAD (STL o STEP) para generar el ejemplo.")
            return
        from motor.geometria.step import es_step

        step = es_step(cad)
        self._actualizar_cuerpos()  # la ruta pudo escribirse a mano sin perder el foco
        if step and not self.cuerpo_step.currentText():
            self._error("Elija el cuerpo del STEP sobre el que simular las mediciones.")
            return
        if self.proyecto is None:
            self.abrir_carpeta()
        if self.proyecto is None:
            return
        cuerpo = (self.cuerpo_step.currentText() or None) if step else None
        etiqueta = re.sub(r"[^A-Za-z0-9_-]+", "_", cuerpo or cad.stem).strip("_")[:40]
        import secrets

        semilla = secrets.randbelow(1_000_000)
        self._tarea(
            self._servicio().generar_ejemplo_cad,
            self._ejemplo_generado,
            str(self.proyecto / f"ejemplo_cad_{etiqueta}_{semilla}"),
            str(cad),
            cuerpo=cuerpo,
            cara=self.cara_step.currentData() if step else "auto",
            tolerancia_um=self.tolerancia_step.value(),
            escala_cad=1000.0 if (not step and self.unidad_stl.currentText() == "mm") else 1.0,
            semilla=semilla,
        )

    def _ejemplo_generado(self, resultado):
        self._rutas["config"].setText(str(resultado["config_path"]))
        self._cargar_config(Path(resultado["config_path"]))
        self.validar()
        if resultado.get("informe_path"):
            self.cargar_resultado(resultado["informe_path"])
        if resultado.get("semilla") is not None:
            self.estado.setText(
                f"Ejemplo sintético sobre el CAD creado (semilla {resultado['semilla']}); "
                "la verdad simulada está en escenario.json"
            )
        else:
            self.estado.setText("Ejemplo sintético creado")

    def agregar_hueco(self):
        xmin, xmax, ymin, ymax = [c.value() * 1000 for c in self.limites_hueco]
        if xmin >= xmax or ymin >= ymax:
            self._error("Revise los límites: xmin debe ser menor que xmax e ymin menor que ymax.")
            return
        self._huecos.append([[xmin, ymin], [xmax, ymin], [xmax, ymax], [xmin, ymax]])
        self.huecos_label.setText(f"Huecos añadidos: {len(self._huecos)}")
        self.validar()

    def quitar_huecos(self):
        self._huecos = []
        self.huecos_label.setText("Huecos añadidos: 0")
        self.validar()

    def _config_efectiva(self):
        original = Path(self._rutas["config"].text())
        cfg = json.loads(original.read_text(encoding="utf-8"))
        base = original.resolve().parent

        def absoluta(valor):
            p = Path(valor)
            return str((p if p.is_absolute() else base / p).resolve())

        for clave in ("mediciones", "cad"):
            valor = self._rutas[clave].text().strip() or cfg.get(clave)
            if isinstance(valor, str) and valor:
                cfg[clave] = absoluta(valor)
        calibracion = cfg.get("calibracion", {})
        if isinstance(calibracion, dict):
            for entrada, clave in (("calibracion", "archivo"), ("validacion", "validacion")):
                valor = self._rutas[entrada].text().strip() or calibracion.get(clave)
                if isinstance(valor, str) and valor:
                    calibracion[clave] = absoluta(valor)
            cfg["calibracion"] = calibracion
        pose = self._rutas["pose"].text().strip()
        if pose:
            if not Path(pose).is_file():
                raise ValueError(
                    "Seleccione un archivo JSON de pose / datums; una carpeta no es una pose."
                )
            objeto = json.loads(Path(pose).read_text(encoding="utf-8"))
            cfg["registro"] = objeto.get("registro", objeto)
        mascara = self._mascara_efectiva(cfg, absoluta)
        if mascara:
            cfg["mascara_adquisicion"] = mascara
        cfg["escala_cad"] = 1000.0 if self.unidad_stl.currentText() == "mm" else 1.0
        if es_step(cfg.get("cad", "")):
            cfg["escala_cad"] = 1.0  # el STEP declara sus unidades
            if self.cuerpo_step.currentText():
                cfg["cad_cuerpo"] = self.cuerpo_step.currentText()
            cfg["cad_cara"] = self.cara_step.currentData()
            cfg["cad_tolerancia_um"] = self.tolerancia_step.value()
        if self._modo_capas_cad():
            self._fusionar_capas_cad(cfg)
        else:
            cfg["capas_origen"] = "manual"
            cfg.pop("capas_desde_cad", None)
        return cfg

    # --- capas: manual o automático desde el CAD ---

    def _modo_capas_cad(self):
        return self.origen_capas.currentData() == "cad"

    def _fijar_origen_capas(self, valor):
        indice = self.origen_capas.findData(valor)
        if indice >= 0 and indice != self.origen_capas.currentIndex():
            self.origen_capas.setCurrentIndex(indice)

    def _recordar_capas_cad(self, info):
        """Reutiliza las capas ya leídas que trae la config, si son de este mismo STEP."""
        if not isinstance(info, dict) or not {"archivo", "mtime", "capas"} <= set(info):
            return
        from motor.geometria.step import config_capas_desde_cad

        try:
            vigente = Path(info["archivo"]).stat().st_mtime == info["mtime"]
        except OSError:
            return
        if vigente:
            clave = (str(Path(info["archivo"]).resolve()), info["mtime"], info.get("cuerpo_referencia"),
                     info.get("cara_pedida", "auto"))
            self._capas_cad = {"clave": clave, "info": info, "config": config_capas_desde_cad(info)}

    def _llenar_capas(self, cfg, editable=True):
        if editable:
            for fila in range(self.tolerancias.rowCount()):
                celda = self.tolerancias.item(fila, 1)
                if celda is not None:
                    celda.setFlags(celda.flags() | C.Qt.ItemFlag.ItemIsEditable)
                    celda.setToolTip("")
        capas = cfg.get("capas", {})
        tolerancias = capas.get("tol_d", [])
        for fila in range(min(3, len(capas.get("d_nom", [])))):
            celda = W.QTableWidgetItem(f"{float(capas['d_nom'][fila]):g}")
            if not editable:
                celda.setFlags(celda.flags() & ~C.Qt.ItemFlag.ItemIsEditable)
                celda.setToolTip("Leído del CAD (modo automático)")
            self.tolerancias.setItem(fila, 1, celda)
            if fila < len(tolerancias) and editable:
                self.tolerancias.setItem(fila, 2, W.QTableWidgetItem(str(tolerancias[fila])))
        if "w_nom" in cfg.get("cuna", {}):
            self.cuna_nom.setValue(float(cfg["cuna"]["w_nom"]))
        self.cuna_nom.setEnabled(editable)

    def _clave_capas(self):
        cad = self._ruta_cad()
        if cad is None or not cad.is_file() or not es_step(cad):
            return None
        return (str(cad.resolve()), cad.stat().st_mtime, self.cuerpo_step.currentText(),
                self.cara_step.currentData())

    def _capas_cad_vigentes(self):
        clave = self._clave_capas()
        if clave and self._capas_cad and self._capas_cad["clave"] == clave:
            return self._capas_cad
        return None

    def _origen_capas_cambiado(self):
        if self._modo_capas_cad():
            if self._capas_cad_vigentes():
                self._llenar_capas_desde_cad()
            else:
                self._pedir_capas_cad()
        else:
            self.capas_cad_resumen.setVisible(False)
            self._llenar_capas(getattr(self, "_config", None) or {})
        self.validar()

    def _pedir_capas_cad(self, despues=None):
        if not self._modo_capas_cad():
            return
        self._despues_capas = despues
        clave = self._clave_capas()
        self.capas_cad_resumen.setVisible(True)
        if clave is None:
            self.capas_cad_resumen.setText(
                "Modo automático: seleccione un CAD STEP con un cuerpo por capa "
                "(un STL solo trae una superficie)."
            )
            return
        if self._capas_cad_vigentes():
            self._llenar_capas_desde_cad()
            return
        if self.trabajador and self.trabajador.isRunning():
            self.capas_cad_resumen.setText(
                "Las capas del CAD se leerán al terminar el cálculo en curso (o al analizar)."
            )
            return
        self._clave_capas_pedida = clave
        self.capas_cad_resumen.setText("Leyendo capas del CAD… (unos 30-40 s para un STEP grande)")
        self._tarea(
            self._servicio().capas_desde_cad,
            self._capas_cad_listas,
            clave[0],
            cuerpo=clave[2] or None,
            cara=clave[3],
        )

    def _capas_cad_listas(self, resultado):
        self._capas_cad = {"clave": self._clave_capas_pedida, **resultado}
        if self._capas_cad_vigentes():
            self._llenar_capas_desde_cad()
            self.estado.setText("Capas leídas del CAD")
            self.validar()
            self._pendiente, self._despues_capas = self._despues_capas, None
        else:
            self._pedir_capas_cad(self._despues_capas)  # cambió el cuerpo mientras se leía

    def _llenar_capas_desde_cad(self):
        datos = self._capas_cad_vigentes()
        if not datos:
            return
        info = datos["info"]
        self._llenar_capas(datos["config"], editable=False)
        lineas = []
        for capa in info["capas"]:
            texto = f"{capa['cuerpo']} ({capa['grupo']}): {capa['d_nom_um']:.1f} µm en el centro"
            if capa["d_max_um"] - capa["d_min_um"] > 1:
                texto += f", de {capa['d_min_um']:.0f} a {capa['d_max_um']:.0f} µm"
            lineas.append(texto)
        if info.get("cuna"):
            lineas.append(
                f"Cuña del PVB en el CAD: {info['cuna']['w_superficie_mrad']:.3f} mrad a lo largo "
                f"del vidrio ({info['cuna']['w_nom_xy_mrad']:.3f} µm/mm en planta x,y, que es "
                "como la mide el programa)."
            )
        else:
            lineas.append("No se identificó ninguna capa de PVB por su nombre: no hay cuña nominal.")
        if len(info["capas"]) != 3:
            lineas.append(
                f"Atención: el CAD tiene {len(info['capas'])} capas; la configuración y las "
                "muestras de referencia deben tener el mismo número."
            )
        self.capas_cad_resumen.setText("Leído del CAD:\n" + "\n".join(lineas))
        self.capas_cad_resumen.setVisible(True)

    def _fusionar_capas_cad(self, cfg):
        if not es_step(cfg.get("cad", "")):
            raise ValueError(
                "El modo automático de capas necesita un CAD STEP con un cuerpo por capa; "
                "elija un STEP o cambie «Datos de capas» a Manual."
            )
        datos = self._capas_cad_vigentes()
        if datos is None:
            raise ValueError(
                "Todavía no se han leído las capas del CAD para este cuerpo. Espere a que "
                "termine la lectura (barra inferior) o cambie «Datos de capas» a Manual."
            )
        nuevas = datos["config"]
        capas = cfg.setdefault("capas", {})
        n = len(nuevas["capas"]["d_nom"])
        for clave in ("tol_d", "ng_prior"):
            if clave in capas and len(capas[clave]) != n:
                raise ValueError(
                    f"El CAD tiene {n} capas pero capas.{clave} de la configuración tiene "
                    f"{len(capas[clave])} valores; ajuste la configuración o use el modo manual."
                )
        capas.update(nuevas["capas"])
        if "cuna" in nuevas:
            cfg.setdefault("cuna", {}).update(nuevas["cuna"])
        if "direccion_cuna" in nuevas:
            cfg["direccion_cuna"] = nuevas["direccion_cuna"]
        cfg["capas_origen"] = "cad"
        cfg["capas_desde_cad"] = datos["info"]

    def _ruta_cad(self):
        texto = self._rutas["cad"].text().strip()
        return Path(texto) if texto else None

    def _actualizar_cuerpos(self):
        """Rellena «Cuerpo del STEP» con los sólidos del archivo CAD seleccionado."""
        ruta = self._ruta_cad()
        step = ruta is not None and es_step(ruta)
        self.unidad_stl.setEnabled(not step)
        for control in (self.cuerpo_step, self.cara_step, self.tolerancia_step):
            control.setEnabled(step)
        clave = (str(ruta), ruta.stat().st_mtime) if step and ruta.is_file() else None
        if clave == self._cuerpos_cargados:
            return
        anterior = self.cuerpo_step.currentText()
        self.cuerpo_step.blockSignals(True)
        self.cuerpo_step.clear()
        self._cuerpos_cargados = clave
        try:
            if clave is None:
                return
            nombres = [c.nombre for c in listar_cuerpos_step(ruta)]
            self.cuerpo_step.addItems(nombres)
            if anterior in nombres:
                self.cuerpo_step.setCurrentText(anterior)
            else:
                exterior = [n for n in nombres if _NOMBRE_EXTERIOR.search(n)]
                self.cuerpo_step.setCurrentText(exterior[0] if exterior else nombres[0])
        except Exception as exc:
            self._cuerpos_cargados = None
            self._error(f"No se pudieron leer los cuerpos del STEP: {exc}", traceback.format_exc())
        finally:
            self.cuerpo_step.blockSignals(False)

    def _aplicar_step(self, origen):
        self._actualizar_cuerpos()
        cuerpo = origen.get("cad_cuerpo")
        if cuerpo and self.cuerpo_step.findText(cuerpo) >= 0:
            self.cuerpo_step.setCurrentText(cuerpo)
        indice = self.cara_step.findData(origen.get("cad_cara"))
        if indice >= 0:
            self.cara_step.setCurrentIndex(indice)
        tolerancia = origen.get("cad_tolerancia_um")
        if isinstance(tolerancia, (int, float)) and tolerancia > 0:
            self.tolerancia_step.setValue(float(tolerancia))

    def _mascara_efectiva(self, cfg, absoluta):
        mascara = cfg.get("mascara_adquisicion") or {}
        if isinstance(mascara, str):
            mascara = {"archivo": mascara}
        if not isinstance(mascara, dict):
            raise ValueError("mascara_adquisicion debe contener archivo NPZ, incluir y/o excluir.")
        archivo = self._rutas["mascara"].text().strip() or mascara.get("archivo")
        if archivo:
            mascara["archivo"] = absoluta(archivo)
        if self._huecos:
            exclusiones = mascara.setdefault("excluir", [])
            exclusiones.extend(p for p in self._huecos if p not in exclusiones)
        return mascara

    def _preparar_config(self):
        cfg = self._config_efectiva()
        carpeta = self.proyecto or Path(self._rutas["config"].text()).parent
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / "config_interfaz.json"
        ruta.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        return ruta

    def analizar(self):
        self._actualizar_cuerpos()
        if self._modo_capas_cad() and self._clave_capas() and not self._capas_cad_vigentes():
            self._pedir_capas_cad(despues=self.analizar)
            return
        if not self.validar():
            return
        try:
            ruta = self._preparar_config()
            self._tarea(
                self._servicio().analizar_proyecto,
                self._analizado,
                str(ruta),
                salida=str((self.proyecto or ruta.parent) / "resultados"),
            )
        except Exception as exc:
            self._error(str(exc), traceback.format_exc())

    def _analizado(self, resultado):
        self.mostrar_resultado(resultado)
        self.tabs.setCurrentIndex(2)
        if self.proyecto:
            self.guardar()

    def abrir_informe(self):
        ruta, _ = W.QFileDialog.getOpenFileName(
            self, "Abrir resultado", str(self.proyecto or Path.cwd()), "JSON (*.json)"
        )
        if not ruta:
            return
        try:
            self.cargar_resultado(ruta)
        except Exception as exc:
            self._error(str(exc), traceback.format_exc())

    def cargar_resultado(self, ruta):
        self.mostrar_resultado(self._servicio().cargar_resultado(ruta))
