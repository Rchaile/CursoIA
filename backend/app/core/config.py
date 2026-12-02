from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    secret_key: str = "dev-inseguro"

    ollama_url: str = "http://ollama:11434"
    ia_modelo_llm: str = "qwen2.5:3b-instruct"
    ia_modelo_emb: str = "bge-m3"
    ia_timeout_s: float = 8.5
    ia_cb_fallos: int = 3
    ia_cb_open_s: int = 60


@lru_cache
def get_settings() -> Settings:
    return Settings()
