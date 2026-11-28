from sqlalchemy import text
from database import engine
def migrate_calibration_runs_v2():
 if engine.dialect.name!='postgresql':return
 statements=["ALTER TABLE calibration_run_acquisitions ADD COLUMN IF NOT EXISTS link_source VARCHAR(20) NOT NULL DEFAULT 'READER'","ALTER TABLE calibration_run_acquisitions ADD COLUMN IF NOT EXISTS linked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()","CREATE INDEX IF NOT EXISTS ix_calibration_run_acquisitions_record_id ON calibration_run_acquisitions (record_id)"]
 with engine.begin() as c:
  for s in statements:c.execute(text(s))
 print('ZENPSA DB: calibration run builder migration verified',flush=True)
