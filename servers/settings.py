"""환경 설정. API 키는 이 서버에서만 읽으며 브라우저에 전달하지 않습니다."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


@dataclass
class Settings:
    data_dir: Path = BASE_DIR / "data"
    db_dir: Path = BASE_DIR / "chroma_data"
    mode: str = os.getenv("APP_MODE", "demo").lower()
    api_key: str = os.getenv("GMS_KEY", "").strip()
    base_url: str = os.getenv("GMS_BASE_URL", "https://gms.ssafy.io/gmsapi/api.openai.com/v1")
    model: str = os.getenv("GPT_MODEL", "gpt-5-nano")
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    threshold: float = float(os.getenv("SIMILARITY_THRESHOLD", "0.22"))
    chunk_size: int = 600
    max_upload_bytes: int = 5 * 1024 * 1024
    max_text_chars: int = 200_000

    def __post_init__(self):
        if self.mode not in {"demo", "live"}:
            raise ValueError("APP_MODE는 demo 또는 live여야 합니다.")
        if not 0 <= self.threshold <= 1:
            raise ValueError("SIMILARITY_THRESHOLD는 0~1이어야 합니다.")
        if self.mode == "live" and (not self.api_key or not self.api_key.isascii()):
            raise ValueError("live 모드는 servers/.env에 유효한 GMS_KEY가 필요합니다.")
