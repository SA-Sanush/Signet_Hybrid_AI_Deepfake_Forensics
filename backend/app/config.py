import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

_EPHEMERAL_DEV_AES_KEY: bytes | None = None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    signet_env: str = "dev"
    signet_aes_key_hex: str = ""
    signet_rpc_url: str = "http://127.0.0.1:8545"
    signet_private_key: str = ""
    signet_contract_address: str = ""
    signet_ml_mode: Literal["light", "real"] = "light"
    signet_audio_model: str = "Sara1708/deepfake-audio-wav2vec2"
    signet_visual_model: str = "dima806/deepfake_vs_real_image_detection"
    signet_general_ai_visual_model: str = (
        str(Path(__file__).resolve().parent.parent.parent / "ml" / "checkpoints" / "signet_vit_modern")
        if (Path(__file__).resolve().parent.parent.parent / "ml" / "checkpoints" / "signet_vit_modern" / "model.safetensors").exists()
        else "Organika/sdxl-detector"
    )
    signet_database_url: str = "sqlite:///./signet.db"
    signet_max_upload_bytes: int = 25 * 1024 * 1024  # 25 MB
    signet_api_key: str = ""
    gemini_api_key: str = ""

    signet_vault_dir: Path = Path(__file__).resolve().parent.parent / "vault_storage"
    signet_contract_artifact_path: Path = (
        Path(__file__).resolve().parent / "contracts" / "SignetRegistry.json"
    )

    def get_aes_key(self) -> bytes:
        global _EPHEMERAL_DEV_AES_KEY
        raw_hex = self.signet_aes_key_hex.strip()
        if raw_hex:
            try:
                key = bytes.fromhex(raw_hex)
            except ValueError as exc:
                raise ValueError("SIGNET_AES_KEY_HEX must be valid hexadecimal") from exc
            if len(key) != 32:
                raise ValueError("SIGNET_AES_KEY_HEX must decode to exactly 32 bytes (64 hex chars)")
            return key

        if self.signet_env.lower() == "dev":
            if _EPHEMERAL_DEV_AES_KEY is None:
                _EPHEMERAL_DEV_AES_KEY = os.urandom(32)
            return _EPHEMERAL_DEV_AES_KEY

        raise RuntimeError("SIGNET_AES_KEY_HEX must be set when SIGNET_ENV != 'dev'")


@lru_cache
def get_settings() -> Settings:
    return Settings()
