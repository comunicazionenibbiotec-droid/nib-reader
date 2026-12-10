"""Idempotent PostgreSQL migration. Run once under controlled deployment, after backup."""
from sqlalchemy import text
from database import engine

def upgrade():
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE calibration_run_points ADD COLUMN IF NOT EXISTS include_in_curve BOOLEAN NOT NULL DEFAULT TRUE"))
        conn.execute(text("ALTER TABLE calibration_run_points ADD COLUMN IF NOT EXISTS exclusion_reason VARCHAR(80)"))
        conn.execute(text("ALTER TABLE calibration_run_points ADD COLUMN IF NOT EXISTS exclusion_note TEXT"))
        conn.execute(text("UPDATE calibration_run_points SET include_in_curve = TRUE WHERE include_in_curve IS NULL"))

if __name__ == '__main__':
    upgrade()
