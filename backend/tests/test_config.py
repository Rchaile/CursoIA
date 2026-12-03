import pytest

from app.core.config import ConfigError, cargar_settings

URL_OK = "postgresql+psycopg://aima_test:clave_de_test@db:5432/aima_test"
CLAVE_OK = "k" * 32


def _cargar(**kwargs):
    base = {"_env_file": None, "database_url": URL_OK, "secret_key": CLAVE_OK}
    base.update(kwargs)
    return cargar_settings(**base)


def test_config_valida_con_defaults_de_env_example(monkeypatch):
    for var in (
        "OLLAMA_URL",
        "IA_MODELO_LLM",
        "IA_MODELO_EMB",
        "IA_TIMEOUT_S",
        "IA_CB_FALLOS",
        "IA_CB_OPEN_S",
    ):
        monkeypatch.delenv(var, raising=False)
    s = _cargar()
    assert s.ia_timeout_s == 8.5
    assert s.ia_cb_fallos == 3
    assert s.ia_cb_open_s == 60
    assert s.ollama_url == "http://ollama:11434"
    assert s.ia_modelo_llm == "qwen2.5:3b-instruct"
    assert s.ia_modelo_emb == "bge-m3"


@pytest.mark.parametrize("clave", ["CAMBIAR", "dev-inseguro", "x" * 31, "prefijo-CAMBIAR-" + "x" * 40])
def test_secret_key_insegura_se_rechaza_sin_mostrar_valor(clave):
    with pytest.raises(ConfigError) as exc:
        _cargar(secret_key=clave)
    mensaje = str(exc.value)
    assert "SECRET_KEY" in mensaje
    assert "Configuración inválida" in mensaje
    if len(clave) > 12:
        assert clave not in mensaje


def test_database_url_con_placeholder_se_rechaza_sin_mostrar_valor():
    url = "postgresql+psycopg://aima_app:CAMBIAR@db:5432/aima"
    with pytest.raises(ConfigError) as exc:
        _cargar(database_url=url)
    assert "DATABASE_URL" in str(exc.value)
    assert url not in str(exc.value)


def test_secretos_obligatorios_sin_default(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ConfigError) as exc:
        cargar_settings(_env_file=None)
    mensaje = str(exc.value)
    assert "SECRET_KEY: falta definir" in mensaje
    assert "DATABASE_URL: falta definir" in mensaje


def test_repr_no_expone_secretos():
    s = _cargar()
    assert CLAVE_OK not in repr(s)
    assert "clave_de_test" not in repr(s)
