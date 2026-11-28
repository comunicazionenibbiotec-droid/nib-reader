import hashlib
import json
from datetime import datetime,timezone
import uuid
from fastapi import APIRouter,Depends,HTTPException,Query,status
from pydantic import BaseModel,Field
from sqlalchemy import func,or_,select
from sqlalchemy.orm import Session
from database import get_db
from calibration_run_models import CalibrationRun,CalibrationRunPoint,CalibrationRunAcquisition
from record_models import TestRecord
router=APIRouter(prefix='/calibration-runs',tags=['calibration-runs'])
class RunIn(BaseModel):code:str=Field(min_length=1,max_length=80);analyte_mode:str=Field(pattern='^(upsa|uzinc)$');lot_id:uuid.UUID|None=None;total_points:int=Field(ge=1,le=50);default_replicates:int=Field(ge=1,le=10)
class PointIn(BaseModel):point_number:int=Field(ge=1,le=50);replicates:int=Field(ge=1,le=10);psa_concentration:float|None=Field(default=None,ge=0);zinc_concentration:float|None=Field(default=None,ge=0);unit:str='ug/mL';external_code:str|None=None;manual_score:int|None=Field(default=None,ge=0,le=4)
class LinkIn(BaseModel):point_number:int=Field(ge=1);replicate_number:int=Field(ge=1,le=10);record_id:uuid.UUID;source:str=Field(default='READER',pattern='^(READER|MANUAL_LINK)$')
class DeleteRunIn(BaseModel):confirm_code:str;reason:str=Field(min_length=3,max_length=500)
def run(db,code):
 r=db.scalar(select(CalibrationRun).where(CalibrationRun.code==code))
 if not r:raise HTTPException(404,'Sessione non trovata')
 return r
def point(db,r,n):return db.scalar(select(CalibrationRunPoint).where(CalibrationRunPoint.run_id==r.id,CalibrationRunPoint.point_number==n))
def rec_dict(x):
 raw=x.raw_record or {};return {'id':str(x.id),'record_purpose':x.record_purpose,'study_code':x.study_code,'sample_code':x.sample_code,'captured_at':x.captured_at,'calibration_code':x.calibration_code,'calibration_analyte':x.calibration_analyte,'replicate_number':x.replicate_number,'optical_psa_score':x.optical_psa_score_0_4,'optical_zinc_score':x.optical_zinc_score_0_4,'image_status':x.image_storage_status,'image_filename':x.image_filename,'zinc_red_excess':x.zinc_red_excess,'psa_area_t_c_ratio':x.psa_area_t_c_ratio,'raw_record':raw}
@router.post('',status_code=201)
def create(x:RunIn,db:Session=Depends(get_db)):
 if db.scalar(select(CalibrationRun).where(CalibrationRun.code==x.code)):raise HTTPException(409,'Codice già esistente')
 r=CalibrationRun(**x.model_dump());db.add(r);db.commit();return x.model_dump()
@router.get('')
def list_runs(analyte:str|None=Query(None),run_status:str|None=Query(None),db:Session=Depends(get_db)):
 q=select(CalibrationRun).order_by(CalibrationRun.updated_at.desc())
 if analyte:q=q.where(CalibrationRun.analyte_mode==analyte)
 if run_status:q=q.where(CalibrationRun.status==run_status)
 output=[]
 for r in db.scalars(q):
  points_configured=db.scalar(select(func.count(CalibrationRunPoint.id)).where(CalibrationRunPoint.run_id==r.id)) or 0
  links_total=db.scalar(select(func.count(CalibrationRunAcquisition.id)).join(CalibrationRunPoint,CalibrationRunAcquisition.point_id==CalibrationRunPoint.id).where(CalibrationRunPoint.run_id==r.id)) or 0
  reader_links=db.scalar(select(func.count(CalibrationRunAcquisition.id)).join(CalibrationRunPoint,CalibrationRunAcquisition.point_id==CalibrationRunPoint.id).where(CalibrationRunPoint.run_id==r.id,CalibrationRunAcquisition.link_source=='READER')) or 0
  manual_links=links_total-reader_links
  output.append({'code':r.code,'analyte_mode':r.analyte_mode,'lot_id':r.lot_id,'total_points':r.total_points,'points_configured':points_configured,'default_replicates':r.default_replicates,'links_total':links_total,'reader_links':reader_links,'manual_links':manual_links,'status':r.status,'dataset_revision':r.dataset_revision,'dataset_hash':r.dataset_hash,'saved_at':r.saved_at,'created_at':r.created_at,'updated_at':r.updated_at})
 return output

@router.get('/{code}')
def get(code:str,db:Session=Depends(get_db)):
 r=run(db,code);pts=list(db.scalars(select(CalibrationRunPoint).where(CalibrationRunPoint.run_id==r.id).order_by(CalibrationRunPoint.point_number)));return {'code':r.code,'analyte_mode':r.analyte_mode,'lot_id':r.lot_id,'total_points':r.total_points,'default_replicates':r.default_replicates,'status':r.status,'points':[{'point_number':p.point_number,'replicates':p.replicates,'psa_concentration':p.psa_concentration,'zinc_concentration':p.zinc_concentration,'unit':p.unit,'external_code':p.external_code} for p in pts]}
@router.put('/{code}/points/{n}')
def save_point(code:str,n:int,x:PointIn,db:Session=Depends(get_db)):
 r=run(db,code);p=point(db,r,n) or CalibrationRunPoint(run_id=r.id,point_number=n)
 for k,v in x.model_dump().items():setattr(p,k,v)
 db.add(p);db.commit();return x.model_dump()
@router.get('/{code}/available-cal-records')
def available(code:str,include_other_sessions:bool=Query(False),include_research:bool=Query(False),db:Session=Depends(get_db)):
 r=run(db,code)
 linked=select(CalibrationRunAcquisition.record_id)
 purposes=['calibration']+(['research'] if include_research else [])
 q=select(TestRecord).where(TestRecord.record_purpose.in_(purposes),~TestRecord.id.in_(linked))
 if not include_other_sessions:
  q=q.where(or_(TestRecord.record_purpose=='research',TestRecord.calibration_code==code))
 q=q.where(or_(TestRecord.record_purpose=='research',TestRecord.calibration_analyte==r.analyte_mode)).order_by(TestRecord.captured_at.desc()).limit(500)
 return [rec_dict(x) for x in db.scalars(q)]
@router.get('/{code}/builder')
def builder(code:str,db:Session=Depends(get_db)):
 r=run(db,code);points=[]
 for n in range(1,r.total_points+1):
  p=point(db,r,n);cells=[]
  if p:
   for a in db.scalars(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.point_id==p.id).order_by(CalibrationRunAcquisition.replicate_number)):
    rec=db.get(TestRecord,a.record_id);cells.append({'replicate_number':a.replicate_number,'source':a.link_source,'linked_at':a.linked_at,'record':rec_dict(rec)})
  points.append({'point_number':n,'replicates':p.replicates if p else r.default_replicates,'psa_concentration':p.psa_concentration if p else None,'zinc_concentration':p.zinc_concentration if p else None,'unit':p.unit if p else 'ug/mL','external_code':p.external_code if p else None,'manual_score':p.manual_score if p else None,'cells':cells})
 return {'code':r.code,'analyte_mode':r.analyte_mode,'lot_id':r.lot_id,'total_points':r.total_points,'default_replicates':r.default_replicates,'status':r.status,'points':points}
@router.post('/{code}/link',status_code=201)
def link(code:str,x:LinkIn,db:Session=Depends(get_db)):
 r=run(db,code);p=point(db,r,x.point_number);rec=db.get(TestRecord,x.record_id)
 if not p:raise HTTPException(409,'Salva prima il punto')
 if not rec or rec.record_purpose not in {'calibration','research'}:raise HTTPException(409,'Record non compatibile')
 if rec.record_purpose=='calibration' and rec.calibration_analyte!=r.analyte_mode:raise HTTPException(409,'Analita non compatibile')
 if x.source=='READER' and rec.record_purpose!='calibration':raise HTTPException(409,'Il link READER richiede un record CAL')
 if db.scalar(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.point_id==p.id,CalibrationRunAcquisition.replicate_number==x.replicate_number)):raise HTTPException(409,'Cella già occupata')
 if db.scalar(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.record_id==rec.id)):raise HTTPException(409,'Record già associato')
 a=CalibrationRunAcquisition(point_id=p.id,replicate_number=x.replicate_number,record_id=rec.id,optical_psa_score=rec.optical_psa_score_0_4,optical_zinc_score=rec.optical_zinc_score_0_4,link_source=x.source);db.add(a);db.commit();return {'linked':True,'source':x.source}
@router.delete('/{code}/points/{n}/replicates/{replica}/link',status_code=204)
def unlink(code:str,n:int,replica:int,db:Session=Depends(get_db)):
 r=run(db,code);p=point(db,r,n)
 if not p:raise HTTPException(404,'Punto non trovato')
 a=db.scalar(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.point_id==p.id,CalibrationRunAcquisition.replicate_number==replica))
 if not a:raise HTTPException(404,'Collegamento non trovato')
 db.delete(a);db.commit()

@router.delete('/{code}')
def delete_run(code:str,payload:DeleteRunIn,db:Session=Depends(get_db)):
 r=run(db,code)
 if r.status!='DRAFT':raise HTTPException(409,'Solo le sessioni DRAFT possono essere eliminate')
 if payload.confirm_code!=code:raise HTTPException(409,'Codice di conferma non corrispondente')
 if (r.dataset_revision or 0)>0:raise HTTPException(409,'La sessione ha revisioni salvate: usare OBSOLETE, non eliminare')
 point_ids=select(CalibrationRunPoint.id).where(CalibrationRunPoint.run_id==r.id)
 links=db.scalar(select(func.count(CalibrationRunAcquisition.id)).where(CalibrationRunAcquisition.point_id.in_(point_ids))) or 0
 db.delete(r);db.commit()
 return {'deleted':True,'code':code,'links_removed':links,'records_preserved':True,'reason':payload.reason}

@router.post('/{code}/save-draft')
def save_draft(code:str,db:Session=Depends(get_db)):
 r=run(db,code);rows=[];missing=[]
 for n in range(1,r.total_points+1):
  p=db.scalar(select(CalibrationRunPoint).where(CalibrationRunPoint.run_id==r.id,CalibrationRunPoint.point_number==n))
  if not p:missing.append(f'P{n}: punto non configurato');continue
  concentration=p.psa_concentration if r.analyte_mode=='upsa' else p.zinc_concentration
  if concentration is None:missing.append(f'P{n}: concentrazione mancante')
  if p.manual_score is None:missing.append(f'P{n}: score mancante')
  links=list(db.scalars(select(CalibrationRunAcquisition).where(CalibrationRunAcquisition.point_id==p.id).order_by(CalibrationRunAcquisition.replicate_number)))
  if not links:missing.append(f'P{n}: nessuna replica collegata')
  rows.append({'point':n,'concentration':concentration,'unit':p.unit,'score':p.manual_score,'links':[{'replicate':x.replicate_number,'record_id':str(x.record_id),'source':x.link_source} for x in links]})
 if missing:raise HTTPException(409,{'message':'Dataset incompleto: bozza non salvata','missing':missing})
 snapshot={'code':r.code,'analyte':r.analyte_mode,'lot_id':str(r.lot_id) if r.lot_id else None,'points':rows}
 r.dataset_revision=(r.dataset_revision or 0)+1;r.dataset_hash=hashlib.sha256(json.dumps(snapshot,sort_keys=True,separators=(',',':')).encode()).hexdigest();r.saved_at=datetime.now(timezone.utc);r.status='DRAFT';db.add(r);db.commit()
 return {'saved':True,'status':r.status,'dataset_revision':r.dataset_revision,'dataset_hash':r.dataset_hash,'saved_at':r.saved_at}
