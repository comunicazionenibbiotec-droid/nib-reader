import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from calibration_run_models import (
    CalibrationRun,
    CalibrationRunAcquisition,
    CalibrationRunPoint,
)
from database import get_db
from record_models import TestRecord

router = APIRouter(prefix="/calibration-runs", tags=["calibration-runs"])


class RunIn(BaseModel):
    code: str = Field(min_length=1, max_length=80)
    analyte_mode: str = Field(pattern="^(upsa|uzinc)$")
    lot_id: uuid.UUID | None = None
    total_points: int = Field(ge=1, le=50)
    default_replicates: int = Field(ge=1, le=10)


class PointIn(BaseModel):
    point_number: int = Field(ge=1, le=50)
    replicates: int = Field(ge=1, le=10)
    psa_concentration: float | None = Field(default=None, ge=0)
    zinc_concentration: float | None = Field(default=None, ge=0)
    unit: str = Field(default="ug/mL", pattern="^(ug/mL|ng/mL)$")
    external_code: str | None = Field(default=None, max_length=80)
    manual_score: int | None = Field(default=None, ge=0, le=4)


class LinkIn(BaseModel):
    point_number: int = Field(ge=1)
    replicate_number: int = Field(ge=1, le=10)
    record_id: uuid.UUID
    source: str = Field(default="READER", pattern="^(READER|MANUAL_LINK)$")


def get_run(db: Session, code: str) -> CalibrationRun:
    item = db.scalar(select(CalibrationRun).where(CalibrationRun.code == code))
    if item is None:
        raise HTTPException(status_code=404, detail="Sessione non trovata")
    return item


def get_point(
    db: Session, run_item: CalibrationRun, point_number: int
) -> CalibrationRunPoint | None:
    return db.scalar(
        select(CalibrationRunPoint).where(
            CalibrationRunPoint.run_id == run_item.id,
            CalibrationRunPoint.point_number == point_number,
        )
    )


def serialize_record(item: TestRecord) -> dict:
    return {
        "id": str(item.id),
        "record_purpose": item.record_purpose,
        "study_code": item.study_code,
        "sample_code": item.sample_code,
        "captured_at": item.captured_at,
        "calibration_code": item.calibration_code,
        "calibration_analyte": item.calibration_analyte,
        "replicate_number": item.replicate_number,
        "optical_psa_score": item.optical_psa_score_0_4,
        "optical_zinc_score": item.optical_zinc_score_0_4,
        "image_status": item.image_storage_status,
        "image_filename": item.image_filename,
        "zinc_red_excess": item.zinc_red_excess,
        "psa_area_t_c_ratio": item.psa_area_t_c_ratio,
        "raw_record": item.raw_record or {},
    }


def serialize_point(item: CalibrationRunPoint | None, number: int, defaults: int) -> dict:
    return {
        "point_number": number,
        "replicates": item.replicates if item else defaults,
        "psa_concentration": item.psa_concentration if item else None,
        "zinc_concentration": item.zinc_concentration if item else None,
        "unit": item.unit if item else "ug/mL",
        "external_code": item.external_code if item else None,
        "manual_score": item.manual_score if item else None,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_run(payload: RunIn, db: Session = Depends(get_db)):
    if db.scalar(select(CalibrationRun).where(CalibrationRun.code == payload.code)):
        raise HTTPException(status_code=409, detail="Codice già esistente")
    item = CalibrationRun(**payload.model_dump())
    db.add(item)
    db.commit()
    return payload.model_dump()


@router.get("/{code}")
def read_run(code: str, db: Session = Depends(get_db)):
    item = get_run(db, code)
    points = list(
        db.scalars(
            select(CalibrationRunPoint)
            .where(CalibrationRunPoint.run_id == item.id)
            .order_by(CalibrationRunPoint.point_number)
        )
    )
    return {
        "code": item.code,
        "analyte_mode": item.analyte_mode,
        "lot_id": item.lot_id,
        "total_points": item.total_points,
        "default_replicates": item.default_replicates,
        "status": item.status,
        "points": [
            serialize_point(point_item, point_item.point_number, item.default_replicates)
            for point_item in points
        ],
    }


@router.put("/{code}/points/{point_number}")
def save_point(
    code: str,
    point_number: int,
    payload: PointIn,
    db: Session = Depends(get_db),
):
    run_item = get_run(db, code)
    if point_number != payload.point_number:
        raise HTTPException(status_code=409, detail="Numero punto non coerente")
    if point_number > run_item.total_points:
        raise HTTPException(status_code=409, detail="Punto oltre il piano della sessione")
    if run_item.analyte_mode == "upsa" and payload.zinc_concentration is not None:
        raise HTTPException(status_code=409, detail="Concentrazione zinco non ammessa per uPSA")
    if run_item.analyte_mode == "uzinc" and payload.psa_concentration is not None:
        raise HTTPException(status_code=409, detail="Concentrazione PSA non ammessa per uZinc")

    item = get_point(db, run_item, point_number)
    if item is None:
        item = CalibrationRunPoint(run_id=run_item.id, point_number=point_number)
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    db.add(item)
    db.commit()
    return payload.model_dump()


@router.get("/{code}/available-cal-records")
def available_records(
    code: str,
    include_other_sessions: bool = Query(False),
    include_research: bool = Query(False),
    db: Session = Depends(get_db),
):
    run_item = get_run(db, code)
    purposes = ["calibration"]
    if include_research:
        purposes.append("research")

    linked_ids = select(CalibrationRunAcquisition.record_id)
    query = select(TestRecord).where(
        TestRecord.record_purpose.in_(purposes),
        ~TestRecord.id.in_(linked_ids),
    )
    if not include_other_sessions:
        query = query.where(
            or_(
                TestRecord.record_purpose == "research",
                TestRecord.calibration_code == code,
            )
        )
    query = query.where(
        or_(
            TestRecord.record_purpose == "research",
            TestRecord.calibration_analyte == run_item.analyte_mode,
        )
    )
    query = query.order_by(TestRecord.captured_at.desc()).limit(500)
    return [serialize_record(record) for record in db.scalars(query)]


@router.get("/{code}/builder")
def read_builder(code: str, db: Session = Depends(get_db)):
    run_item = get_run(db, code)
    points = []
    for number in range(1, run_item.total_points + 1):
        point_item = get_point(db, run_item, number)
        point_data = serialize_point(point_item, number, run_item.default_replicates)
        cells = []
        if point_item is not None:
            links = db.scalars(
                select(CalibrationRunAcquisition)
                .where(CalibrationRunAcquisition.point_id == point_item.id)
                .order_by(CalibrationRunAcquisition.replicate_number)
            )
            for link_item in links:
                record = db.get(TestRecord, link_item.record_id)
                if record is None:
                    continue
                cells.append(
                    {
                        "replicate_number": link_item.replicate_number,
                        "source": link_item.link_source,
                        "linked_at": link_item.linked_at,
                        "record": serialize_record(record),
                    }
                )
        point_data["cells"] = cells
        points.append(point_data)
    return {
        "code": run_item.code,
        "analyte_mode": run_item.analyte_mode,
        "lot_id": run_item.lot_id,
        "total_points": run_item.total_points,
        "default_replicates": run_item.default_replicates,
        "status": run_item.status,
        "points": points,
    }


@router.post("/{code}/link", status_code=status.HTTP_201_CREATED)
def link_record(code: str, payload: LinkIn, db: Session = Depends(get_db)):
    run_item = get_run(db, code)
    point_item = get_point(db, run_item, payload.point_number)
    record = db.get(TestRecord, payload.record_id)
    if point_item is None:
        raise HTTPException(status_code=409, detail="Salva prima il punto")
    if payload.replicate_number > point_item.replicates:
        raise HTTPException(status_code=409, detail="Replica oltre il piano del punto")
    if record is None or record.record_purpose not in {"calibration", "research"}:
        raise HTTPException(status_code=409, detail="Record non compatibile")
    if (
        record.record_purpose == "calibration"
        and record.calibration_analyte != run_item.analyte_mode
    ):
        raise HTTPException(status_code=409, detail="Analita non compatibile")
    if payload.source == "READER" and record.record_purpose != "calibration":
        raise HTTPException(status_code=409, detail="Il link READER richiede un record CAL")
    if db.scalar(
        select(CalibrationRunAcquisition).where(
            CalibrationRunAcquisition.point_id == point_item.id,
            CalibrationRunAcquisition.replicate_number == payload.replicate_number,
        )
    ):
        raise HTTPException(status_code=409, detail="Cella già occupata")
    if db.scalar(
        select(CalibrationRunAcquisition).where(
            CalibrationRunAcquisition.record_id == record.id
        )
    ):
        raise HTTPException(status_code=409, detail="Record già associato")

    link_item = CalibrationRunAcquisition(
        point_id=point_item.id,
        replicate_number=payload.replicate_number,
        record_id=record.id,
        optical_psa_score=record.optical_psa_score_0_4,
        optical_zinc_score=record.optical_zinc_score_0_4,
        link_source=payload.source,
    )
    db.add(link_item)
    db.commit()
    return {
        "linked": True,
        "source": payload.source,
        "record_purpose": record.record_purpose,
    }


@router.delete(
    "/{code}/points/{point_number}/replicates/{replicate_number}/link",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unlink_record(
    code: str,
    point_number: int,
    replicate_number: int,
    db: Session = Depends(get_db),
):
    run_item = get_run(db, code)
    point_item = get_point(db, run_item, point_number)
    if point_item is None:
        raise HTTPException(status_code=404, detail="Punto non trovato")
    link_item = db.scalar(
        select(CalibrationRunAcquisition).where(
            CalibrationRunAcquisition.point_id == point_item.id,
            CalibrationRunAcquisition.replicate_number == replicate_number,
        )
    )
    if link_item is None:
        raise HTTPException(status_code=404, detail="Collegamento non trovato")
    db.delete(link_item)
    db.commit()
