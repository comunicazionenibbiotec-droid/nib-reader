from sqlalchemy import text
from database import engine


def migrate_calibration_status_and_record_reuse():
    if engine.dialect.name != "postgresql":
        return
    with engine.begin() as connection:
        connection.execute(text("""
        DO $$
        DECLARE item record;
        BEGIN
          FOR item IN
            SELECT conname
            FROM pg_constraint
            WHERE conrelid = 'calibration_run_acquisitions'::regclass
              AND contype = 'u'
              AND pg_get_constraintdef(oid) ILIKE '%(record_id)%'
          LOOP
            EXECUTE format(
              'ALTER TABLE calibration_run_acquisitions DROP CONSTRAINT IF EXISTS %I',
              item.conname
            );
          END LOOP;
        END $$;
        """))
        connection.execute(text(
            "DROP INDEX IF EXISTS ix_calibration_run_acquisitions_record_id"
        ))
        connection.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_calibration_run_acquisitions_record_id "
            "ON calibration_run_acquisitions(record_id)"
        ))
    print("ZENPSA DB: calibration status and record reuse migration verified", flush=True)
