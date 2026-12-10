import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from database import Base


def utc_now():
    return datetime.now(timezone.utc)


class CalibrationRun(Base):
    __tablename__ = 'calibration_runs'
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    analyte_mode: Mapped[str] = mapped_column(String(10))
    lot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('qms_lots.id', ondelete='RESTRICT'), nullable=True)
    total_points: Mapped[int] = mapped_column(Integer)
    default_replicates: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default='DRAFT')
    dataset_revision: Mapped[int] = mapped_column(Integer, default=0)
    dataset_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class CalibrationRunPoint(Base):
    __tablename__ = 'calibration_run_points'
    __table_args__ = (UniqueConstraint('run_id', 'point_number'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('calibration_runs.id', ondelete='CASCADE'), index=True)
    point_number: Mapped[int] = mapped_column(Integer)
    replicates: Mapped[int] = mapped_column(Integer)
    psa_concentration: Mapped[float | None] = mapped_column(Float, nullable=True)
    zinc_concentration: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(20), default='ug/mL')
    external_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    manual_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    include_in_curve: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default='true')
    exclusion_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    exclusion_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class CalibrationRunAcquisition(Base):
    __tablename__ = 'calibration_run_acquisitions'
    __table_args__ = (UniqueConstraint('point_id', 'replicate_number'),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    point_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('calibration_run_points.id', ondelete='CASCADE'), index=True)
    replicate_number: Mapped[int] = mapped_column(Integer)
    record_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('test_records.id', ondelete='RESTRICT'), index=True)
    optical_psa_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    optical_zinc_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    link_source: Mapped[str] = mapped_column(String(20), default='READER')
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
