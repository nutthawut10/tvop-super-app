"""Run LMS v2 migrations against MySQL (uses .env SQLALCHEMY_DATABASE_URI)."""
import os
import sys
import time

from dotenv import load_dotenv

load_dotenv()


def main():
    uri = os.environ.get('SQLALCHEMY_DATABASE_URI')
    if not uri:
        print('SQLALCHEMY_DATABASE_URI not set')
        sys.exit(1)
    if 'mysql' not in uri.lower():
        print('This helper targets MySQL only.')
        sys.exit(1)

    from flask import Flask
    from sqlalchemy import create_engine, inspect
    from app.auto_migrate import _run_lms_v2_migrations, _db_flags

    class _Db:
        def __init__(self, engine):
            self.engine = engine

    engine = create_engine(uri, pool_pre_ping=True)
    db = _Db(engine)
    app = Flask(__name__)
    app.config['SQLALCHEMY_DATABASE_URI'] = uri
    flags = _db_flags(app)
    print('MySQL LMS v2 migration starting...')
    t0 = time.time()
    insp = inspect(engine)
    _run_lms_v2_migrations(insp, db, flags)
    print(f'Done in {time.time() - t0:.1f}s')
    insp = inspect(engine)
    for t in ['lms_path_enrollments', 'lms_question_bank']:
        print(t, 'OK' if t in insp.get_table_names() else 'MISSING')


if __name__ == '__main__':
    main()
