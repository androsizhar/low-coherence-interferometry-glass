CLARO = {
    "fondo": "#f3f6fa",
    "panel": "#ffffff",
    "texto": "#162a42",
    "borde": "#b3c1d1",
    "alterno": "#edf2f7",
    "tenue": "#5b6b7d",
}
OSCURO = {
    "fondo": "#121b2b",
    "panel": "#1c293c",
    "texto": "#edf3fb",
    "borde": "#53647a",
    "alterno": "#25344a",
    "tenue": "#a3b2c4",
}
ACENTO = "#1688b7"


def hoja_de_estilo(oscuro):
    c = OSCURO if oscuro else CLARO
    return f"""
        QMainWindow, QWidget {{
            background: {c["fondo"]}; color: {c["texto"]}; font-family: Arial; font-size: 13px;
        }}
        QLabel#titulo {{ font-size: 22px; font-weight: bold; padding: 4px 2px 8px 2px; }}
        QLabel#paso {{ font-size: 15px; font-weight: bold; }}
        QLabel#nota {{ color: {c["tenue"]}; }}
        QLabel#info {{
            color: white; background: {ACENTO}; border-radius: 8px; font-size: 11px;
            font-weight: bold; min-width: 16px; max-width: 16px; min-height: 16px; max-height: 16px;
            qproperty-alignment: AlignCenter;
        }}
        QGroupBox {{
            border: 1px solid {c["borde"]}; border-radius: 6px; margin-top: 12px; padding: 10px;
        }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
        QLineEdit, QPlainTextEdit, QTableWidget, QComboBox, QSpinBox, QDoubleSpinBox {{
            background: {c["panel"]}; color: {c["texto"]}; border: 1px solid {c["borde"]};
            border-radius: 4px; padding: 5px;
            selection-background-color: #1764a3; selection-color: white;
        }}
        QTableWidget {{ alternate-background-color: {c["alterno"]}; gridline-color: {c["borde"]}; }}
        QHeaderView::section {{
            background: {c["alterno"]}; color: {c["texto"]}; padding: 7px; border: 1px solid {c["borde"]};
        }}
        QPushButton {{
            background: {c["panel"]}; border: 1px solid {c["borde"]}; border-radius: 5px; padding: 8px 12px;
        }}
        QPushButton:hover {{ border: 1px solid {ACENTO}; }}
        QPushButton#primario {{
            background: {ACENTO}; color: white; border: 1px solid {ACENTO}; font-weight: bold;
            padding: 9px 20px;
        }}
        QPushButton#primario:disabled {{ background: {c["borde"]}; border-color: {c["borde"]}; }}
        QToolButton#plegable {{
            border: none; background: transparent; color: {c["texto"]}; font-size: 14px;
            font-weight: bold; padding: 4px 0;
        }}
        QFrame#panel_avanzado {{
            border: 1px solid {c["borde"]}; border-radius: 6px; padding: 8px;
        }}
        QPushButton#modo {{ padding: 12px 26px; font-size: 14px; min-width: 170px; }}
        QPushButton#modo:checked {{
            background: {ACENTO}; color: white; border: 1px solid {ACENTO}; font-weight: bold;
        }}
        QPushButton:disabled {{ color: #8993a1; }}
        QCheckBox::indicator {{
            width: 14px; height: 14px; border: 1px solid {c["borde"]}; border-radius: 3px;
            background: {c["panel"]};
        }}
        QCheckBox::indicator:checked {{ background: {ACENTO}; }}
        QTabWidget::pane {{ background: {c["fondo"]}; border: none; border-top: 1px solid {c["borde"]}; }}
        QTabWidget::tab-bar {{ left: 0px; }}
        QTabBar {{ background: {c["panel"]}; qproperty-drawBase: 0; }}
        QTabBar::tab {{
            background: {c["panel"]}; color: {c["texto"]}; padding: 11px 22px;
            border: none; border-bottom: 3px solid transparent;
        }}
        QTabBar::tab:hover {{ color: {ACENTO}; }}
        QTabBar::tab:selected {{
            background: {c["panel"]}; border-bottom: 3px solid {ACENTO}; font-weight: bold;
        }}
        QProgressBar {{ border: 1px solid {c["borde"]}; border-radius: 3px; text-align: center; }}
        QProgressBar::chunk {{ background: {ACENTO}; }}
    """
