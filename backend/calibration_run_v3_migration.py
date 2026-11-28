from sqlalchemy import text
from database import engine

def migrate_calibration_runs_v3():
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE calibration_run_points ADD COLUMN IF NOT EXISTS manual_score INTEGER"))
        connection.execute(text("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_calibration_run_points_manual_score') THEN ALTER TABLE calibration_run_points ADD CONSTRAINT ck_calibration_run_points_manual_score CHECK (manual_score IS NULL OR manual_score BETWEEN 0 AND 4); END IF; END $$"))
    print("ZENPSA DB: calibration run v3 migration verified", flush=True)
