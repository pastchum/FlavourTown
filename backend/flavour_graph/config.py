from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "flavourgraph"
    data_dir: Path = Path(__file__).resolve().parents[2] / "data"
    similarity_top_k: int = 25
    # Local models for extracting study tables: python -m flavour_graph.ingest.studies extract
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    ollama_num_ctx: int = 16384
    ollama_rows_per_part: int = 8  # table body rows per request
    ollama_max_tokens: int = 12000  # per request, so a looping answer stops


settings = Settings()
