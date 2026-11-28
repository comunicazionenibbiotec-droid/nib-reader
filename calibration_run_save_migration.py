from sqlalchemy import text
from database import engine
def migrate_calibration_run_save_columns():
 if engine.dialect.name!='postgresql':return
 statements=["ALTER TABLE calibration_runs ADD COLUMN IF NOT EXISTS dataset_revision INTEGER NOT NULL DEFAULT 0","ALTER TABLE calibration_runs ADD COLUMN IF NOT EXISTS dataset_hash VARCHAR(64)","ALTER TABLE calibration_runs ADD COLUMN IF NOT EXISTS saved_at TIMESTAMPTZ"]
 with engine.begin() as c:
  for s in statements:c.execute(text(s))
 print('ZENPSA DB: calibration controlled save migration verified',flush=True)
