from motor.interfaz.componentes import agregar_fila, info, seccion, tabla


def _ayuda(texto, detalle):
    """Línea de explicación breve con un ícono que amplía el significado de cada columna."""
    from motor.interfaz.qt import QtWidgets as W

    contenedor = W.QWidget()
    fila = W.QHBoxLayout(contenedor)
    fila.setContentsMargins(0, 0, 0, 0)
    etiqueta = W.QLabel(texto)
    etiqueta.setObjectName("nota")
    etiqueta.setWordWrap(True)
    fila.addWidget(etiqueta, 1)
    fila.addWidget(info(detalle))
    return contenedor


class PestanaCalibracion:
    def _crear_calibracion(self, disposicion):
        muestra_a, interior = seccion("Muestra A")
        interior.addWidget(
            _ayuda(
                "Muestra de espesor conocido. Con ella se calibra el índice de grupo de cada "
                "capa, que convierte el camino óptico medido en espesor.",
                "Capa: 1 = vidrio exterior, 2 = PVB, 3 = vidrio interior.\n"
                "n de grupo: índice de grupo calibrado.\n"
                "Repetibilidad σa: dispersión de mediciones repetidas (µm).\n"
                "σ relativa sistemática: incertidumbre relativa del índice calibrado.",
            )
        )
        self.tabla_a = tabla(
            ["Capa", "n de grupo", "Repetibilidad σa (µm)", "σ relativa sistemática"]
        )
        self.tabla_a.setMaximumHeight(150)
        interior.addWidget(self.tabla_a)
        disposicion.addWidget(muestra_a)

        muestra_b, interior = seccion("Muestra B")
        interior.addWidget(
            _ayuda(
                "Segunda muestra independiente. Se mide con la calibración de la muestra A, "
                "sin reajustarla, para comprobar que esa calibración es válida.",
                "Error: diferencia entre el espesor medido y el conocido (µm).\n"
                "σ combinada: incertidumbre esperada de esa diferencia (µm).\n"
                "Compatible: «sí» si el error es menor que 3 σ combinadas.",
            )
        )
        self.tabla_b = tabla(["Capa", "Error (µm)", "σ combinada (µm)", "Compatible"])
        self.tabla_b.setMaximumHeight(150)
        interior.addWidget(self.tabla_b)
        disposicion.addWidget(muestra_b)
        disposicion.addStretch()

    def _mostrar_calibracion(self, informe):
        calibracion = informe.get("calibracion", {})
        ng = calibracion.get("ng", [])
        sigma = calibracion.get("sigma_a_um", [])
        sistematica = calibracion.get("u_rel_sistematica", [])
        self.tabla_a.setRowCount(0)
        for j, valor in enumerate(ng):
            agregar_fila(
                self.tabla_a,
                [
                    j + 1,
                    valor,
                    sigma[j] if j < len(sigma) else None,
                    sistematica[j] if j < len(sistematica) else None,
                ],
            )

        validacion = informe.get("validacion", informe.get("validacion_cruzada", {}))
        self.tabla_b.setRowCount(0)
        if not isinstance(validacion, dict):
            return
        errores = validacion.get(
            "error_um", validacion.get("errores_um", validacion.get("error", []))
        )
        if not isinstance(errores, list):
            return
        combinada = validacion.get("sigma_combinada_um", validacion.get("sigma_combinada", []))
        z = validacion.get("z", [])
        compatible = validacion.get("compatible_por_capa")
        if compatible is None:
            compatible = [abs(x) < 3.0 for x in z] if isinstance(z, list) else None

        def elemento(valores, j):
            return valores[j] if isinstance(valores, list) and j < len(valores) else None

        for j, valor in enumerate(errores):
            agregar_fila(
                self.tabla_b,
                [j + 1, valor, elemento(combinada, j), elemento(compatible, j)],
            )
