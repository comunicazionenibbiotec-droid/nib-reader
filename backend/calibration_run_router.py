import hashlib
import json
from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from database import get_db
from calibration_run_models import CalibrationRun, CalibrationRunPoint, CalibrationRunAcquisition
from record_models import TestRecord

router = APIRouter(prefix='/calibration-runs', tags=['calibration-runs'])


class RunIn(BaseModel):
    code: str = Field(min_length=1, max_length=80)
    analyte_mode: str = Field(pattern='^(upsa|uzinc)$')
    lot_id: uuid.UUID | None = None
    total_points: int = Field(ge=1, le=50)
    default_replicates: int = Field(ge=1, le=10)


class PointIn(BaseModel):
    point_number: int = Field(ge=1, le=50)
    replicates: int = Field(ge=1, le=10)
    psa_concentration: float | None = Field(default=None, ge=0)
    zinc_concentration: float | None = Field(default=None, ge=0)
    unit: str = 'ug/mL'
    external_code: str | None = None
    manual_score: int | None = Field(default=None, ge=0, le=4)


class CurveSelectionIn(BaseModel):
    include_in_curve: bool
    exclusion_reason: str | None = Field(default=None, max_length=80)
    exclusion_note: str | None = Field(default=None, max_length=1000)

class LinkIn(BaseModel):
    point_number: int = Field(ge=1)
    replicate_number: int = Field(ge=1, le=10)
    record_id: uuid.UUID
    source: str = Field(default='READER', pattern='^(READER|MANUAL_LINK)$')


class DeleteRunIn(BaseModel):
    confirm_code: str
    reason: str = Field(min_length=3, max_length=500)


class StatusIn(BaseModel):
    status: str = Field(pattern='^(RELEASED FOR INTERNAL USE|OBSOLETE)$')
    reason: str = Field(min_length=3, max_length=500)


def run(db, code):
    result = db.scalar(select(CalibrationRun).where(CalibrationRun.code == code))
    if not result:
        raise HTTPException(404, 'Sessione non trovata')
    return result


def point(db, result, number):
    return db.scalar(select(CalibrationRunPoint).where(
        CalibrationRunPoint.run_id == result.id,
        CalibrationRunPoint.point_number == number,
    ))


def rec_dict(record):
    raw = record.raw_record or {}
    return {
        'id': str(record.id), 'record_purpose': record.record_purpose,
        'study_code': record.study_code, 'sample_code': record.sample_code,
        'captured_at': record.captured_at, 'calibration_code': record.calibration_code,
        'calibration_analyte': record.calibration_analyte,
        'replicate_number': record.replicate_number,
        'optical_psa_score': record.optical_psa_score_0_4,
        'optical_zinc_score': record.optical_zinc_score_0_4,
        'image_status': record.image_storage_status,
        'image_filename': record.image_filename,
        'zinc_red_excess': record.zinc_red_excess,
        'psa_area_t_c_ratio': record.psa_area_t_c_ratio,
        'raw_record': raw,
    }


@router.post('', status_code=201)
def create(payload: RunIn, db: Session = Depends(get_db)):
    if db.scalar(select(CalibrationRun).where(CalibrationRun.code == payload.code)):
        raise HTTPException(409, 'Codice già esistente')
    result = CalibrationRun(**payload.model_dump())
    db.add(result)
    db.commit()
    return payload.model_dump()


@router.get('')
def list_runs(analyte: str | None = Query(None), run_status: str | None = Query(None), db: Session = Depends(get_db)):
    query = select(CalibrationRun).order_by(CalibrationRun.updated_at.desc())
    if analyte:
        query = query.where(CalibrationRun.analyte_mode == analyte)
    if run_status:
        query = query.where(CalibrationRun.status == run_status)
    output = []
    for result in db.scalars(query):
        configured = db.scalar(select(func.count(CalibrationRunPoint.id)).where(CalibrationRunPoint.run_id == result.id)) or 0
        links = db.scalar(select(func.count(CalibrationRunAcquisition.id)).join(CalibrationRunPoint, CalibrationRunAcquisition.point_id == CalibrationRunPoint.id).where(CalibrationRunPoint.run_id == result.id)) or 0
        reader_links = db.scalar(select(func.count(CalibrationRunAcquisition.id)).join(CalibrationRunPoint, CalibrationRunAcquisition.point_id == CalibrationRunPoint.id).where(CalibrationRunPoint.run_id == result.id, CalibrationRunAcquisition.link_source == 'READER')) or 0
        output.append({'code': result.code, 'analyte_mode': result.analyte_mode, 'lot_id': result.lot_id, 'total_points': result.total_points, 'points_configured': configured, 'default_replicates': result.default_replicates, 'links_total': links, 'reader_links': reader_links, 'manual_links': links - reader_links, 'status': result.status, 'dataset_revision': result.dataset_revision, 'dataset_hash': result.dataset_hash, 'saved_at': result.saved_at, 'created_at': result.created_at, 'updated_at': result.updated_at})
    return output


@router.get('/{code}')
def get(code: str, db: Session = Depends(get_db)):
    result = run(db, code)
    points = list(db.scalars(select(CalibrationRunPoint).where(CalibrationRunPoint.run_id == result.id).order_by(CalibrationRunPoint.point_number)))
    return {'code': result.code, 'analyte_mode': result.analyte_mode, 'lot_id': result.lot_id, 'total_points': result.total_points, 'default_replicates': result.default_replicates, 'status': result.status, 'points': [{'point_number': item.point_number, 'replicates': item.replicates, 'psa_concentration': item.psa_concentration, 'zinc_concentration': item.zinc_concentration, 'unit': item.unit, 'external_code': item.external_code} for item in points]}


@router.put('/{code}/points/{number}')
def save_point(code: str, number: int, payload: PointIn, db: Session = Depends(get_db)):
    result = run(db, code)
    item = point(db, result, number) or CalibrationRunPoint(run_id=result.id, point_number=number)
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    db.add(item)
    db.commit()
    return payload.model_dump()


@router.put('/{code}/points/{number}/curve-selection')
def set_curve_selection(code: str, number: int, payload: CurveSelectionIn, db: Session = Depends(get_db)):
    result = run(db, code)
    if result.status != 'DRAFT':
        raise HTTPException(409, 'La selezione dei punti e modificabile soltanto in DRAFT')
    item = point(db, result, number)
    if not item:
        raise HTTPException(404, 'Punto non configurato')
    if not payload.include_in_curve and not (payload.exclusion_reason or '').strip():
        raise HTTPException(422, 'Motivazione obbligatoria per escludere il punto')
    item.include_in_curve = payload.include_in_curve
    item.exclusion_reason = None if payload.include_in_curve else payload.exclusion_reason.strip()
    item.exclusion_note = None if payload.include_in_curve else (payload.exclusion_note or '').strip() or None
    result.updated_at = datetime.now(timezone.utc)
    db.add(item)
    db.add(result)
    db.commit()
    return {'point_number': number, 'include_in_curve': item.include_in_curve,
            'exclusion_reason': item.exclusion_reason, 'exclusion_note': item.exclusion_note}

@router.get('/{code}/available-cal-records')
def available(code: str, include_other_sessions: bool = Query(False), include_research: bool = Query(False), db: Session = Depends(get_db)):
    result = run(db, code)
    linked_in_this_run = select(CalibrationRunAcquisition.record_id).join(CalibrationRunPoint, CalibrationRunAcquisition.point_id == CalibrationRunPoint.id).where(CalibrationRunPoint.run_id == result.id)
    purposes = ['calibration'] + (['research'] if include_research else [])
    query = select(TestRecord).where(TestRecord.record_purpose.in_(purposes), ~TestRecord.id.in_(linked_in_this_run))
    if not include_other_sessions:
        query = query.where(or_(TestRecord.record_purpose == 'research', TestRecord.calibration_code == code))
    if result.analyte_mode == 'upsa':
        query = query.where(TestRecord.optical_psa_score_0_4.is_not(None))
    else:
        query = query.where(TestRecord.optical_zinc_score_0_4.is_not(None))
    query = query.order_by(TestRecord.captured_at.desc()).limit(500)
    return [rec_dict(record) for record in db.scalars(query)]


@router.get('/{code}/builder')
def builder(code: str, db: Session = Depends(get_db)):
    result = run(db, code)
    points = []
    for number in range(1, result.total_points + 1):
        item = point(db, result, number)
        cells = []
        if item:
            for acquisition in db.scalars(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.point_id == item.id).order_by(CalibrationRunAcquisition.replicate_number)):
                record = db.get(TestRecord, acquisition.record_id)
                cells.append({'replicate_number': acquisition.replicate_number, 'source': acquisition.link_source, 'linked_at': acquisition.linked_at, 'record': rec_dict(record)})
        points.append({'point_number': number, 'replicates': item.replicates if item else result.default_replicates, 'psa_concentration': item.psa_concentration if item else None, 'zinc_concentration': item.zinc_concentration if item else None, 'unit': item.unit if item else 'ug/mL', 'external_code': item.external_code if item else None, 'manual_score': item.manual_score if item else None, 'include_in_curve': item.include_in_curve if item else True, 'exclusion_reason': item.exclusion_reason if item else None, 'exclusion_note': item.exclusion_note if item else None, 'cells': cells})
    return {'code': result.code, 'analyte_mode': result.analyte_mode, 'lot_id': result.lot_id, 'total_points': result.total_points, 'default_replicates': result.default_replicates, 'status': result.status, 'points': points}


@router.post('/{code}/link', status_code=201)
def link(code: str, payload: LinkIn, db: Session = Depends(get_db)):
    result = run(db, code)
    item = point(db, result, payload.point_number)
    record = db.get(TestRecord, payload.record_id)
    if not item:
        raise HTTPException(409, 'Salva prima il punto')
    if not record or record.record_purpose not in {'calibration', 'research'}:
        raise HTTPException(409, 'Record non compatibile')
    if result.analyte_mode == 'upsa' and record.optical_psa_score_0_4 is None:
        raise HTTPException(409, 'Record senza score uPSA')
    if result.analyte_mode == 'uzinc' and record.optical_zinc_score_0_4 is None:
        raise HTTPException(409, 'Record senza score uZinc')
    if payload.source == 'READER' and record.record_purpose != 'calibration':
        raise HTTPException(409, 'Il link READER richiede un record CAL')
    if db.scalar(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.point_id == item.id, CalibrationRunAcquisition.replicate_number == payload.replicate_number)):
        raise HTTPException(409, 'Cella già occupata')
    duplicate_in_run = db.scalar(select(CalibrationRunAcquisition.id).join(CalibrationRunPoint, CalibrationRunAcquisition.point_id == CalibrationRunPoint.id).where(CalibrationRunAcquisition.record_id == record.id, CalibrationRunPoint.run_id == result.id))
    if duplicate_in_run:
        raise HTTPException(409, 'Record già associato a questa calibrazione')
    acquisition = CalibrationRunAcquisition(point_id=item.id, replicate_number=payload.replicate_number, record_id=record.id, optical_psa_score=record.optical_psa_score_0_4, optical_zinc_score=record.optical_zinc_score_0_4, link_source=payload.source)
    db.add(acquisition)
    db.commit()
    return {'linked': True, 'source': payload.source}


@router.delete('/{code}/points/{number}/replicates/{replica}/link', status_code=204)
def unlink(code: str, number: int, replica: int, db: Session = Depends(get_db)):
    result = run(db, code)
    item = point(db, result, number)
    if not item:
        raise HTTPException(404, 'Punto non trovato')
    acquisition = db.scalar(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.point_id == item.id, CalibrationRunAcquisition.replicate_number == replica))
    if not acquisition:
        raise HTTPException(404, 'Collegamento non trovato')
    db.delete(acquisition)
    db.commit()


@router.post('/{code}/status')
def set_status(code: str, payload: StatusIn, db: Session = Depends(get_db)):
    result = run(db, code)
    previous = result.status
    if previous == 'OBSOLETE':
        raise HTTPException(409, 'Una calibrazione OBSOLETE non può essere riattivata')
    if payload.status == 'RELEASED FOR INTERNAL USE' and previous != 'DRAFT':
        raise HTTPException(409, 'Il rilascio diretto è consentito solo da DRAFT')
    result.status = payload.status
    result.updated_at = datetime.now(timezone.utc)
    db.add(result)
    db.commit()
    db.refresh(result)
    return {'updated': True, 'code': code, 'previous_status': previous, 'status': result.status, 'reason': payload.reason, 'updated_at': result.updated_at}


@router.delete('/{code}')
def delete_run(code: str, payload: DeleteRunIn, db: Session = Depends(get_db)):
    result = run(db, code)
    if result.status != 'DRAFT':
        raise HTTPException(409, 'Solo le sessioni DRAFT possono essere eliminate')
    if payload.confirm_code != code:
        raise HTTPException(409, 'Codice di conferma non corrispondente')
    if (result.dataset_revision or 0) > 0:
        raise HTTPException(409, 'La sessione ha revisioni salvate: usare OBSOLETE, non eliminare')
    point_ids = select(CalibrationRunPoint.id).where(CalibrationRunPoint.run_id == result.id)
    links = db.scalar(select(func.count(CalibrationRunAcquisition.id)).where(CalibrationRunAcquisition.point_id.in_(point_ids))) or 0
    db.delete(result)
    db.commit()
    return {'deleted': True, 'code': code, 'links_removed': links, 'records_preserved': True, 'reason': payload.reason}


@router.post('/{code}/save-draft')
def save_draft(code: str, db: Session = Depends(get_db)):
    result = run(db, code)
    rows, missing = [], []
    for number in range(1, result.total_points + 1):
        item = db.scalar(select(CalibrationRunPoint).where(CalibrationRunPoint.run_id == result.id, CalibrationRunPoint.point_number == number))
        if not item:
            missing.append(f'P{number}: punto non configurato')
            continue
        concentration = item.psa_concentration if result.analyte_mode == 'upsa' else item.zinc_concentration
        if concentration is None:
            missing.append(f'P{number}: concentrazione mancante')
        if item.manual_score is None:
            missing.append(f'P{number}: score mancante')
        links = list(db.scalars(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.point_id == item.id).order_by(CalibrationRunAcquisition.replicate_number)))
        if not links:
            missing.append(f'P{number}: nessuna replica collegata')
        rows.append({'point': number, 'concentration': concentration, 'unit': item.unit, 'score': item.manual_score, 'include_in_curve': item.include_in_curve, 'exclusion_reason': item.exclusion_reason, 'exclusion_note': item.exclusion_note, 'links': [{'replicate': link.replicate_number, 'record_id': str(link.record_id), 'source': link.link_source} for link in links]})
    # Draft snapshots may be incomplete. Preserve the missing-data inventory.
    # Never allow this endpoint to reset an advanced calibration to DRAFT.
    if result.status != 'DRAFT':
        raise HTTPException(409, 'Solo le sessioni DRAFT possono salvare una bozza')
    snapshot = {'code': result.code, 'analyte': result.analyte_mode, 'lot_id': str(result.lot_id) if result.lot_id else None, 'points': rows, 'missing': missing}
    result.dataset_revision = (result.dataset_revision or 0) + 1
    result.dataset_hash = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    result.saved_at = datetime.now(timezone.utc)
    result.status = 'DRAFT'
    db.add(result)
    db.commit()
    return {'saved': True, 'status': result.status, 'dataset_revision': result.dataset_revision, 'dataset_hash': result.dataset_hash, 'saved_at': result.saved_at, 'complete': not bool(missing), 'missing': missing}
