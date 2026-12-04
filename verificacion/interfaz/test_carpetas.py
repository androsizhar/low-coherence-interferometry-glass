from datetime import datetime

from motor.interfaz import carpetas
from motor.interfaz.carpetas import carpeta_sintetica


def test_carpeta_sintetica_nueva_en_cada_llamada(tmp_path):
    t = datetime(2026, 12, 3, 22, 5, 9)
    a = carpeta_sintetica("HUD", base=tmp_path, ahora=t)
    b = carpeta_sintetica("HUD", base=tmp_path, ahora=t)
    assert a.name == "HUD_2026-12-03_22-05-09"
    assert b.name == "HUD_2026-12-03_22-05-09_2"
    assert a.parent == tmp_path and a.is_dir() and b.is_dir()


def test_carpeta_sintetica_crea_la_carpeta_madre(tmp_path, monkeypatch):
    madre = tmp_path / "Inspector de Calidad - Datos Sintéticos"
    monkeypatch.setattr(carpetas, "BASE_SINTETICA", madre)
    ruta = carpeta_sintetica("pieza")
    assert madre.is_dir() and ruta.parent == madre


def test_carpeta_madre_por_defecto_en_documentos():
    assert carpetas.BASE_SINTETICA.name == "Inspector de Calidad - Datos Sintéticos"
    assert carpetas.BASE_SINTETICA.parent.name == "Documents"
