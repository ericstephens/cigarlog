"""Governance and audit ORM models — maps to audit_log, merge_map, change_request, import_batch, import_row."""
import uuid
from datetime import datetime
from typing import Optional

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class MergeMap(Base):
    """Maps old entity IDs to new ones after a merge operation."""

    __tablename__ = "merge_map"

    entity_type: Mapped[str] = mapped_column(sa.Text, primary_key=True)
    old_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True
    )
    new_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    merged_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("app_user.id"), nullable=True
    )
    merged_at: Mapped[datetime] = mapped_column(
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<MergeMap entity_type={self.entity_type!r} old_id={self.old_id!s}>"


class AuditLog(Base):
    """Append-only audit trail for governance actions."""

    __tablename__ = "audit_log"
    __table_args__ = (
        sa.Index("audit_log_actor", "actor_id"),
        sa.Index("audit_log_at", sa.desc("at")),
        sa.Index("audit_log_entity", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(
        sa.BigInteger, primary_key=True, autoincrement=True
    )
    entity_type: Mapped[str] = mapped_column(sa.Text, nullable=False)
    entity_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    actor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("app_user.id"), nullable=True
    )
    action: Mapped[str] = mapped_column(sa.Text, nullable=False)
    before: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    after: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    at: Mapped[datetime] = mapped_column(
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<AuditLog id={self.id} entity_type={self.entity_type!r}>"


class ChangeRequest(Base):
    """A member's proposed correction to an approved catalog record."""

    __tablename__ = "change_request"
    __table_args__ = (
        sa.Index("change_request_entity", "entity_type", "entity_id"),
        sa.Index("change_request_status", "status"),
        sa.Index("change_request_requested_by", "requested_by"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    entity_type: Mapped[str] = mapped_column(sa.Text, nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    proposed: Mapped[dict] = mapped_column(JSONB, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(sa.Text, nullable=True)
    status: Mapped[str] = mapped_column(
        sa.Enum("pending", "approved", "rejected", name="review_status", create_type=False),
        nullable=False,
        default="pending",
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("app_user.id"), nullable=False
    )
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("app_user.id"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        sa.TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ChangeRequest id={self.id} entity_type={self.entity_type!r} status={self.status!r}>"


class ImportBatch(Base):
    """Staging batch for personal or catalog imports."""

    __tablename__ = "import_batch"
    __table_args__ = (
        sa.Index("import_batch_user", "user_id"),
        sa.UniqueConstraint("user_id", "kind", "file_sha256", name="import_batch_user_id_kind_file_sha256_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("app_user.id"), nullable=False
    )
    kind: Mapped[str] = mapped_column(
        sa.Text, nullable=False
    )  # 'personal' or 'catalog'
    format: Mapped[str] = mapped_column(
        sa.Text, nullable=False
    )  # 'yaml', 'csv', 'json'
    filename: Mapped[Optional[str]] = mapped_column(sa.Text, nullable=True)
    file_sha256: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[str] = mapped_column(
        sa.Text, nullable=False, default="uploaded"
    )  # 'uploaded', 'validated', 'committed', 'failed'
    created_at: Mapped[datetime] = mapped_column(
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    )
    committed_at: Mapped[Optional[datetime]] = mapped_column(
        sa.TIMESTAMP(timezone=True), nullable=True
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ImportBatch id={self.id} kind={self.kind!r} status={self.status!r}>"


class ImportRow(Base):
    """Individual row within an import batch."""

    __tablename__ = "import_row"
    __table_args__ = (
        sa.Index("import_row_batch", "batch_id"),
        sa.UniqueConstraint("batch_id", "row_number", name="import_row_batch_id_row_number_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("import_batch.id", ondelete="CASCADE"),
        nullable=False,
    )
    row_number: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    errors: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(
        sa.Text, nullable=False, default="pending"
    )  # 'pending', 'matched', 'ambiguous', 'failed', 'committed'
    resolved_cigar_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("cigar.id"), nullable=True
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ImportRow id={self.id} batch_id={self.batch_id!s} row={self.row_number}>"