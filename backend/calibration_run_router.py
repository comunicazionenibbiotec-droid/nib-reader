import uuid
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from database import get_db
from calibration_run_models import *
from record_models import TestRecord
router=APIRouter(prefix='/calibration-runs',tags=['calibration-runs'])
class RunIn(BaseModel):code:str=Field(min_length=1,max_length=80);analyte_mode:str=Field(pattern='^(upsa|uzinc|both)$');lot_id:uuid.UUID|None=None;total_points:int=Field(ge=1,le=50);default_replicates:int=Field(ge=1,le=10)
class PointIn(BaseModel):point_number:int=Field(ge=1,le=50);replicates:int=Field(ge=1,le=10);psa_concentration:float|None=Field(default=None,ge=0);zinc_concentration:float|None=Field(default=None,ge=0);unit:str='ug/mL';external_code:str|None=None
class LinkIn(BaseModel):point_number:int;replicate_number:int;record_id:uuid.UUID
@router.post('')
def create(x:RunIn,db:Session=Depends(get_db)):
 if db.scalar(select(CalibrationRun).where(CalibrationRun.code==x.code)):raise HTTPException(409,'Codice già esistente')
 r=CalibrationRun(**x.model_dump());db.add(r);db.commit();return x.model_dump()
@router.get('/{code}')
def get(code:str,db:Session=Depends(get_db)):
 r=db.scalar(select(CalibrationRun).where(CalibrationRun.code==code));
 if not r:raise HTTPException(404,'Sessione non trovata')
 pts=list(db.scalars(select(CalibrationRunPoint).where(CalibrationRunPoint.run_id==r.id).order_by(CalibrationRunPoint.point_number)));return {'code':r.code,'analyte_mode':r.analyte_mode,'lot_id':r.lot_id,'total_points':r.total_points,'default_replicates':r.default_replicates,'status':r.status,'points':[{'point_number':p.point_number,'replicates':p.replicates,'psa_concentration':p.psa_concentration,'zinc_concentration':p.zinc_concentration,'unit':p.unit,'external_code':p.external_code} for p in pts]}
@router.put('/{code}/points/{n}')
def point(code:str,n:int,x:PointIn,db:Session=Depends(get_db)):
 r=db.scalar(select(CalibrationRun).where(CalibrationRun.code==code));
 if not r:raise HTTPException(404,'Sessione non trovata')
 p=db.scalar(select(CalibrationRunPoint).where(CalibrationRunPoint.run_id==r.id,CalibrationRunPoint.point_number==n)) or CalibrationRunPoint(run_id=r.id,point_number=n);[setattr(p,k,v) for k,v in x.model_dump().items()];db.add(p);db.commit();return x.model_dump()
@router.get('/{code}/cal-records')
def records(code:str,db:Session=Depends(get_db)):return list(db.scalars(select(TestRecord).where(TestRecord.record_purpose=='calibration',TestRecord.calibration_code==code).order_by(TestRecord.captured_at)))
@router.post('/{code}/link')
def link(code:str,x:LinkIn,db:Session=Depends(get_db)):
 r=db.scalar(select(CalibrationRun).where(CalibrationRun.code==code));p=db.scalar(select(CalibrationRunPoint).where(CalibrationRunPoint.run_id==r.id,CalibrationRunPoint.point_number==x.point_number));rec=db.get(TestRecord,x.record_id)
 if not p or not rec or rec.record_purpose!='calibration':raise HTTPException(409,'Dati non compatibili')
 a=CalibrationRunAcquisition(point_id=p.id,replicate_number=x.replicate_number,record_id=rec.id,optical_psa_score=rec.optical_psa_score_0_4,optical_zinc_score=rec.optical_zinc_score_0_4);db.add(a);db.commit();return {'linked':True}
