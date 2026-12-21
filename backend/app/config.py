import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)
_EPHEMERAL_DEV_AES_KEY: bytes | None = None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    signet_env: str = "dev"
    signet_aes_key_hex: str = ""
    signet_vault_key: str = ""
    signet_allow_ephemeral_key: bool = False
    signet_rpc_url: str = "http://127.0.0.1:8545"
    signet_private_key: str = ""
    signet_contract_address: str = ""
    signet_ml_mode: Literal["light", "real"] = "light"
    signet_visual_backend: Literal[
        "ensemble",
        "legacy_ensemble",
        "dima806",
        "siglip_dinov2",
        "siglip_dinov2_onnx",
        "community_forensics",
    ] = "ensemble"
    signet_visual_fusion: Literal["logit", "prob"] = "logit"
    signet_cf_temp: float = 1.0
    signet_audio_backend: Literal["wav2vec2", "gustking", "xlsr_wild", "ensemble"] = "wav2vec2"
    signet_audio_ensemble_xlsr_weight: float = 0.65
    signet_xlsr_threshold: float = 0.15
    signet_siglip_dinov2_dir: str = ""
    signet_siglip_dinov2_onnx_dir: str = ""
    signet_disagreement_threshold: float = 0.35
    signet_audio_model_id: str = "Gustking/wav2vec2-large-xlsr-deepfake-audio-classification"
    signet_audio_model: str = ""  # deprecated alias for signet_audio_model_id
    signet_visual_model: str = "dima806/deepfake_vs_real_image_detection"
    signet_general_ai_visual_model: str = (
        str(Path(__file__).resolve().parent.parent.parent / "ml" / "checkpoints" / "signet_vit_modern")
        if (Path(__file__).resolve().parent.parent.parent / "ml" / "checkpoints" / "signet_vit_modern" / "model.safetensors").exists()
        else "Organika/sdxl-detector"
    )
    signet_dima_weight: float = 0.5
    signet_modern_weight: float = 0.5
    signet_ai_threshold: float = 0.5
    signet_modern_temp: float = 1.0
    signet_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"
    signet_enable_by_reference: bool = False
    signet_rate_limit_per_min: int = 60
    signet_database_url: str = "sqlite:///./signet.db"
    signet_max_upload_bytes: int = 25 * 1024 * 1024  # 25 MB
    signet_api_key: str = ""
    signet_require_auth: bool = False
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    signet_vault_dir: Path = Path(__file__).resolve().parent.parent / "vault_storage"
    signet_contract_artifact_path: Path = (
        Path(__file__).resolve().parent / "contracts" / "SignetRegistry.json"
    )

    def get_aes_key(self) -> bytes:
        global _EPHEMERAL_DEV_AES_KEY
        raw_hex = (self.signet_vault_key or self.signet_aes_key_hex).strip()
        if raw_hex:
            try:
                key = bytes.fromhex(raw_hex)
            except ValueError as exc:
                raise ValueError("SIGNET_VAULT_KEY / SIGNET_AES_KEY_HEX must be valid hexadecimal") from exc
            if len(key) != 32:
                raise ValueError("SIGNET_VAULT_KEY / SIGNET_AES_KEY_HEX must decode to exactly 32 bytes (64 hex chars)")
            return key

        env = self.signet_env.lower()
        if env in {"dev", "test"} or self.signet_allow_ephemeral_key:
            if _EPHEMERAL_DEV_AES_KEY is None:
                logger.warning(
                    "No persistent SIGNET_VAULT_KEY / SIGNET_AES_KEY_HEX set; "
                    "generating an ephemeral in-memory AES-256-GCM key for %s mode. "
                    "Previously encrypted .enc vault blobs will NOT be decryptable after restart.",
                    self.signet_env,
                )
                _EPHEMERAL_DEV_AES_KEY = os.urandom(32)
            return _EPHEMERAL_DEV_AES_KEY

        raise RuntimeError(
            "Persistent SIGNET_VAULT_KEY (or SIGNET_AES_KEY_HEX) must be set when SIGNET_ENV != 'dev'. "
            "Refusing to generate an ephemeral key in production."
        )


    @property
    def effective_audio_model_id(self) -> str:
        """Resolve audio HF repo ID, honoring legacy SIGNET_AUDIO_MODEL when explicitly set."""
        if self.signet_audio_model.strip() and not os.environ.get("SIGNET_AUDIO_MODEL_ID"):
            return self.signet_audio_model.strip()
        return self.signet_audio_model_id.strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
