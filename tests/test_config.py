"""T-002 · SPEC-001: configuración en ``config.yaml`` con ``CRIBA_*`` por encima."""
import logging

import pytest

from cribaengine.core.settings import ConfigError, Settings


def escribir(tmp_path, texto: str):
    ruta = tmp_path / "config.yaml"
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def test_sin_fichero_perfil_personal_con_fotos(tmp_path):
    s = Settings.cargar(tmp_path / "no-existe.yaml")
    assert s.perfil == "personal"
    assert s.modulos.fotos is True
    assert s.modulos.documentos is False
    assert s.modulos.consolidacion is False
    assert any("no-existe.yaml" in a and "por defecto" in a for a in s.avisos)


def test_umbrales_por_defecto(tmp_path):
    u = Settings.cargar(tmp_path / "no-existe.yaml").umbrales
    assert u.phash_distancia == 6
    assert u.casi_duplicado == 0.95
    assert u.radio_gps_m == 500
    assert u.retencion_cuarentena_dias == 90


def test_lee_el_fichero(tmp_path):
    ruta = escribir(tmp_path, "perfil: pro\nmodulos:\n  fotos: true\n  documentos: true\n"
                              "umbrales:\n  phash_distancia: 8\n")
    s = Settings.cargar(ruta)
    assert s.perfil == "pro"
    assert s.modulos.documentos is True
    assert s.umbrales.phash_distancia == 8
    assert s.umbrales.casi_duplicado == 0.95


def test_las_variables_de_entorno_mandan(tmp_path, monkeypatch):
    ruta = escribir(tmp_path, "perfil: personal\numbrales:\n  radio_gps_m: 100\nlog_level: INFO\n")
    monkeypatch.setenv("CRIBA_PERFIL", "pro")
    monkeypatch.setenv("CRIBA_UMBRALES__RADIO_GPS_M", "250")
    monkeypatch.setenv("CRIBA_LOG_LEVEL", "DEBUG")
    s = Settings.cargar(ruta)
    assert s.perfil == "pro"
    assert s.umbrales.radio_gps_m == 250
    assert s.log_level == "DEBUG"


def test_criba_config_elige_el_fichero(tmp_path, monkeypatch):
    ruta = escribir(tmp_path, "perfil: pro\n")
    monkeypatch.setenv("CRIBA_CONFIG", str(ruta))
    assert Settings.cargar().perfil == "pro"


def test_por_defecto_busca_en_la_carpeta_de_datos(tmp_path, monkeypatch):
    monkeypatch.setenv("CRIBA_DATA_DIR", str(tmp_path))
    escribir(tmp_path, "perfil: pro\n")
    assert Settings.cargar().perfil == "pro"


def test_yaml_roto_dice_la_linea(tmp_path):
    ruta = escribir(tmp_path, "perfil: pro\nmodulos:\n  fotos: [true\n")
    with pytest.raises(ConfigError) as exc:
        Settings.cargar(ruta)
    msg = str(exc.value)
    assert "línea" in msg
    assert "config.yaml" in msg


def test_valor_fuera_de_rango_dice_opcion_valor_y_rango(tmp_path):
    ruta = escribir(tmp_path, "umbrales:\n  casi_duplicado: 1.5\n")
    with pytest.raises(ConfigError) as exc:
        Settings.cargar(ruta)
    msg = str(exc.value)
    assert "umbrales.casi_duplicado" in msg
    assert "1.5" in msg
    assert "línea 2" in msg
    assert "menor o igual que 1" in msg


def test_umbral_negativo(tmp_path):
    ruta = escribir(tmp_path, "umbrales:\n  phash_distancia: -1\n")
    with pytest.raises(ConfigError, match="mayor o igual que 0"):
        Settings.cargar(ruta)


def test_perfil_desconocido_dice_los_validos(tmp_path):
    ruta = escribir(tmp_path, "perfil: empresa\n")
    with pytest.raises(ConfigError) as exc:
        Settings.cargar(ruta)
    assert "perfil" in str(exc.value)
    assert "'personal'" in str(exc.value) and "'pro'" in str(exc.value)


def test_raiz_que_no_es_un_mapa(tmp_path):
    ruta = escribir(tmp_path, "- perfil\n- pro\n")
    with pytest.raises(ConfigError, match="opción: valor"):
        Settings.cargar(ruta)


def test_fichero_vacio_vale_como_sin_opciones(tmp_path):
    assert Settings.cargar(escribir(tmp_path, "# nada\n")).perfil == "personal"


def test_opcion_desconocida_avisa_y_se_ignora(tmp_path):
    ruta = escribir(tmp_path, "perfil: pro\ncolor: azul\nmodulos:\n  videos: true\n")
    s = Settings.cargar(ruta)
    assert s.perfil == "pro"
    assert any("color" in a for a in s.avisos)
    assert any("modulos.videos" in a for a in s.avisos)


def test_avisos_al_registro(tmp_path, caplog):
    s = Settings.cargar(escribir(tmp_path, "color: azul\n"))
    with caplog.at_level(logging.WARNING, logger="cribaengine"):
        s.registrar_avisos(logging.getLogger("cribaengine"))
    assert "color" in caplog.text


def test_error_de_entorno_tambien_en_espanol(tmp_path, monkeypatch):
    monkeypatch.setenv("CRIBA_UMBRALES__RADIO_GPS_M", "lejos")
    with pytest.raises(ConfigError, match="número entero"):
        Settings.cargar(tmp_path / "no-existe.yaml")


def test_serve_no_arranca_con_config_rota(tmp_path, monkeypatch, capsys):
    import sys as _sys

    from cribaengine.__main__ import main

    ruta = escribir(tmp_path, "umbrales:\n  radio_gps_m: -5\n")
    monkeypatch.setenv("CRIBA_CONFIG", str(ruta))
    monkeypatch.setattr(_sys, "argv", ["cribaengine", "serve"])
    assert main() == 2
    err = capsys.readouterr().err
    assert "umbrales.radio_gps_m" in err and "línea 2" in err
