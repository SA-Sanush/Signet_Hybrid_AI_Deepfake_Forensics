from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class AnalysisRecord(Base):
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    filename_sanitized: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    media_type: Mapped[str] = mapped_column(String(32), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    media_hash: Mapped[str] = mapped_column(String(66), index=True, nullable=False)
    perceptual_hash: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)
    report_hash: Mapped[str] = mapped_column(String(66), nullable=False)
    vault_blob_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    vault_nonce_hex: Mapped[str | None] = mapped_column(String(24), nullable=True)
    ai_spoof_score: Mapped[int] = mapped_column(Integer, nullable=False)
    verdict: Mapped[str] = mapped_column(String(64), nullable=False)
    verdict_rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    c2pa_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    exif_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    ai_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    tx_hash: Mapped[str | None] = mapped_column(String(66), nullable=True)
    block_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    contract_address: Mapped[str | None] = mapped_column(String(42), nullable=True)
    chain_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chain_timestamp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
