from sqlalchemy import text, inspect


def _db_flags(app):
    db_uri = app.config.get('SQLALCHEMY_DATABASE_URI', '').lower()
    return {
        'is_sqlite': 'sqlite' in db_uri,
        'is_postgresql': 'postgresql' in db_uri or 'postgres' in db_uri,
        'is_mysql': 'mysql' in db_uri or 'mariadb' in db_uri,
    }


def _bool_col_default(flags, default='0'):
    """Column default snippet for boolean/tinyint columns."""
    if flags['is_sqlite']:
        return f'BOOLEAN DEFAULT {default}'
    if flags.get('is_mysql'):
        return f'TINYINT(1) DEFAULT {default}'
    if flags['is_postgresql']:
        return f'BOOLEAN DEFAULT {"TRUE" if default in ("1", "true", "TRUE") else "FALSE"}'
    return f'BOOLEAN DEFAULT {default}'


def _int_pk(flags):
    if flags['is_sqlite']:
        return 'INTEGER PRIMARY KEY AUTOINCREMENT'
    return 'INT AUTO_INCREMENT PRIMARY KEY'


def _backfill_users_car_booker_phone(conn, flags):
    """Copy latest car_bookings.booker_phone into users.car_booker_phone (SQL-only)."""
    try:
        if flags['is_sqlite']:
            conn.execute(text("""
                UPDATE users
                SET car_booker_phone = (
                    SELECT SUBSTR(TRIM(cb.booker_phone), 1, 20)
                    FROM car_bookings cb
                    WHERE cb.user_id = users.id
                      AND cb.booker_phone IS NOT NULL
                      AND TRIM(cb.booker_phone) != ''
                    ORDER BY cb.id DESC
                    LIMIT 1
                )
                WHERE (car_booker_phone IS NULL OR TRIM(car_booker_phone) = '')
                  AND EXISTS (
                    SELECT 1 FROM car_bookings cb2
                    WHERE cb2.user_id = users.id
                      AND cb2.booker_phone IS NOT NULL
                      AND TRIM(cb2.booker_phone) != ''
                  )
            """))
        else:
            conn.execute(text("""
                UPDATE users u
                INNER JOIN (
                    SELECT cb.user_id, cb.booker_phone
                    FROM car_bookings cb
                    INNER JOIN (
                        SELECT user_id, MAX(id) AS max_id
                        FROM car_bookings
                        WHERE booker_phone IS NOT NULL AND TRIM(booker_phone) != ''
                        GROUP BY user_id
                    ) latest ON cb.id = latest.max_id
                ) src ON u.id = src.user_id
                SET u.car_booker_phone = LEFT(TRIM(src.booker_phone), 20)
                WHERE u.car_booker_phone IS NULL OR TRIM(u.car_booker_phone) = ''
            """))
        conn.commit()
    except Exception as e:
        print(f"car_booker_phone backfill warning (non-fatal): {e}")


def _named_unique_exists(inspector, table_name, name):
    """True if a unique constraint or unique index with this name already exists."""
    try:
        for uc in inspector.get_unique_constraints(table_name):
            if uc.get('name') == name:
                return True
    except Exception:
        pass
    try:
        for idx in inspector.get_indexes(table_name):
            if idx.get('name') == name and idx.get('unique'):
                return True
    except Exception:
        pass
    return False


def _dedupe_lms_certificates(conn):
    """Remove duplicate certificates, keeping the earliest row per user+course."""
    rows = conn.execute(text("""
        SELECT user_id, course_id, MIN(id) AS keep_id, COUNT(*) AS cnt
        FROM lms_certificates
        GROUP BY user_id, course_id
        HAVING COUNT(*) > 1
    """)).fetchall()
    removed = 0
    for row in rows:
        user_id, course_id, keep_id, cnt = row[0], row[1], row[2], row[3]
        result = conn.execute(
            text("""
                DELETE FROM lms_certificates
                WHERE user_id = :uid AND course_id = :cid AND id != :keep_id
            """),
            {'uid': user_id, 'cid': course_id, 'keep_id': keep_id},
        )
        removed += result.rowcount or max(0, cnt - 1)
    return removed


def _add_lms_cert_user_course_unique(conn, flags):
    """Add uq_lms_cert_user_course on existing lms_certificates table."""
    name = 'uq_lms_cert_user_course'
    if flags['is_sqlite']:
        conn.execute(text(
            f"CREATE UNIQUE INDEX IF NOT EXISTS {name} ON lms_certificates (user_id, course_id)"
        ))
    elif flags['is_postgresql']:
        conn.execute(text(f"""
            DO $$ BEGIN
                ALTER TABLE lms_certificates
                ADD CONSTRAINT {name} UNIQUE (user_id, course_id);
            EXCEPTION
                WHEN duplicate_object THEN NULL;
            END $$;
        """))
    else:
        try:
            conn.execute(text(
                f"ALTER TABLE lms_certificates ADD CONSTRAINT {name} UNIQUE (user_id, course_id)"
            ))
        except Exception as exc:
            msg = str(exc).lower()
            if 'duplicate' not in msg and 'already exists' not in msg and '1061' not in msg:
                raise


def run_auto_migrations(app, db):
    """
    Checks if necessary columns/tables exist and adds them if missing.
    Compatible with both SQLite and MySQL.
    """
    with app.app_context():
        try:
            inspector = inspect(db.engine)
            flags = _db_flags(app)
            is_sqlite = flags['is_sqlite']
            is_postgresql = flags['is_postgresql']

            if 'users' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('users')]
                
                # Check and Add 'email'
                if 'email' not in columns:
                    print("Migrating: Adding 'email' column...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR(120)"))
                            conn.execute(text("CREATE UNIQUE INDEX idx_users_email ON users(email)"))
                        else:
                            conn.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR(120) UNIQUE"))
                        conn.commit()
                        print("Added 'email' column.")

                # Check and Add 'ad_oid'
                if 'ad_oid' not in columns:
                    print("Migrating: Adding 'ad_oid' column...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE users ADD COLUMN ad_oid VARCHAR(64)"))
                            conn.execute(text("CREATE UNIQUE INDEX idx_users_ad_oid ON users(ad_oid)"))
                        else:
                            conn.execute(text("ALTER TABLE users ADD COLUMN ad_oid VARCHAR(64) UNIQUE"))
                        conn.commit()
                        print("Added 'ad_oid' column.")
                        
                # Check and Add 'oneid_account_id'
                if 'oneid_account_id' not in columns:
                    print("Migrating: Adding 'oneid_account_id' column...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE users ADD COLUMN oneid_account_id VARCHAR(64)"))
                            conn.execute(text("CREATE UNIQUE INDEX idx_users_oneid ON users(oneid_account_id)"))
                        else:
                            conn.execute(text("ALTER TABLE users ADD COLUMN oneid_account_id VARCHAR(64) UNIQUE"))
                        conn.commit()
                        print("Added 'oneid_account_id' column.")

                # Check and Add 'department'
                if 'department' not in columns:
                    print("Migrating: Adding 'department' column...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE users ADD COLUMN department VARCHAR(50) DEFAULT 'General' NOT NULL"))
                        else:
                            conn.execute(text("ALTER TABLE users ADD COLUMN department VARCHAR(50) NOT NULL DEFAULT 'General'"))
                        conn.commit()
                        print("Added 'department' column.")

                # Check and Add 'profile_picture'
                if 'profile_picture' not in columns:
                    print("Migrating: Adding 'profile_picture' column...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN profile_picture VARCHAR(200)"))
                        conn.commit()
                        print("Added 'profile_picture' column.")

                # Check and Add 'last_ad_sync'
                if 'last_ad_sync' not in columns:
                    print("Migrating: Adding 'last_ad_sync' column...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN last_ad_sync DATETIME"))
                        conn.commit()
                        print("Added 'last_ad_sync' column.")

            else:
                print("Table 'users' does not exist yet. Skipping user migration.")

            # --- LoginActivity table migration ---
            if 'login_activities' not in inspector.get_table_names():
                print("Migrating: Creating 'login_activities' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE login_activities (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                user_id INTEGER NOT NULL,
                                login_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                ip_address VARCHAR(50),
                                user_agent VARCHAR(300),
                                method VARCHAR(20) DEFAULT 'manual',
                                FOREIGN KEY (user_id) REFERENCES users(id)
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE login_activities (
                                id INT AUTO_INCREMENT PRIMARY KEY,
                                user_id INT NOT NULL,
                                login_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                ip_address VARCHAR(50),
                                user_agent VARCHAR(300),
                                method VARCHAR(20) DEFAULT 'manual',
                                FOREIGN KEY (user_id) REFERENCES users(id)
                            )
                        """))
                    conn.commit()
                    print("Created 'login_activities' table.")

            # --- SystemSetting table migration ---
            if 'system_settings' not in inspector.get_table_names():
                print("Migrating: Creating 'system_settings' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE system_settings (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                key VARCHAR(100) NOT NULL UNIQUE,
                                value VARCHAR(500) NOT NULL DEFAULT '',
                                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                            )
                        """))
                        conn.execute(text("INSERT INTO system_settings (key, value) VALUES ('auto_login_oneid', 'true')"))
                    else:
                        conn.execute(text("""
                            CREATE TABLE system_settings (
                                id INTEGER PRIMARY KEY AUTO_INCREMENT,
                                `key` VARCHAR(100) NOT NULL UNIQUE,
                                value VARCHAR(500) NOT NULL DEFAULT '',
                                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                            )
                        """))
                        conn.execute(text("INSERT INTO system_settings (`key`, value) VALUES ('auto_login_oneid', 'true')"))
                    conn.commit()
                    print("Created 'system_settings' table with defaults.")

            # --- AllowedDomain table migration ---
            if 'allowed_domains' not in inspector.get_table_names():
                print("Migrating: Creating 'allowed_domains' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE allowed_domains (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                domain VARCHAR(255) NOT NULL UNIQUE,
                                is_active BOOLEAN DEFAULT 1,
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE allowed_domains (
                                id INTEGER PRIMARY KEY AUTO_INCREMENT,
                                domain VARCHAR(255) NOT NULL UNIQUE,
                                is_active BOOLEAN DEFAULT 1,
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                            )
                        """))
                    conn.execute(text("INSERT INTO allowed_domains (domain, is_active) VALUES ('cook.co.th', 1)"))
                    conn.commit()
                    print("Created 'allowed_domains' table with default domain.")

            # --- AuditLog table migration ---
            if 'audit_logs' not in inspector.get_table_names():
                print("Migrating: Creating 'audit_logs' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE audit_logs (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                user_id INTEGER,
                                action VARCHAR(50) NOT NULL,
                                target_type VARCHAR(50),
                                target_id INTEGER,
                                details TEXT,
                                ip_address VARCHAR(45),
                                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                                FOREIGN KEY (user_id) REFERENCES users(id)
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE audit_logs (
                                id INTEGER PRIMARY KEY AUTO_INCREMENT,
                                user_id INTEGER,
                                action VARCHAR(50) NOT NULL,
                                target_type VARCHAR(50),
                                target_id INTEGER,
                                details TEXT,
                                ip_address VARCHAR(45),
                                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                                FOREIGN KEY (user_id) REFERENCES users(id)
                            )
                        """))
                    conn.commit()
                    print("Created 'audit_logs' table.")
                    
            # --- Car table migration ---
            if 'cars' not in inspector.get_table_names():
                print("Migrating: Creating 'cars' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE cars (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                registration VARCHAR(50) NOT NULL UNIQUE,
                                brand VARCHAR(50),
                                capacity INTEGER,
                                details TEXT,
                                is_active BOOLEAN DEFAULT 1
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE cars (
                                id INTEGER PRIMARY KEY AUTO_INCREMENT,
                                registration VARCHAR(50) NOT NULL UNIQUE,
                                brand VARCHAR(50),
                                capacity INTEGER,
                                details TEXT,
                                is_active BOOLEAN DEFAULT 1
                            )
                        """))
                    conn.commit()
                    print("Created 'cars' table.")

            # --- CarBooking table migration ---
            if 'car_bookings' not in inspector.get_table_names():
                print("Migrating: Creating 'car_bookings' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE car_bookings (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                user_id INTEGER NOT NULL,
                                car_id INTEGER,
                                title VARCHAR(150) NOT NULL,
                                purpose TEXT NOT NULL,
                                start_time DATETIME NOT NULL,
                                end_time DATETIME NOT NULL,
                                status VARCHAR(20) NOT NULL DEFAULT 'pending',
                                reason TEXT,
                                approver_id INTEGER,
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                FOREIGN KEY (user_id) REFERENCES users(id),
                                FOREIGN KEY (car_id) REFERENCES cars(id),
                                FOREIGN KEY (approver_id) REFERENCES users(id)
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE car_bookings (
                                id INTEGER PRIMARY KEY AUTO_INCREMENT,
                                user_id INTEGER NOT NULL,
                                car_id INTEGER,
                                title VARCHAR(150) NOT NULL,
                                purpose TEXT NOT NULL,
                                start_time DATETIME NOT NULL,
                                end_time DATETIME NOT NULL,
                                status VARCHAR(20) NOT NULL DEFAULT 'pending',
                                reason TEXT,
                                approver_id INTEGER,
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                                FOREIGN KEY (user_id) REFERENCES users(id),
                                FOREIGN KEY (car_id) REFERENCES cars(id),
                                FOREIGN KEY (approver_id) REFERENCES users(id)
                            )
                        """))
                    conn.commit()
                    print("Created 'car_bookings' table.")

            inspector = inspect(db.engine)
            if 'car_bookings' in inspector.get_table_names():
                column_info = inspector.get_columns('car_bookings')
                columns = [col['name'] for col in column_info]
                car_id_col = next((col for col in column_info if col['name'] == 'car_id'), None)
                if car_id_col and not car_id_col.get('nullable', True):
                    print("Migrating: Making car_bookings.car_id nullable...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            print("SQLite cannot drop NOT NULL in-place; please rebuild car_bookings if this DB was created with old schema.")
                        elif is_postgresql:
                            conn.execute(text("ALTER TABLE car_bookings ALTER COLUMN car_id DROP NOT NULL"))
                            conn.commit()
                            print("Updated car_id nullable.")
                        else:
                            conn.execute(text("ALTER TABLE car_bookings MODIFY car_id INTEGER NULL"))
                            conn.commit()
                            print("Updated car_id nullable.")
                if 'reason' not in columns:
                    print("Migrating: Adding 'reason' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN reason TEXT"))
                        conn.commit()
                        print("Added 'reason' column.")
                
                if 'driver_phone' not in columns:
                    print("Migrating: Adding 'driver_phone' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN driver_phone VARCHAR(20)"))
                        conn.commit()
                        print("Added 'driver_phone' column.")
                        
                if 'custom_car_detail' not in columns:
                    print("Migrating: Adding 'custom_car_detail' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN custom_car_detail VARCHAR(150)"))
                        conn.commit()
                        print("Added 'custom_car_detail' column.")
                        
                if 'booking_id' not in columns:
                    print("Migrating: Adding 'booking_id' column to car_bookings...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE car_bookings ADD COLUMN booking_id VARCHAR(30)"))
                            conn.execute(text("CREATE UNIQUE INDEX idx_car_bookings_booking_id ON car_bookings(booking_id)"))
                        else:
                            conn.execute(text("ALTER TABLE car_bookings ADD COLUMN booking_id VARCHAR(30) UNIQUE"))
                        conn.commit()
                        print("Added 'booking_id' column.")
                if 'external_hire_requested' not in columns:
                    print("Migrating: Adding 'external_hire_requested' column to car_bookings...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE car_bookings ADD COLUMN external_hire_requested BOOLEAN DEFAULT 0"))
                        elif is_postgresql:
                            conn.execute(text("ALTER TABLE car_bookings ADD COLUMN external_hire_requested BOOLEAN DEFAULT FALSE"))
                        else:
                            # MySQL / MariaDB และฐานอื่นที่ไม่ใช่ SQLite/PG ในโปรเจกต์นี้
                            conn.execute(text("ALTER TABLE car_bookings ADD COLUMN external_hire_requested TINYINT(1) DEFAULT 0"))
                        conn.commit()
                        print("Added 'external_hire_requested' column.")
                if 'cancel_if_no_tvop_driver' not in columns:
                    print("Migrating: Adding 'cancel_if_no_tvop_driver' column to car_bookings...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE car_bookings ADD COLUMN cancel_if_no_tvop_driver BOOLEAN DEFAULT 0"))
                        elif is_postgresql:
                            conn.execute(text("ALTER TABLE car_bookings ADD COLUMN cancel_if_no_tvop_driver BOOLEAN DEFAULT FALSE"))
                        else:
                            conn.execute(text("ALTER TABLE car_bookings ADD COLUMN cancel_if_no_tvop_driver TINYINT(1) DEFAULT 0"))
                        conn.commit()
                        print("Added 'cancel_if_no_tvop_driver' column.")
                if 'google_maps_link' not in columns:
                    print("Migrating: Adding 'google_maps_link' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN google_maps_link VARCHAR(512)"))
                        conn.commit()
                        print("Added 'google_maps_link' column.")
                if 'tvop_driver_choice' not in columns:
                    print("Migrating: Adding 'tvop_driver_choice' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN tvop_driver_choice VARCHAR(32)"))
                        conn.commit()
                        print("Added 'tvop_driver_choice' column.")
                if 'booker_phone' not in columns:
                    print("Migrating: Adding 'booker_phone' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN booker_phone VARCHAR(20)"))
                        conn.commit()
                        print("Added 'booker_phone' column.")
                if 'need_driver' not in columns:
                    print("Migrating: Adding 'need_driver' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text(
                            f"ALTER TABLE car_bookings ADD COLUMN need_driver {_bool_col_default(flags, '0')}"
                        ))
                        conn.commit()
                        print("Added 'need_driver' column.")
                if 'driver_name' not in columns:
                    print("Migrating: Adding 'driver_name' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN driver_name VARCHAR(100)"))
                        conn.commit()
                        print("Added 'driver_name' column.")
                if 'actual_start_time' not in columns:
                    print("Migrating: Adding 'actual_start_time' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN actual_start_time DATETIME"))
                        conn.commit()
                        print("Added 'actual_start_time' column.")
                if 'actual_end_time' not in columns:
                    print("Migrating: Adding 'actual_end_time' column to car_bookings...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE car_bookings ADD COLUMN actual_end_time DATETIME"))
                        conn.commit()
                        print("Added 'actual_end_time' column.")

                # Backfill users.car_booker_phone only after car_bookings.booker_phone exists
                cb_cols = [col['name'] for col in inspector.get_columns('car_bookings')]
                if 'booker_phone' in cb_cols and 'users' in inspector.get_table_names():
                    user_cols = [col['name'] for col in inspector.get_columns('users')]
                    if 'car_booker_phone' in user_cols:
                        print("Migrating: Backfilling users.car_booker_phone from car_bookings...")
                        with db.engine.connect() as conn:
                            _backfill_users_car_booker_phone(conn, flags)
                            print("Backfilled car_booker_phone on users (if any).")

            # --- Company drivers master table ---
            if 'company_drivers' not in inspector.get_table_names():
                print("Migrating: Creating 'company_drivers' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text(f"""
                            CREATE TABLE company_drivers (
                                id {_int_pk(flags)},
                                name VARCHAR(100) NOT NULL,
                                phone VARCHAR(20),
                                is_active {_bool_col_default(flags, '1')},
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                            )
                        """))
                    else:
                        conn.execute(text(f"""
                            CREATE TABLE company_drivers (
                                id {_int_pk(flags)},
                                name VARCHAR(100) NOT NULL,
                                phone VARCHAR(20),
                                is_active {_bool_col_default(flags, '1')},
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                            )
                        """))
                    conn.commit()
                    print("Created 'company_drivers' table.")

            # --- Notification table migration ---
            # --- Cars table columns migration ---
            if 'cars' in inspector.get_table_names():
                car_columns = [col['name'] for col in inspector.get_columns('cars')]
                if 'image_path' not in car_columns:
                    print("Migrating: Adding 'image_path' column to cars...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE cars ADD COLUMN image_path VARCHAR(255)"))
                        conn.commit()
                        print("Added 'image_path' column.")

            # --- Notification table migration ---
            if 'notifications' not in inspector.get_table_names():
                print("Migrating: Creating 'notifications' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE notifications (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                user_id INTEGER,
                                title VARCHAR(100) NOT NULL,
                                message TEXT NOT NULL,
                                is_read BOOLEAN DEFAULT 0,
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                link VARCHAR(255),
                                type VARCHAR(50) DEFAULT 'info',
                                FOREIGN KEY (user_id) REFERENCES users(id)
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE notifications (
                                id INTEGER PRIMARY KEY AUTO_INCREMENT,
                                user_id INTEGER,
                                title VARCHAR(100) NOT NULL,
                                message TEXT NOT NULL,
                                is_read BOOLEAN DEFAULT 0,
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                link VARCHAR(255),
                                type VARCHAR(50) DEFAULT 'info',
                                FOREIGN KEY (user_id) REFERENCES users(id)
                            )
                        """))
                    conn.commit()
                    print("Created 'notifications' table.")

            if 'notification_reads' not in inspector.get_table_names():
                print("Migrating: Creating 'notification_reads' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE notification_reads (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                notification_id INTEGER NOT NULL REFERENCES notifications(id),
                                user_id INTEGER NOT NULL REFERENCES users(id),
                                read_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                UNIQUE(notification_id, user_id)
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE notification_reads (
                                id INTEGER PRIMARY KEY AUTO_INCREMENT,
                                notification_id INTEGER NOT NULL,
                                user_id INTEGER NOT NULL,
                                read_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                FOREIGN KEY (notification_id) REFERENCES notifications(id),
                                FOREIGN KEY (user_id) REFERENCES users(id),
                                UNIQUE KEY uq_notif_read_user (notification_id, user_id)
                            )
                        """))
                    conn.commit()
                    print("Created 'notification_reads' table.")

            # --- App-specific admin permission columns migration ---
            if 'users' in inspector.get_table_names():
                columns = [col['name'] for col in inspector.get_columns('users')]
                if 'can_manage_oil' not in columns:
                    print("Migrating: Adding 'can_manage_oil' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_oil BOOLEAN DEFAULT 0"))
                        conn.commit()
                        print("Added 'can_manage_oil' column.")

                if 'can_manage_car' not in columns:
                    print("Migrating: Adding 'can_manage_car' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_car BOOLEAN DEFAULT 0"))
                        conn.commit()
                        print("Added 'can_manage_car' column.")

                if 'can_manage_lms' not in columns:
                    print("Migrating: Adding 'can_manage_lms' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_lms BOOLEAN DEFAULT 0"))
                        conn.commit()
                        print("Added 'can_manage_lms' column.")

                if 'can_manage_kaizen' not in columns:
                    print("Migrating: Adding 'can_manage_kaizen' column to users...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_kaizen BOOLEAN DEFAULT 0"))
                        else:
                            conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_kaizen TINYINT(1) DEFAULT 0"))
                        conn.commit()
                        print("Added 'can_manage_kaizen' column.")

                if 'can_manage_ai' not in columns:
                    print("Migrating: Adding 'can_manage_ai' column to users...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_ai BOOLEAN DEFAULT 0"))
                        else:
                            conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_ai TINYINT(1) DEFAULT 0"))
                        conn.commit()
                        print("Added 'can_manage_ai' column.")

                if 'can_manage_uniform' not in columns:
                    print("Migrating: Adding 'can_manage_uniform' column to users...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_uniform BOOLEAN DEFAULT 0"))
                        else:
                            conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_uniform TINYINT(1) DEFAULT 0"))
                        conn.commit()
                        print("Added 'can_manage_uniform' column.")

                if 'can_review_kaizen' not in columns:
                    print("Migrating: Adding 'can_review_kaizen' column to users...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE users ADD COLUMN can_review_kaizen BOOLEAN DEFAULT 0"))
                        else:
                            conn.execute(text("ALTER TABLE users ADD COLUMN can_review_kaizen TINYINT(1) DEFAULT 0"))
                        conn.commit()
                        print("Added 'can_review_kaizen' column.")

                if 'kaizen_supervisor_id' not in columns:
                    print("Migrating: Adding 'kaizen_supervisor_id' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN kaizen_supervisor_id INTEGER"))
                        conn.commit()
                        print("Added 'kaizen_supervisor_id' column.")

                if 'job_title' not in columns:
                    print("Migrating: Adding 'job_title' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN job_title VARCHAR(100)"))
                        conn.commit()
                        print("Added 'job_title' column.")

                if 'office_location' not in columns:
                    print("Migrating: Adding 'office_location' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN office_location VARCHAR(100)"))
                        conn.commit()
                        print("Added 'office_location' column.")

                if 'force_logout_at' not in columns:
                    print("Migrating: Adding 'force_logout_at' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN force_logout_at DATETIME"))
                        conn.commit()
                        print("Added 'force_logout_at' column.")

                if 'force_reauth' not in columns:
                    print("Migrating: Adding 'force_reauth' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN force_reauth BOOLEAN DEFAULT 0"))
                        conn.commit()
                        print("Added 'force_reauth' column.")

                if 'thai_name' not in columns:
                    print("Migrating: Adding 'thai_name' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN thai_name VARCHAR(100)"))
                        conn.commit()
                        print("Added 'thai_name' column.")

                if 'car_booker_phone' not in columns:
                    print("Migrating: Adding 'car_booker_phone' column to users...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE users ADD COLUMN car_booker_phone VARCHAR(20)"))
                        conn.commit()
                        print("Added 'car_booker_phone' column.")

                # Optional: translate names (disabled by default — blocks startup on large DBs)
                import os
                if os.environ.get('AUTO_MIGRATE_NAME_TRANSLATE', '').lower() in ('1', 'true', 'yes'):
                    try:
                        from app.models import User
                        users_without_thai = User.query.filter(
                            (User.thai_name.is_(None)) | (User.thai_name == '')
                        ).limit(200).all()
                        if users_without_thai:
                            print(f"Auto-translating up to {len(users_without_thai)} user names to Thai...")
                            from app.routes import translate_name_to_thai
                            translated = 0
                            for user in users_without_thai:
                                if user.name:
                                    result = translate_name_to_thai(user.name)
                                    if result:
                                        user.thai_name = result
                                        translated += 1
                            db.session.commit()
                            print(f"Auto-translated {translated}/{len(users_without_thai)} names to Thai.")
                    except Exception as e:
                        print(f"Auto-translate warning (non-fatal): {e}")

            # ============================================================
            # LMS Tables Auto-Migration
            # ============================================================

            # --- lms_categories ---
            if 'lms_categories' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_categories' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_categories (
                            id {pk},
                            name VARCHAR(100) NOT NULL UNIQUE,
                            description VARCHAR(255),
                            icon VARCHAR(50) DEFAULT 'fas fa-folder',
                            color VARCHAR(20) DEFAULT '#6366f1',
                            order_index INTEGER DEFAULT 0,
                            is_active BOOLEAN DEFAULT 1,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_categories' table.")

            # --- lms_courses ---
            if 'lms_courses' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_courses' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_courses (
                            id {pk},
                            title VARCHAR(200) NOT NULL,
                            description TEXT,
                            short_description VARCHAR(300),
                            thumbnail_url VARCHAR(500),
                            category_id INTEGER,
                            difficulty VARCHAR(20) DEFAULT 'beginner',
                            estimated_hours FLOAT DEFAULT 0,
                            is_published BOOLEAN DEFAULT 0,
                            is_featured BOOLEAN DEFAULT 0,
                            created_by INTEGER,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (category_id) REFERENCES lms_categories(id),
                            FOREIGN KEY (created_by) REFERENCES users(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_courses' table.")
            elif 'lms_courses' in inspector.get_table_names():
                course_cols = [c['name'] for c in inspector.get_columns('lms_courses')]
                with db.engine.connect() as conn:
                    if 'ac_mode' not in course_cols:
                        print("Migrating: Adding 'ac_mode' to lms_courses...")
                        conn.execute(text(
                            "ALTER TABLE lms_courses ADD COLUMN ac_mode VARCHAR(20) DEFAULT 'global'"
                        ))
                        conn.commit()
                        print("Added 'ac_mode' column.")
                    if 'ac_config_json' not in course_cols:
                        print("Migrating: Adding 'ac_config_json' to lms_courses...")
                        conn.execute(text(
                            "ALTER TABLE lms_courses ADD COLUMN ac_config_json TEXT"
                        ))
                        conn.commit()
                        print("Added 'ac_config_json' column.")
                    if 'lesson_access_mode' not in course_cols:
                        print("Migrating: Adding 'lesson_access_mode' to lms_courses...")
                        conn.execute(text(
                            "ALTER TABLE lms_courses ADD COLUMN lesson_access_mode VARCHAR(20) DEFAULT 'inherit'"
                        ))
                        conn.commit()
                        print("Added 'lesson_access_mode' column.")

            # --- lms_lessons ---
            if 'lms_lessons' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_lessons' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_lessons (
                            id {pk},
                            course_id INTEGER NOT NULL,
                            title VARCHAR(200) NOT NULL,
                            description TEXT,
                            video_url VARCHAR(500),
                            video_type VARCHAR(20) DEFAULT 'sharepoint',
                            duration_minutes INTEGER DEFAULT 0,
                            order_index INTEGER DEFAULT 0,
                            is_preview BOOLEAN DEFAULT 0,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (course_id) REFERENCES lms_courses(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_lessons' table.")

            # --- lms_enrollments ---
            if 'lms_enrollments' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_enrollments' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_enrollments (
                            id {pk},
                            user_id INTEGER NOT NULL,
                            course_id INTEGER NOT NULL,
                            enrolled_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            completed_at DATETIME,
                            status VARCHAR(20) DEFAULT 'in_progress',
                            enrollment_source VARCHAR(20) DEFAULT 'self',
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            FOREIGN KEY (course_id) REFERENCES lms_courses(id),
                            UNIQUE(user_id, course_id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_enrollments' table.")
            elif 'lms_enrollments' in inspector.get_table_names():
                enr_cols = [c['name'] for c in inspector.get_columns('lms_enrollments')]
                if 'enrollment_source' not in enr_cols:
                    print("Migrating: Adding 'enrollment_source' to lms_enrollments...")
                    with db.engine.connect() as conn:
                        conn.execute(text(
                            "ALTER TABLE lms_enrollments ADD COLUMN enrollment_source VARCHAR(20) DEFAULT 'self'"
                        ))
                        conn.commit()
                    print("Added 'enrollment_source' column.")

            # --- lms_progress ---
            if 'lms_progress' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_progress' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_progress (
                            id {pk},
                            user_id INTEGER NOT NULL,
                            lesson_id INTEGER NOT NULL,
                            last_position INTEGER DEFAULT 0,
                            max_position INTEGER DEFAULT 0,
                            watch_seconds INTEGER DEFAULT 0,
                            status VARCHAR(20) DEFAULT 'not_started',
                            started_at DATETIME,
                            completed_at DATETIME,
                            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            FOREIGN KEY (lesson_id) REFERENCES lms_lessons(id),
                            UNIQUE(user_id, lesson_id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_progress' table.")
            elif 'lms_progress' in inspector.get_table_names():
                prog_cols = [c['name'] for c in inspector.get_columns('lms_progress')]
                if 'watch_seconds' not in prog_cols:
                    print("Migrating: Adding 'watch_seconds' to lms_progress...")
                    with db.engine.connect() as conn:
                        conn.execute(text(
                            "ALTER TABLE lms_progress ADD COLUMN watch_seconds INTEGER DEFAULT 0"
                        ))
                        conn.commit()
                    print("Added 'watch_seconds' column.")

            # --- lms_certificates ---
            if 'lms_certificates' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_certificates' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_certificates (
                            id {pk},
                            user_id INTEGER NOT NULL,
                            course_id INTEGER NOT NULL,
                            cert_code VARCHAR(50) NOT NULL UNIQUE,
                            issue_date DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            FOREIGN KEY (course_id) REFERENCES lms_courses(id),
                            UNIQUE(user_id, course_id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_certificates' table.")
            elif 'lms_certificates' in inspector.get_table_names():
                cert_uq = 'uq_lms_cert_user_course'
                if not _named_unique_exists(inspector, 'lms_certificates', cert_uq):
                    print("Migrating: Enforcing unique lms_certificates (user_id, course_id)...")
                    with db.engine.connect() as conn:
                        removed = _dedupe_lms_certificates(conn)
                        if removed:
                            print(f"Removed {removed} duplicate certificate row(s).")
                        _add_lms_cert_user_course_unique(conn, flags)
                        conn.commit()
                    print(f"Added '{cert_uq}' unique constraint/index.")

            # --- lms_course_ratings ---
            if 'lms_course_ratings' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_course_ratings' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_course_ratings (
                            id {pk},
                            user_id INTEGER NOT NULL,
                            course_id INTEGER NOT NULL,
                            score INTEGER NOT NULL,
                            comment TEXT,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            FOREIGN KEY (course_id) REFERENCES lms_courses(id),
                            UNIQUE(user_id, course_id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_course_ratings' table.")

            # --- lms_badges ---
            if 'lms_badges' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_badges' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_badges (
                            id {pk},
                            name VARCHAR(100) NOT NULL,
                            description VARCHAR(255),
                            icon VARCHAR(50) DEFAULT 'fas fa-award',
                            color VARCHAR(20) DEFAULT '#f59e0b',
                            criteria_type VARCHAR(50) DEFAULT 'category_complete',
                            criteria_value VARCHAR(100),
                            is_active BOOLEAN DEFAULT 1,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_badges' table.")

            # --- lms_user_badges ---
            if 'lms_user_badges' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_user_badges' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_user_badges (
                            id {pk},
                            user_id INTEGER NOT NULL,
                            badge_id INTEGER NOT NULL,
                            earned_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            FOREIGN KEY (badge_id) REFERENCES lms_badges(id),
                            UNIQUE(user_id, badge_id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_user_badges' table.")

            # --- lms_learning_paths ---
            if 'lms_learning_paths' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_learning_paths' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_learning_paths (
                            id {pk},
                            title VARCHAR(200) NOT NULL,
                            description TEXT,
                            icon VARCHAR(50) DEFAULT 'fas fa-route',
                            color VARCHAR(20) DEFAULT '#8b5cf6',
                            is_published BOOLEAN DEFAULT 0,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_learning_paths' table.")

            # Add target_personal_classes to lms_learning_paths if missing
            if 'lms_learning_paths' in inspector.get_table_names():
                cols = [c['name'] for c in inspector.get_columns('lms_learning_paths')]
                if 'target_personal_classes' not in cols:
                    print("Migrating: Adding 'target_personal_classes' to lms_learning_paths...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE lms_learning_paths ADD COLUMN target_personal_classes TEXT"))
                        conn.commit()
                        print("Added 'target_personal_classes' column.")

            # --- lms_path_courses ---
            if 'lms_path_courses' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_path_courses' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_path_courses (
                            id {pk},
                            path_id INTEGER NOT NULL,
                            course_id INTEGER NOT NULL,
                            order_index INTEGER DEFAULT 0,
                            FOREIGN KEY (path_id) REFERENCES lms_learning_paths(id),
                            FOREIGN KEY (course_id) REFERENCES lms_courses(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_path_courses' table.")

            # --- lms_notifications ---
            if 'lms_notifications' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_notifications' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_notifications (
                            id {pk},
                            title VARCHAR(200) NOT NULL,
                            message TEXT NOT NULL,
                            type VARCHAR(30) DEFAULT 'info',
                            icon VARCHAR(50) DEFAULT 'fas fa-bell',
                            color VARCHAR(20) DEFAULT '#6366f1',
                            action_url VARCHAR(500),
                            target VARCHAR(20) DEFAULT 'all',
                            to_user_id INTEGER REFERENCES users(id),
                            created_by INTEGER REFERENCES users(id),
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            is_active BOOLEAN DEFAULT 1
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_notifications' table.")

            # --- lms_notification_reads ---
            if 'lms_notification_reads' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_notification_reads' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_notification_reads (
                            id {pk},
                            notification_id INTEGER NOT NULL REFERENCES lms_notifications(id),
                            user_id INTEGER NOT NULL REFERENCES users(id),
                            read_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            UNIQUE(notification_id, user_id)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_notification_reads' table.")

            # --- lms_settings ---
            if 'lms_settings' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_settings' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_settings (
                            id {pk},
                            `key` VARCHAR(100) NOT NULL UNIQUE,
                            value VARCHAR(500),
                            description VARCHAR(255),
                            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_settings' table.")

            # --- lms_quizzes ---
            if 'lms_quizzes' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_quizzes' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_quizzes (
                            id {pk},
                            course_id INTEGER NOT NULL REFERENCES lms_courses(id),
                            quiz_type VARCHAR(20) NOT NULL,
                            title VARCHAR(200) NOT NULL,
                            description TEXT,
                            time_limit_minutes INTEGER DEFAULT 0,
                            passing_score INTEGER DEFAULT 60,
                            max_attempts INTEGER DEFAULT 0,
                            is_active BOOLEAN DEFAULT TRUE,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            UNIQUE(course_id, quiz_type)
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_quizzes' table.")

            # --- lms_quiz_questions ---
            if 'lms_quiz_questions' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_quiz_questions' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_quiz_questions (
                            id {pk},
                            quiz_id INTEGER NOT NULL REFERENCES lms_quizzes(id),
                            question_text TEXT NOT NULL,
                            option_a VARCHAR(500) NOT NULL,
                            option_b VARCHAR(500) NOT NULL,
                            option_c VARCHAR(500) NOT NULL,
                            option_d VARCHAR(500) NOT NULL,
                            correct_answer VARCHAR(1) NOT NULL,
                            explanation TEXT,
                            order_index INTEGER DEFAULT 0
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_quiz_questions' table.")

            # --- lms_quiz_attempts ---
            if 'lms_quiz_attempts' not in inspector.get_table_names():
                print("Migrating: Creating 'lms_quiz_attempts' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE lms_quiz_attempts (
                            id {pk},
                            quiz_id INTEGER NOT NULL REFERENCES lms_quizzes(id),
                            user_id INTEGER NOT NULL REFERENCES users(id),
                            score INTEGER DEFAULT 0,
                            total_questions INTEGER DEFAULT 0,
                            score_percent FLOAT DEFAULT 0,
                            passed BOOLEAN DEFAULT FALSE,
                            answers_json TEXT,
                            started_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            completed_at DATETIME
                        )
                    """))
                    conn.commit()
                    print("Created 'lms_quiz_attempts' table.")

            # --- video_heartbeats (LMS anti-cheat) ---
            if 'video_heartbeats' not in inspector.get_table_names():
                print("Migrating: Creating 'video_heartbeats' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE video_heartbeats (
                            id {pk},
                            user_id INTEGER NOT NULL,
                            lesson_id INTEGER NOT NULL,
                            session_token VARCHAR(64) NOT NULL,
                            last_heartbeat_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            last_client_time FLOAT DEFAULT 0,
                            cheat_flags INTEGER DEFAULT 0,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            FOREIGN KEY (lesson_id) REFERENCES lms_lessons(id)
                        )
                    """))
                    try:
                        conn.execute(text(
                            "CREATE INDEX IF NOT EXISTS ix_video_heartbeats_session_token "
                            "ON video_heartbeats (session_token)"
                        ))
                    except Exception:
                        pass
                    conn.commit()
                print("Created 'video_heartbeats' table.")

            # --- lms_quizzes: add new columns ---
            if 'lms_quizzes' in inspector.get_table_names():
                quiz_cols = [c['name'] for c in inspector.get_columns('lms_quizzes')]
                if 'is_required' not in quiz_cols:
                    print("Migrating: Adding 'is_required' to lms_quizzes...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE lms_quizzes ADD COLUMN is_required BOOLEAN DEFAULT 1"))
                        conn.commit()
                    print("Added 'is_required' column.")
                if 'randomize_mode' not in quiz_cols:
                    print("Migrating: Adding 'randomize_mode' to lms_quizzes...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE lms_quizzes ADD COLUMN randomize_mode VARCHAR(20) DEFAULT 'none'"))
                        conn.commit()
                    print("Added 'randomize_mode' column.")

            # ============================================================
            # Oil Sales Tables Auto-Migration
            # ============================================================

            # --- oil_products ---
            if 'oil_products' not in inspector.get_table_names():
                print("Migrating: Creating 'oil_products' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE oil_products (
                            id {pk},
                            name VARCHAR(100) NOT NULL,
                            description VARCHAR(255),
                            price_per_bottle FLOAT NOT NULL DEFAULT 0,
                            price_per_box FLOAT NOT NULL DEFAULT 0,
                            bottles_per_box INTEGER DEFAULT 12,
                            image_url VARCHAR(500),
                            is_active BOOLEAN DEFAULT 1,
                            order_index INTEGER DEFAULT 0,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        )
                    """))
                    # Seed default products
                    conn.execute(text("INSERT INTO oil_products (name, description, price_per_bottle, price_per_box, bottles_per_box, order_index) VALUES ('น้ำมันถั่วเหลือง', 'น้ำมันถั่วเหลืองคุณภาพดี ขนาด 1 ลิตร', 45, 480, 12, 1)"))
                    conn.execute(text("INSERT INTO oil_products (name, description, price_per_bottle, price_per_box, bottles_per_box, order_index) VALUES ('น้ำมันทานตะวัน', 'น้ำมันทานตะวันคุณภาพดี ขนาด 1 ลิตร', 50, 540, 12, 2)"))
                    conn.execute(text("INSERT INTO oil_products (name, description, price_per_bottle, price_per_box, bottles_per_box, order_index) VALUES ('น้ำมันคาโนล่า', 'น้ำมันคาโนล่า (ผสมถั่วเหลือง) ขนาด 1 ลิตร', 55, 600, 12, 3)"))
                    conn.commit()
                    print("Created 'oil_products' table with default products.")

            # --- oil_sales_periods ---
            if 'oil_sales_periods' not in inspector.get_table_names():
                print("Migrating: Creating 'oil_sales_periods' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE oil_sales_periods (
                            id {pk},
                            title VARCHAR(100) NOT NULL,
                            start_date DATETIME NOT NULL,
                            end_date DATETIME NOT NULL,
                            month_year VARCHAR(7) NOT NULL,
                            is_active BOOLEAN DEFAULT 1,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        )
                    """))
                    # Seed a default active period for current month
                    conn.execute(text("INSERT INTO oil_sales_periods (title, start_date, end_date, month_year) VALUES ('มีนาคม 2569', '2026-03-01', '2026-03-31', '2026-03')"))
                    conn.commit()
                    print("Created 'oil_sales_periods' table with default period.")

            # --- oil_sales_orders ---
            if 'oil_sales_orders' not in inspector.get_table_names():
                print("Migrating: Creating 'oil_sales_orders' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    ts_update = "DEFAULT CURRENT_TIMESTAMP" if is_sqlite else "DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"
                    conn.execute(text(f"""
                        CREATE TABLE oil_sales_orders (
                            id {pk},
                            order_no VARCHAR(30) NOT NULL UNIQUE,
                            user_id INTEGER NOT NULL,
                            period_id INTEGER,
                            status VARCHAR(20) NOT NULL DEFAULT 'pending',
                            total_amount FLOAT DEFAULT 0,
                            payment_ref VARCHAR(100),
                            paid_at DATETIME,
                            paid_confirmed_by INTEGER,
                            received_at DATETIME,
                            received_confirmed_by INTEGER,
                            cancelled_at DATETIME,
                            cancel_reason VARCHAR(255),
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            updated_at DATETIME {ts_update},
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            FOREIGN KEY (period_id) REFERENCES oil_sales_periods(id),
                            FOREIGN KEY (paid_confirmed_by) REFERENCES users(id),
                            FOREIGN KEY (received_confirmed_by) REFERENCES users(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'oil_sales_orders' table.")

            # --- oil_sales_order_items ---
            if 'oil_sales_order_items' not in inspector.get_table_names():
                print("Migrating: Creating 'oil_sales_order_items' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INTEGER PRIMARY KEY AUTO_INCREMENT"
                    conn.execute(text(f"""
                        CREATE TABLE oil_sales_order_items (
                            id {pk},
                            order_id INTEGER NOT NULL,
                            product_id INTEGER NOT NULL,
                            quantity_bottles INTEGER DEFAULT 0,
                            quantity_boxes INTEGER DEFAULT 0,
                            unit_price FLOAT DEFAULT 0,
                            subtotal FLOAT DEFAULT 0,
                            FOREIGN KEY (order_id) REFERENCES oil_sales_orders(id),
                            FOREIGN KEY (product_id) REFERENCES oil_products(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'oil_sales_order_items' table.")

            # --- Add missing columns to existing oil_sales tables ---
            # qr_image_path on oil_sales_periods
            if 'oil_sales_periods' in inspector.get_table_names():
                existing_cols = [c['name'] for c in inspector.get_columns('oil_sales_periods')]
                if 'qr_image_path' not in existing_cols:
                    print("Migrating: Adding 'qr_image_path' to oil_sales_periods...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_periods ADD COLUMN qr_image_path VARCHAR(500)"))
                        conn.commit()
                    print("Added 'qr_image_path' column.")

            # slip_image_path, cancelled_at, cancel_reason on oil_sales_orders
            if 'oil_sales_orders' in inspector.get_table_names():
                existing_cols = [c['name'] for c in inspector.get_columns('oil_sales_orders')]
                if 'slip_image_path' not in existing_cols:
                    print("Migrating: Adding 'slip_image_path' to oil_sales_orders...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN slip_image_path VARCHAR(500)"))
                        conn.commit()
                    print("Added 'slip_image_path' column.")
                if 'cancelled_at' not in existing_cols:
                    print("Migrating: Adding 'cancelled_at' to oil_sales_orders...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN cancelled_at DATETIME"))
                        conn.commit()
                    print("Added 'cancelled_at' column.")
                if 'cancel_reason' not in existing_cols:
                    print("Migrating: Adding 'cancel_reason' to oil_sales_orders...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN cancel_reason VARCHAR(255)"))
                        conn.commit()
                    print("Added 'cancel_reason' column.")
                if 'pickup_token' not in existing_cols:
                    print("Migrating: Adding 'pickup_token' to oil_sales_orders...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN pickup_token VARCHAR(64)"))
                        try:
                            conn.execute(text("CREATE UNIQUE INDEX idx_oil_sales_pickup_token ON oil_sales_orders(pickup_token)"))
                        except Exception:
                            pass  # Index may already exist or not supported
                        conn.commit()
                    print("Added 'pickup_token' column.")
                if 'pickup_token_expires' not in existing_cols:
                    print("Migrating: Adding 'pickup_token_expires' to oil_sales_orders...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN pickup_token_expires DATETIME"))
                        conn.commit()
                    print("Added 'pickup_token_expires' column.")
                if 'pickup_round_id' not in existing_cols:
                    print("Migrating: Adding 'pickup_round_id' to oil_sales_orders...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN pickup_round_id INTEGER"))
                        conn.commit()
                    print("Added 'pickup_round_id' column.")
                if 'package_id' not in existing_cols:
                    print("Migrating: Adding 'package_id' to oil_sales_orders...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN package_id INTEGER"))
                        conn.commit()
                    print("Added 'package_id' column.")
                if 'received_confirmed_by_staff' not in existing_cols:
                    print("Migrating: Adding 'received_confirmed_by_staff' to oil_sales_orders...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN received_confirmed_by_staff VARCHAR(100)"))
                        conn.commit()
                    print("Added 'received_confirmed_by_staff' column.")

            # ── oil_pickup_rounds table ──
            existing_tables = inspector.get_table_names()
            if 'oil_pickup_rounds' in existing_tables:
                # Check if old schema (has pickup_date but not pickup_start_date)
                cols = [c['name'] for c in inspector.get_columns('oil_pickup_rounds')]
                if 'pickup_date' in cols and 'pickup_start_date' not in cols:
                    print("Migrating: Recreating 'oil_pickup_rounds' with date range columns...")
                    with db.engine.connect() as conn:
                        conn.execute(text("DROP TABLE IF EXISTS oil_pickup_rounds"))
                        conn.commit()
                    existing_tables = []  # force recreation

            if 'oil_pickup_rounds' not in existing_tables:
                print("Migrating: Creating 'oil_pickup_rounds' table...")
                with db.engine.connect() as conn:
                    conn.execute(text("""
                        CREATE TABLE oil_pickup_rounds (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            period_id INTEGER,
                            title VARCHAR(100) NOT NULL,
                            pickup_start_date DATE NOT NULL,
                            pickup_end_date DATE NOT NULL,
                            start_time VARCHAR(5) NOT NULL DEFAULT '08:00',
                            end_time VARCHAR(5) NOT NULL DEFAULT '16:00',
                            location VARCHAR(200) DEFAULT '',
                            max_slots INTEGER DEFAULT 0,
                            is_active BOOLEAN DEFAULT 1,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (period_id) REFERENCES oil_sales_periods(id)
                        )
                    """) if is_sqlite else text("""
                        CREATE TABLE oil_pickup_rounds (
                            id INT AUTO_INCREMENT PRIMARY KEY,
                            period_id INT,
                            title VARCHAR(100) NOT NULL,
                            pickup_start_date DATE NOT NULL,
                            pickup_end_date DATE NOT NULL,
                            start_time VARCHAR(5) NOT NULL DEFAULT '08:00',
                            end_time VARCHAR(5) NOT NULL DEFAULT '16:00',
                            location VARCHAR(200) DEFAULT '',
                            max_slots INT DEFAULT 0,
                            is_active TINYINT(1) DEFAULT 1,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (period_id) REFERENCES oil_sales_periods(id)
                        )
                    """))
                    conn.commit()
                print("Created 'oil_pickup_rounds' table.")

            # ── oil_products: auto_lock_qty column ──
            if 'oil_products' in inspector.get_table_names():
                oil_prod_cols = [col['name'] for col in inspector.get_columns('oil_products')]
                if 'auto_lock_qty' not in oil_prod_cols:
                    print("Migrating: Adding 'auto_lock_qty' to oil_products...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE oil_products ADD COLUMN auto_lock_qty BOOLEAN DEFAULT 1"))
                        else:
                            conn.execute(text("ALTER TABLE oil_products ADD COLUMN auto_lock_qty TINYINT(1) DEFAULT 1"))
                        conn.commit()
                    print("Added 'auto_lock_qty' column.")

                if 'is_selling' not in oil_prod_cols:
                    print("Migrating: Adding 'is_selling' to oil_products...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE oil_products ADD COLUMN is_selling BOOLEAN DEFAULT 1"))
                        else:
                            conn.execute(text("ALTER TABLE oil_products ADD COLUMN is_selling TINYINT(1) DEFAULT 1"))
                        conn.commit()
                    print("Added 'is_selling' column.")

                if 'bottle_size' not in oil_prod_cols:
                    print("Migrating: Adding 'bottle_size' to oil_products...")
                    with db.engine.connect() as conn:
                        if is_sqlite:
                            conn.execute(text("ALTER TABLE oil_products ADD COLUMN bottle_size VARCHAR(50) DEFAULT '1 ลิตร'"))
                        else:
                            conn.execute(text("ALTER TABLE oil_products ADD COLUMN bottle_size VARCHAR(50) DEFAULT '1 ลิตร'"))
                        conn.commit()
                    print("Added 'bottle_size' column.")

            # ─── oil_product_variants table ───
            if 'oil_product_variants' not in existing_tables:
                print("Migrating: Creating 'oil_product_variants' table...")
                with db.engine.connect() as conn:
                    if is_sqlite:
                        conn.execute(text("""
                            CREATE TABLE oil_product_variants (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                product_id INTEGER NOT NULL REFERENCES oil_products(id),
                                size_label VARCHAR(50) NOT NULL,
                                price_per_bottle FLOAT NOT NULL DEFAULT 0,
                                price_per_box FLOAT NOT NULL DEFAULT 0,
                                is_default BOOLEAN DEFAULT 0,
                                order_index INTEGER DEFAULT 0
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE oil_product_variants (
                                id INT AUTO_INCREMENT PRIMARY KEY,
                                product_id INT NOT NULL,
                                size_label VARCHAR(50) NOT NULL,
                                price_per_bottle FLOAT NOT NULL DEFAULT 0,
                                price_per_box FLOAT NOT NULL DEFAULT 0,
                                is_default TINYINT(1) DEFAULT 0,
                                order_index INT DEFAULT 0,
                                FOREIGN KEY (product_id) REFERENCES oil_products(id)
                            )
                        """))
                    conn.commit()
                print("Created 'oil_product_variants' table.")

            # ─── oil_sales_order_items: variant_id, size_label ───
            if 'oil_sales_order_items' in existing_tables:
                oi_cols = [col['name'] for col in inspector.get_columns('oil_sales_order_items')]
                if 'variant_id' not in oi_cols:
                    print("Migrating: Adding 'variant_id' to oil_sales_order_items...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_order_items ADD COLUMN variant_id INTEGER"))
                        conn.commit()
                    print("Added 'variant_id' column.")
                if 'size_label' not in oi_cols:
                    print("Migrating: Adding 'size_label' to oil_sales_order_items...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_sales_order_items ADD COLUMN size_label VARCHAR(50)"))
                        conn.commit()
                    print("Added 'size_label' column.")

            # ─── oil_products: locked_variant_id ───
            if 'oil_products' in existing_tables:
                op_cols2 = [col['name'] for col in inspector.get_columns('oil_products')]
                if 'locked_variant_id' not in op_cols2:
                    print("Migrating: Adding 'locked_variant_id' to oil_products...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE oil_products ADD COLUMN locked_variant_id INTEGER"))
                        conn.commit()
                    print("Added 'locked_variant_id' column.")

            # ─── Fix oil_products.image_url: strip absolute URL prefix ───
            # Previously image_url stored url_for('static') result (e.g. '/static/uploads/...' or '/scan/static/uploads/...')
            # Now we store only the relative path (e.g. 'uploads/products/...')
            if 'oil_products' in existing_tables:
                with db.engine.connect() as conn:
                    rows = conn.execute(text("SELECT id, image_url FROM oil_products WHERE image_url IS NOT NULL AND image_url != ''")).fetchall()
                    fixed = 0
                    for row in rows:
                        url = row[1]
                        if url and '/static/' in url:
                            # Strip everything up to and including '/static/'
                            new_path = url.split('/static/', 1)[1]
                            conn.execute(text("UPDATE oil_products SET image_url = :path WHERE id = :id"), {'path': new_path, 'id': row[0]})
                            fixed += 1
                    if fixed:
                        conn.commit()
                        print(f"Fixed {fixed} oil_products image_url paths (stripped /static/ prefix).")
            # ============================================================
            # User Favorites Table
            # ============================================================
            if 'user_favorites' not in inspector.get_table_names():
                print("Migrating: Creating 'user_favorites' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INT AUTO_INCREMENT PRIMARY KEY"
                    conn.execute(text(f"""
                        CREATE TABLE user_favorites (
                            id {pk},
                            user_id INTEGER NOT NULL,
                            service_id VARCHAR(50) NOT NULL,
                            service_name VARCHAR(100),
                            service_icon VARCHAR(100),
                            service_color VARCHAR(20),
                            service_url VARCHAR(200),
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            UNIQUE(user_id, service_id)
                        )
                    """))
                    conn.commit()
                    print("Created 'user_favorites' table.")
            else:
                fav_cols = [c['name'] for c in inspector.get_columns('user_favorites')]
                if 'service_logo' not in fav_cols:
                    print("Migrating: Adding user_favorites.service_logo...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE user_favorites ADD COLUMN service_logo VARCHAR(500)"))
                        conn.commit()
                url_cols = [c['name'] for c in inspector.get_columns('user_favorites')]
                if 'service_url' in url_cols:
                    col_info = next(c for c in inspector.get_columns('user_favorites') if c['name'] == 'service_url')
                    col_type = str(col_info.get('type', '')).lower()
                    if '200' in col_type or col_type.endswith('(200)'):
                        print("Migrating: Widening user_favorites.service_url to VARCHAR(500)...")
                        with db.engine.connect() as conn:
                            if is_sqlite:
                                pass
                            else:
                                conn.execute(text("ALTER TABLE user_favorites MODIFY service_url VARCHAR(500)"))
                                conn.commit()
            # ═══ app_feedbacks table ═══
            if 'app_feedbacks' not in inspector.get_table_names():
                print("Migrating: Creating 'app_feedbacks' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INT AUTO_INCREMENT PRIMARY KEY"
                    conn.execute(text(f"""
                        CREATE TABLE app_feedbacks (
                            id {pk},
                            user_id INTEGER NOT NULL,
                            app_name VARCHAR(30) NOT NULL,
                            rating INTEGER NOT NULL,
                            comment TEXT,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'app_feedbacks' table.")

            # ═══ feedback_rounds table ═══
            if 'feedback_rounds' not in inspector.get_table_names():
                print("Migrating: Creating 'feedback_rounds' table...")
                with db.engine.connect() as conn:
                    pk = "INTEGER PRIMARY KEY AUTOINCREMENT" if is_sqlite else "INT AUTO_INCREMENT PRIMARY KEY"
                    conn.execute(text(f"""
                        CREATE TABLE feedback_rounds (
                            id {pk},
                            name VARCHAR(100) NOT NULL,
                            start_date DATE,
                            end_date DATE,
                            is_active BOOLEAN DEFAULT 1,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        )
                    """))
                    conn.commit()
                    print("Created 'feedback_rounds' table.")

            # ═══ app_feedbacks: add round_id column ═══
            if 'app_feedbacks' in inspector.get_table_names():
                cols = [c['name'] for c in inspector.get_columns('app_feedbacks')]
                if 'round_id' not in cols:
                    print("Migrating: Adding 'round_id' to app_feedbacks...")
                    with db.engine.connect() as conn:
                        conn.execute(text("ALTER TABLE app_feedbacks ADD COLUMN round_id INTEGER"))
                        conn.commit()
                    print("Added 'round_id' column.")

            # ============================================================
            # Kaizen Tables Auto-Migration
            # ============================================================

            # --- kaizen_categories ---
            if 'kaizen_categories' not in inspector.get_table_names():
                print("Migrating: Creating 'kaizen_categories' table...")
                with db.engine.connect() as conn:
                    pk = _int_pk(flags)
                    conn.execute(text(f"""
                        CREATE TABLE kaizen_categories (
                            id {pk},
                            name VARCHAR(100) NOT NULL UNIQUE,
                            description VARCHAR(255),
                            icon VARCHAR(50) DEFAULT 'fas fa-lightbulb',
                            color VARCHAR(20) DEFAULT '#10b981',
                            order_index INTEGER DEFAULT 0,
                            is_active BOOLEAN DEFAULT 1,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                        )
                    """))
                    conn.commit()
                    print("Created 'kaizen_categories' table.")

            # Seed default categories if empty
            if 'kaizen_categories' in inspector.get_table_names():
                with db.engine.connect() as conn:
                    count = conn.execute(text("SELECT COUNT(*) FROM kaizen_categories")).scalar() or 0
                    if count == 0:
                        defaults = [
                            ('5S / ความสะอาด', 'fas fa-broom', '#10b981'),
                            ('Safety / ความปลอดภัย', 'fas fa-hard-hat', '#ef4444'),
                            ('Quality / คุณภาพ', 'fas fa-check-circle', '#3b82f6'),
                            ('Efficiency / ประสิทธิภาพ', 'fas fa-tachometer-alt', '#f59e0b'),
                            ('Cost / ลดต้นทุน', 'fas fa-piggy-bank', '#8b5cf6'),
                            ('Environment / สิ่งแวดล้อม', 'fas fa-leaf', '#22c55e'),
                            ('Other / อื่นๆ', 'fas fa-folder-open', '#64748b'),
                        ]
                        for idx, (name, icon, color) in enumerate(defaults):
                            conn.execute(text(
                                "INSERT INTO kaizen_categories (name, icon, color, order_index) VALUES (:name, :icon, :color, :idx)"
                            ), {'name': name, 'icon': icon, 'color': color, 'idx': idx})
                        conn.commit()
                        print("Seeded default kaizen categories.")

            # --- kaizen_submissions ---
            if 'kaizen_submissions' not in inspector.get_table_names():
                print("Migrating: Creating 'kaizen_submissions' table...")
                with db.engine.connect() as conn:
                    pk = _int_pk(flags)
                    ts_update = "DEFAULT CURRENT_TIMESTAMP" if is_sqlite else "DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"
                    conn.execute(text(f"""
                        CREATE TABLE kaizen_submissions (
                            id {pk},
                            code VARCHAR(30) NOT NULL UNIQUE,
                            user_id INTEGER NOT NULL,
                            category_id INTEGER,
                            title VARCHAR(200) NOT NULL,
                            location VARCHAR(100),
                            submitter_department VARCHAR(100),
                            submitter_position VARCHAR(100),
                            problem_date DATE,
                            problem_statement TEXT,
                            root_cause TEXT,
                            waste_type VARCHAR(255),
                            improvement_desc TEXT,
                            expected_result TEXT,
                            actual_result TEXT,
                            status VARCHAR(20) DEFAULT 'pending',
                            points INTEGER DEFAULT 0,
                            admin_comment TEXT,
                            rejection_reason TEXT,
                            reviewer_id INTEGER,
                            reviewed_at DATETIME,
                            implemented_at DATETIME,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            updated_at DATETIME {ts_update},
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            FOREIGN KEY (category_id) REFERENCES kaizen_categories(id),
                            FOREIGN KEY (reviewer_id) REFERENCES users(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'kaizen_submissions' table.")
                inspector = inspect(db.engine)

            # --- kaizen_photos ---
            if 'kaizen_photos' not in inspector.get_table_names():
                print("Migrating: Creating 'kaizen_photos' table...")
                with db.engine.connect() as conn:
                    pk = _int_pk(flags)
                    conn.execute(text(f"""
                        CREATE TABLE kaizen_photos (
                            id {pk},
                            submission_id INTEGER NOT NULL,
                            photo_type VARCHAR(20) DEFAULT 'extra',
                            file_path VARCHAR(500) NOT NULL,
                            uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (submission_id) REFERENCES kaizen_submissions(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'kaizen_photos' table.")

            # --- kaizen_attachments ---
            if 'kaizen_attachments' not in inspector.get_table_names():
                print("Migrating: Creating 'kaizen_attachments' table...")
                with db.engine.connect() as conn:
                    pk = _int_pk(flags)
                    conn.execute(text(f"""
                        CREATE TABLE kaizen_attachments (
                            id {pk},
                            submission_id INTEGER NOT NULL,
                            file_path VARCHAR(500) NOT NULL,
                            original_name VARCHAR(255),
                            uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (submission_id) REFERENCES kaizen_submissions(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'kaizen_attachments' table.")

            # --- kaizen_votes ---
            if 'kaizen_votes' not in inspector.get_table_names():
                print("Migrating: Creating 'kaizen_votes' table...")
                with db.engine.connect() as conn:
                    pk = _int_pk(flags)
                    uq = "UNIQUE(submission_id, user_id)" if is_sqlite else "UNIQUE KEY uq_kaizen_vote (submission_id, user_id)"
                    conn.execute(text(f"""
                        CREATE TABLE kaizen_votes (
                            id {pk},
                            submission_id INTEGER NOT NULL,
                            user_id INTEGER NOT NULL,
                            reaction_type VARCHAR(10) DEFAULT 'like',
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (submission_id) REFERENCES kaizen_submissions(id),
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            {uq}
                        )
                    """))
                    conn.commit()
                    print("Created 'kaizen_votes' table.")
                inspector = inspect(db.engine)

            if 'kaizen_votes' in inspector.get_table_names():
                kv_cols = [c['name'] for c in inspector.get_columns('kaizen_votes')]
                with db.engine.connect() as conn:
                    _add_col_if_missing(
                        conn, 'kaizen_votes', 'reaction_type',
                        "reaction_type VARCHAR(10) DEFAULT 'like'", kv_cols, flags
                    )

            if 'kaizen_comments' not in inspector.get_table_names():
                print("Migrating: Creating 'kaizen_comments' table...")
                with db.engine.connect() as conn:
                    pk = _int_pk(flags)
                    conn.execute(text(f"""
                        CREATE TABLE kaizen_comments (
                            id {pk},
                            submission_id INTEGER NOT NULL,
                            user_id INTEGER NOT NULL,
                            body TEXT NOT NULL,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            updated_at DATETIME,
                            FOREIGN KEY (submission_id) REFERENCES kaizen_submissions(id),
                            FOREIGN KEY (user_id) REFERENCES users(id)
                        )
                    """))
                    conn.commit()
                    print("Created 'kaizen_comments' table.")
                inspector = inspect(db.engine)

            if 'kaizen_comments' in inspector.get_table_names():
                kc_cols = [c['name'] for c in inspector.get_columns('kaizen_comments')]
                with db.engine.connect() as conn:
                    _add_col_if_missing(
                        conn, 'kaizen_comments', 'updated_at',
                        'updated_at DATETIME', kc_cols, flags
                    )

            # Re-inspect after table creation so column migrations see new tables
            inspector = inspect(db.engine)

            # --- Future-proof columns for kaizen tables ---
            if 'kaizen_submissions' in inspector.get_table_names():
                kz_cols = [c['name'] for c in inspector.get_columns('kaizen_submissions')]
                kz_new_cols = [
                    ('rejection_reason', 'rejection_reason TEXT'),
                    ('submitter_department', 'submitter_department VARCHAR(100)'),
                    ('submitter_position', 'submitter_position VARCHAR(100)'),
                    ('problem_date', 'problem_date DATE'),
                    ('root_cause', 'root_cause TEXT'),
                    ('waste_type', 'waste_type VARCHAR(255)'),
                    ('assigned_supervisor_id', 'assigned_supervisor_id INTEGER'),
                    ('supervisor_id', 'supervisor_id INTEGER'),
                    ('supervisor_comment', 'supervisor_comment TEXT'),
                    ('supervisor_reviewed_at', 'supervisor_reviewed_at DATETIME'),
                    ('draft_step', 'draft_step INTEGER'),
                    ('self_assessment_scores', 'self_assessment_scores TEXT'),
                    ('admin_score_breakdown', 'admin_score_breakdown TEXT'),
                    ('is_pinned', 'is_pinned BOOLEAN DEFAULT 0'),
                    ('pinned_at', 'pinned_at DATETIME'),
                    ('pinned_by_id', 'pinned_by_id INTEGER'),
                ]
                with db.engine.connect() as conn:
                    for col_name, col_def in kz_new_cols:
                        _add_col_if_missing(conn, 'kaizen_submissions', col_name, col_def, kz_cols, flags)
                        if col_name not in kz_cols:
                            kz_cols.append(col_name)

                if flags.get('is_mysql'):
                    try:
                        with db.engine.connect() as conn:
                            conn.execute(text(
                                "ALTER TABLE kaizen_submissions MODIFY waste_type VARCHAR(255)"
                            ))
                            conn.commit()
                    except Exception as mig_err:
                        print(f"Kaizen waste_type widen note: {mig_err}")

                # Migrate legacy pending → pending_admin (skip supervisor step for old records)
                if 'kaizen_submissions' in inspector.get_table_names():
                    try:
                        with db.engine.connect() as conn:
                            conn.execute(text(
                                "UPDATE kaizen_submissions SET status = 'pending_admin' "
                                "WHERE status = 'pending' AND (assigned_supervisor_id IS NULL OR assigned_supervisor_id = '')"
                            ))
                            conn.commit()
                    except Exception as mig_err:
                        print(f"Kaizen status migration note: {mig_err}")

                try:
                    _backfill_kaizen_benefit_scores(db)
                except Exception as bf_err:
                    db.session.rollback()
                    print(f"Kaizen benefit scores backfill note: {bf_err}")

            if 'kaizen_workflow_steps' not in inspector.get_table_names():
                print("Migrating: Creating 'kaizen_workflow_steps' table...")
                with db.engine.connect() as conn:
                    if flags.get('is_mysql'):
                        conn.execute(text("""
                            CREATE TABLE kaizen_workflow_steps (
                                id INT AUTO_INCREMENT PRIMARY KEY,
                                submission_id INT NOT NULL,
                                step_type VARCHAR(30) NOT NULL,
                                action VARCHAR(30) NOT NULL,
                                actor_id INT,
                                assignee_id INT,
                                comment TEXT,
                                started_at DATETIME NOT NULL,
                                completed_at DATETIME,
                                duration_seconds INT,
                                meta_json TEXT,
                                FOREIGN KEY (submission_id) REFERENCES kaizen_submissions(id),
                                FOREIGN KEY (actor_id) REFERENCES users(id),
                                FOREIGN KEY (assignee_id) REFERENCES users(id)
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE kaizen_workflow_steps (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                submission_id INTEGER NOT NULL,
                                step_type VARCHAR(30) NOT NULL,
                                action VARCHAR(30) NOT NULL,
                                actor_id INTEGER,
                                assignee_id INTEGER,
                                comment TEXT,
                                started_at DATETIME NOT NULL,
                                completed_at DATETIME,
                                duration_seconds INTEGER,
                                meta_json TEXT,
                                FOREIGN KEY (submission_id) REFERENCES kaizen_submissions(id),
                                FOREIGN KEY (actor_id) REFERENCES users(id),
                                FOREIGN KEY (assignee_id) REFERENCES users(id)
                            )
                        """))
                    conn.commit()
                    print("Created 'kaizen_workflow_steps' table.")

            if 'kaizen_submission_assignees' not in inspector.get_table_names():
                print("Migrating: Creating 'kaizen_submission_assignees' table...")
                with db.engine.connect() as conn:
                    if flags.get('is_mysql'):
                        conn.execute(text("""
                            CREATE TABLE kaizen_submission_assignees (
                                id INT AUTO_INCREMENT PRIMARY KEY,
                                submission_id INT NOT NULL,
                                user_id INT NOT NULL,
                                assigned_by_id INT,
                                assigned_at DATETIME,
                                reviewed_at DATETIME,
                                review_action VARCHAR(20),
                                is_active TINYINT(1) DEFAULT 1,
                                FOREIGN KEY (submission_id) REFERENCES kaizen_submissions(id),
                                FOREIGN KEY (user_id) REFERENCES users(id),
                                FOREIGN KEY (assigned_by_id) REFERENCES users(id),
                                UNIQUE (submission_id, user_id)
                            )
                        """))
                    else:
                        conn.execute(text("""
                            CREATE TABLE kaizen_submission_assignees (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                submission_id INTEGER NOT NULL,
                                user_id INTEGER NOT NULL,
                                assigned_by_id INTEGER,
                                assigned_at DATETIME,
                                reviewed_at DATETIME,
                                review_action VARCHAR(20),
                                is_active BOOLEAN DEFAULT 1,
                                FOREIGN KEY (submission_id) REFERENCES kaizen_submissions(id),
                                FOREIGN KEY (user_id) REFERENCES users(id),
                                FOREIGN KEY (assigned_by_id) REFERENCES users(id),
                                UNIQUE (submission_id, user_id)
                            )
                        """))
                    conn.commit()
                    print("Created 'kaizen_submission_assignees' table.")

            # Backfill assignees from legacy assigned_supervisor_id
            if 'kaizen_submission_assignees' in inspector.get_table_names():
                try:
                    from app.models import KaizenSubmission, KaizenSubmissionAssignee
                    subs = KaizenSubmission.query.filter(
                        KaizenSubmission.assigned_supervisor_id.isnot(None)
                    ).all()
                    for sub in subs:
                        exists = KaizenSubmissionAssignee.query.filter_by(
                            submission_id=sub.id,
                            user_id=sub.assigned_supervisor_id,
                        ).first()
                        if not exists:
                            db.session.add(KaizenSubmissionAssignee(
                                submission_id=sub.id,
                                user_id=sub.assigned_supervisor_id,
                                is_active=True,
                            ))
                    db.session.commit()
                except Exception as bf_err:
                    db.session.rollback()
                    print(f"Assignee backfill note: {bf_err}")

            # Recruitment column must exist before later seeds query User.
            _run_recruit_migrations(inspector, db, flags)
            # --- LMS extensions (v2 features) ---
            _run_lms_v2_migrations(inspector, db, flags)
            _run_ai_chat_migrations(inspector, db, flags)
            _run_uniform_migrations(inspector, db, flags)
            _run_skill_migrations(inspector, db, flags)

        except Exception as e:
            print(f"Auto-migration failed: {e}")


def _backfill_kaizen_benefit_scores(db):
    """Upgrade legacy self_assessment_scores to multi-topic JSON {topics, details, topic}."""
    import json
    from app.models import KaizenSubmission
    from app import kaizen_scoring as kz_score

    rows = KaizenSubmission.query.filter(
        KaizenSubmission.self_assessment_scores.isnot(None),
        KaizenSubmission.self_assessment_scores != '',
    ).all()
    updated = 0
    for row in rows:
        raw = (row.self_assessment_scores or '').strip()
        if not raw:
            continue
        if raw.startswith('{'):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and isinstance(parsed.get('topics'), list):
                    continue
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        payload = kz_score.payload_from_storage(raw)
        new_raw = kz_score.topic_to_storage(payload)
        if new_raw and new_raw != raw:
            row.self_assessment_scores = new_raw
            updated += 1
    if updated:
        db.session.commit()
        print(f"Migrating: Normalized {updated} kaizen benefit score row(s) to multi-topic JSON.")


def _add_col_if_missing(conn, table, col_name, col_def, existing_cols, flags=None):
    if col_name not in existing_cols:
        print(f"Migrating: Adding '{col_name}' to {table}...")
        if flags and flags.get('is_mysql'):
            try:
                conn.execute(text('SET SESSION lock_wait_timeout = 30'))
            except Exception:
                pass
        base_sql = f"ALTER TABLE {table} ADD COLUMN {col_def}"
        attempts = [base_sql]
        if flags and flags.get('is_mysql'):
            attempts.insert(0, base_sql + ", ALGORITHM=INSTANT, LOCK=NONE")
        added = False
        last_err = None
        for sql in attempts:
            try:
                conn.execute(text(sql))
                conn.commit()
                added = True
                break
            except Exception as exc:
                last_err = exc
                msg = str(exc).lower()
                if 'duplicate' in msg or 'already exists' in msg or '1060' in msg:
                    existing_cols.append(col_name)
                    print(f"Column '{col_name}' already exists on {table}.")
                    return
                if 'lock wait timeout' in msg or '1205' in msg:
                    print(f"WARNING: {table}.{col_name} skipped — table locked (stop app, run migrate_lms_mysql.py)")
                    return
                conn.rollback()
        if not added:
            print(f"WARNING: Failed to add {table}.{col_name}: {last_err}")
            return
        existing_cols.append(col_name)
        print(f"Added '{col_name}' to {table}.")


def _widen_lms_quiz_type(conn, inspector, flags):
    """Ensure quiz_type fits lesson_{id} values (model uses VARCHAR(30))."""
    if 'lms_quizzes' not in inspector.get_table_names():
        return
    cols = inspector.get_columns('lms_quizzes')
    qt = next((c for c in cols if c.get('name') == 'quiz_type'), None)
    if not qt:
        return
    type_str = str(qt.get('type', '')).lower()
    length = getattr(qt.get('type'), 'length', None)
    if length is None and 'varchar(' in type_str:
        try:
            length = int(type_str.split('varchar(')[1].split(')')[0])
        except (IndexError, ValueError):
            length = None
    if length is not None and length >= 30:
        return
    print("Migrating: Widening lms_quizzes.quiz_type to VARCHAR(30)...")
    if flags['is_sqlite']:
        print("SQLite: quiz_type width left unchanged (lesson ids fit in 20 chars).")
        return
    conn.execute(text("ALTER TABLE lms_quizzes MODIFY quiz_type VARCHAR(30) NOT NULL"))
    conn.commit()
    print("Widened lms_quizzes.quiz_type to VARCHAR(30).")


def _run_lms_v2_migrations(inspector, db, flags):
    """Migrations for LMS extended features."""
    is_sqlite = flags['is_sqlite']
    pk = _int_pk(flags)
    bool_def = _bool_col_default(flags, '0')
    int_type = 'INTEGER' if is_sqlite else 'INT'
    tables = inspector.get_table_names()

    with db.engine.connect() as conn:
        if flags.get('is_mysql'):
            try:
                conn.execute(text('SET SESSION lock_wait_timeout = 120'))
                conn.commit()
            except Exception:
                pass

    if 'users' in tables:
        ucols = [c['name'] for c in inspector.get_columns('users')]
        with db.engine.connect() as conn:
            _add_col_if_missing(conn, 'users', 'lms_sub_role', "lms_sub_role VARCHAR(30)", ucols, flags)
            _add_col_if_missing(conn, 'users', 'leaderboard_opt_out', f"leaderboard_opt_out {bool_def}", ucols, flags)

    if 'lms_courses' in tables:
        ccols = [c['name'] for c in inspector.get_columns('lms_courses')]
        with db.engine.connect() as conn:
            for col, defn in [
                ('is_mandatory', f'is_mandatory {bool_def}'),
                ('is_archived', f'is_archived {bool_def}'),
                ('prerequisite_course_id', f'prerequisite_course_id {int_type}'),
                ('preview_token', 'preview_token VARCHAR(64)'),
                ('scheduled_publish_at', 'scheduled_publish_at DATETIME'),
                ('mandatory_targets_json', 'mandatory_targets_json TEXT'),
            ]:
                _add_col_if_missing(conn, 'lms_courses', col, defn, ccols, flags)

    if 'lms_enrollments' in tables:
        ecols = [c['name'] for c in inspector.get_columns('lms_enrollments')]
        with db.engine.connect() as conn:
            _add_col_if_missing(conn, 'lms_enrollments', 'due_date', 'due_date DATETIME', ecols, flags)

    if 'lms_progress' in tables:
        pcols = [c['name'] for c in inspector.get_columns('lms_progress')]
        with db.engine.connect() as conn:
            _add_col_if_missing(conn, 'lms_progress', 'link_opened_at', 'link_opened_at DATETIME', pcols, flags)

    if 'lms_lessons' in tables:
        lcols = [c['name'] for c in inspector.get_columns('lms_lessons')]
        with db.engine.connect() as conn:
            for col, defn in [
                ('content_type', "content_type VARCHAR(20) DEFAULT 'video'"),
                ('article_body', 'article_body TEXT'),
                ('document_path', 'document_path VARCHAR(500)'),
                ('external_url', 'external_url VARCHAR(500)'),
                ('resources_json', 'resources_json TEXT'),
                ('checklist_json', 'checklist_json TEXT'),
                ('video_duration_seconds', f'video_duration_seconds {int_type}'),
                ('thumbnail_url', 'thumbnail_url VARCHAR(500)'),
            ]:
                _add_col_if_missing(conn, 'lms_lessons', col, defn, lcols, flags)

    if 'lms_quizzes' in tables:
        qcols = [c['name'] for c in inspector.get_columns('lms_quizzes')]
        with db.engine.connect() as conn:
            _add_col_if_missing(conn, 'lms_quizzes', 'lesson_id', f'lesson_id {int_type}', qcols, flags)
            _widen_lms_quiz_type(conn, inspector, flags)

    if 'lms_quiz_questions' in tables:
        qqcols = [c['name'] for c in inspector.get_columns('lms_quiz_questions')]
        with db.engine.connect() as conn:
            for col, defn in [
                ('question_type', "question_type VARCHAR(20) DEFAULT 'mc_single'"),
                ('correct_answers_json', 'correct_answers_json TEXT'),
                ('bank_category', 'bank_category VARCHAR(100)'),
            ]:
                _add_col_if_missing(conn, 'lms_quiz_questions', col, defn, qqcols, flags)

    if flags['is_sqlite']:
        uq_inline = lambda n, cols: f'UNIQUE({cols})'
    else:
        uq_inline = lambda n, cols: f'UNIQUE KEY {n} ({cols})'

    new_tables = {
        'lms_path_enrollments': f"""
            CREATE TABLE lms_path_enrollments (
                id {pk}, user_id {int_type} NOT NULL, path_id {int_type} NOT NULL,
                enrolled_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                completed_at DATETIME, status VARCHAR(20) DEFAULT 'in_progress',
                {uq_inline('uq_path_enrollment', 'user_id, path_id')}
            )""",
        'lms_path_certificates': f"""
            CREATE TABLE lms_path_certificates (
                id {pk}, user_id {int_type} NOT NULL, path_id {int_type} NOT NULL,
                cert_code VARCHAR(50) NOT NULL,
                issue_date DATETIME DEFAULT CURRENT_TIMESTAMP,
                {uq_inline('uq_path_cert_user', 'user_id, path_id')},
                {uq_inline('uq_path_cert_code', 'cert_code')}
            )""",
        'lms_discussions': f"""
            CREATE TABLE lms_discussions (
                id {pk}, course_id {int_type} NOT NULL, user_id {int_type} NOT NULL,
                lesson_id {int_type}, title VARCHAR(300) NOT NULL, body TEXT NOT NULL,
                is_pinned {bool_def}, is_resolved {bool_def},
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
        'lms_discussion_replies': f"""
            CREATE TABLE lms_discussion_replies (
                id {pk}, thread_id {int_type} NOT NULL, user_id {int_type} NOT NULL,
                body TEXT NOT NULL, is_instructor {bool_def},
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
        'lms_course_versions': f"""
            CREATE TABLE lms_course_versions (
                id {pk}, course_id {int_type} NOT NULL, version_num {int_type} NOT NULL,
                snapshot_json TEXT NOT NULL, created_by {int_type},
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
        'lms_anticheat_events': f"""
            CREATE TABLE lms_anticheat_events (
                id {pk}, user_id {int_type} NOT NULL, course_id {int_type}, lesson_id {int_type},
                event_type VARCHAR(50) NOT NULL, details_json TEXT,
                severity VARCHAR(20) DEFAULT 'warning',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
        'lms_proctor_sessions': f"""
            CREATE TABLE lms_proctor_sessions (
                id {pk}, user_id {int_type} NOT NULL, lesson_id {int_type} NOT NULL,
                device_fingerprint VARCHAR(128), ip_address VARCHAR(45),
                verify_photo_path VARCHAR(500), fullscreen_ok {bool_def},
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
        'lms_question_bank': f"""
            CREATE TABLE lms_question_bank (
                id {pk}, category VARCHAR(100), question_text TEXT NOT NULL,
                question_type VARCHAR(20) DEFAULT 'mc_single',
                option_a VARCHAR(500) NOT NULL, option_b VARCHAR(500) NOT NULL,
                option_c VARCHAR(500), option_d VARCHAR(500),
                correct_answer VARCHAR(10) NOT NULL, correct_answers_json TEXT,
                explanation TEXT, created_by {int_type},
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )""",
    }
    for tname, sql in new_tables.items():
        if tname not in tables:
            print(f"Migrating: Creating '{tname}' table...")
            with db.engine.connect() as conn:
                conn.execute(text(sql))
                conn.commit()
            print(f"Created '{tname}' table.")

    # Question bank v2 — topics + course link
    if 'lms_question_topics' not in tables:
        print("Migrating: Creating 'lms_question_topics' table...")
        with db.engine.connect() as conn:
            active_def = 'is_active TINYINT(1) DEFAULT 1' if flags.get('is_mysql') else (
                'is_active BOOLEAN DEFAULT 1' if is_sqlite else 'is_active BOOLEAN DEFAULT TRUE')
            conn.execute(text(f"""
                CREATE TABLE lms_question_topics (
                    id {pk}, course_id {int_type},
                    name VARCHAR(100) NOT NULL, description VARCHAR(255),
                    color VARCHAR(20) DEFAULT '#6366f1',
                    order_index {int_type} DEFAULT 0,
                    {active_def},
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.commit()
        print("Created 'lms_question_topics' table.")

    if 'lms_question_bank' in tables:
        bcols = [c['name'] for c in inspector.get_columns('lms_question_bank')]
        with db.engine.connect() as conn:
            _add_col_if_missing(conn, 'lms_question_bank', 'course_id', f'course_id {int_type}', bcols, flags)
            _add_col_if_missing(conn, 'lms_question_bank', 'topic_id', f'topic_id {int_type}', bcols, flags)

    if 'lms_quiz_questions' in tables:
        qqcols = [c['name'] for c in inspector.get_columns('lms_quiz_questions')]
        with db.engine.connect() as conn:
            _add_col_if_missing(conn, 'lms_quiz_questions', 'bank_item_id', f'bank_item_id {int_type}', qqcols, flags)


def _run_ai_chat_migrations(inspector, db, flags):
    """Create AI chatbot tables and seed default sources/prompts."""
    is_sqlite = flags['is_sqlite']
    pk = _int_pk(flags)
    bool_def = _bool_col_default(flags, '0')
    bool_true = _bool_col_default(flags, '1')
    int_type = 'INTEGER' if is_sqlite else 'INT'
    long_text = 'TEXT' if is_sqlite else 'LONGTEXT'
    tables = inspector.get_table_names()

    new_tables = {
        'ai_chat_settings': f"""
            CREATE TABLE ai_chat_settings (
                id {pk},
                setting_key VARCHAR(100) NOT NULL UNIQUE,
                value {long_text} NOT NULL,
                updated_at DATETIME,
                updated_by {int_type}
            )""",
        'ai_data_sources': f"""
            CREATE TABLE ai_data_sources (
                id {pk},
                source_key VARCHAR(50) NOT NULL UNIQUE,
                display_name VARCHAR(120) NOT NULL,
                description VARCHAR(300),
                is_enabled {bool_true},
                classification VARCHAR(30) DEFAULT 'internal',
                access_scope VARCHAR(30) DEFAULT 'owner',
                mask_pii {bool_true},
                allow_aggregates {bool_def},
                updated_at DATETIME
            )""",
        'ai_knowledge_docs': f"""
            CREATE TABLE ai_knowledge_docs (
                id {pk},
                title VARCHAR(255) NOT NULL,
                original_filename VARCHAR(255) NOT NULL,
                stored_path VARCHAR(500) NOT NULL,
                file_ext VARCHAR(20),
                mime_type VARCHAR(120),
                file_size {int_type} DEFAULT 0,
                category VARCHAR(80),
                classification VARCHAR(30) DEFAULT 'internal',
                access_scope VARCHAR(30) DEFAULT 'all',
                department VARCHAR(80),
                status VARCHAR(20) DEFAULT 'processing',
                error_message VARCHAR(500),
                chunk_count {int_type} DEFAULT 0,
                version {int_type} DEFAULT 1,
                retention_until DATETIME,
                uploaded_by {int_type},
                created_at DATETIME,
                updated_at DATETIME,
                published_at DATETIME
            )""",
        'ai_knowledge_chunks': f"""
            CREATE TABLE ai_knowledge_chunks (
                id {pk},
                doc_id {int_type} NOT NULL,
                chunk_index {int_type} DEFAULT 0,
                content {long_text} NOT NULL,
                token_count {int_type} DEFAULT 0,
                page_hint VARCHAR(80)
            )""",
        'ai_conversations': f"""
            CREATE TABLE ai_conversations (
                id {pk},
                user_id {int_type} NOT NULL,
                title VARCHAR(200),
                is_archived {bool_def},
                created_at DATETIME,
                updated_at DATETIME,
                last_message_at DATETIME
            )""",
        'ai_messages': f"""
            CREATE TABLE ai_messages (
                id {pk},
                conversation_id {int_type} NOT NULL,
                role VARCHAR(20) NOT NULL,
                content {long_text} NOT NULL,
                sources_json {long_text},
                provider VARCHAR(40),
                model VARCHAR(80),
                prompt_tokens {int_type} DEFAULT 0,
                completion_tokens {int_type} DEFAULT 0,
                latency_ms {int_type} DEFAULT 0,
                created_at DATETIME
            )""",
        'ai_message_feedback': f"""
            CREATE TABLE ai_message_feedback (
                id {pk},
                message_id {int_type} NOT NULL UNIQUE,
                user_id {int_type} NOT NULL,
                rating {int_type} NOT NULL,
                comment VARCHAR(500),
                created_at DATETIME
            )""",
        'ai_governance_events': f"""
            CREATE TABLE ai_governance_events (
                id {pk},
                user_id {int_type},
                event_type VARCHAR(50) NOT NULL,
                source_key VARCHAR(50),
                classification VARCHAR(30),
                details {long_text},
                ip_address VARCHAR(45),
                created_at DATETIME
            )""",
        'ai_suggested_prompts': f"""
            CREATE TABLE ai_suggested_prompts (
                id {pk},
                text VARCHAR(255) NOT NULL,
                icon VARCHAR(50) DEFAULT 'fa-comment',
                sort_order {int_type} DEFAULT 0,
                is_active {bool_true}
            )""",
        'ai_action_drafts': f"""
            CREATE TABLE ai_action_drafts (
                id {pk},
                user_id {int_type} NOT NULL,
                conversation_id {int_type} NOT NULL,
                message_id {int_type},
                action_key VARCHAR(40) NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'collecting',
                token VARCHAR(64) NOT NULL,
                payload_json {long_text},
                result_json {long_text},
                created_at DATETIME,
                updated_at DATETIME
            )""",
        'ai_play_topics': f"""
            CREATE TABLE ai_play_topics (
                id {pk},
                slug VARCHAR(40) NOT NULL UNIQUE,
                title VARCHAR(120) NOT NULL,
                is_enabled {bool_true},
                sort_order {int_type} DEFAULT 100,
                is_fallback {bool_def},
                use_developer_profile {bool_def},
                keywords {long_text},
                aliases {long_text},
                subject_name VARCHAR(120) NOT NULL,
                subject_detail VARCHAR(300),
                angles {long_text},
                instruction {long_text},
                created_at DATETIME,
                updated_at DATETIME
            )""",
    }

    if is_sqlite:
        pass  # setting_key is not a reserved word

    for tname, sql in new_tables.items():
        if tname not in tables:
            print(f"Migrating: Creating '{tname}' table...")
            with db.engine.connect() as conn:
                conn.execute(text(sql))
                conn.commit()
            print(f"Created '{tname}' table.")

    # Indexes
    tables = inspector.get_table_names()
    with db.engine.connect() as conn:
        try:
            if flags['is_sqlite']:
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_chunks_doc ON ai_knowledge_chunks (doc_id)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_conv_user ON ai_conversations (user_id)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_msg_conv ON ai_messages (conversation_id)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_gov_created ON ai_governance_events (created_at)"))
                conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_act_conv ON ai_action_drafts (conversation_id)"))
            else:
                try:
                    conn.execute(text("CREATE INDEX ix_ai_chunks_doc ON ai_knowledge_chunks (doc_id)"))
                except Exception:
                    pass
                try:
                    conn.execute(text("CREATE INDEX ix_ai_conv_user ON ai_conversations (user_id)"))
                except Exception:
                    pass
                try:
                    conn.execute(text("CREATE INDEX ix_ai_msg_conv ON ai_messages (conversation_id)"))
                except Exception:
                    pass
                try:
                    conn.execute(text("CREATE INDEX ix_ai_gov_created ON ai_governance_events (created_at)"))
                except Exception:
                    pass
                try:
                    conn.execute(text("CREATE INDEX ix_ai_act_conv ON ai_action_drafts (conversation_id)"))
                except Exception:
                    pass
            conn.commit()
        except Exception as idx_err:
            print(f"AI index note: {idx_err}")

    # Indexes for the notification bell (runs on every page) and read-tracking lookups.
    _perf_indexes = (
        ('notifications', 'ix_notifications_user_created', 'user_id, created_at'),
        ('notification_reads', 'ix_notif_reads_user', 'user_id'),
        ('lms_notifications', 'ix_lms_notif_active_created', 'is_active, created_at'),
        ('lms_notification_reads', 'ix_lms_notif_reads_user', 'user_id'),
    )
    with db.engine.connect() as conn:
        try:
            live_tables = set(inspector.get_table_names())
            for table, name, cols in _perf_indexes:
                if table not in live_tables:
                    continue
                existing = {idx.get('name') for idx in inspector.get_indexes(table)}
                if name in existing:
                    continue
                conn.execute(text(f"CREATE INDEX {name} ON {table} ({cols})"))
            conn.commit()
        except Exception as idx_err:
            print(f"Perf index note: {idx_err}")

    _seed_ai_defaults(db)


def _seed_ai_defaults(db):
    from sqlalchemy import func as sql_func
    try:
        from app.models import AIDataSource, AISuggestedPrompt, AIChatSetting
    except Exception:
        return

    default_sources = [
        ('oil', 'เบิกน้ำมันพืช', 'โควตา รอบเบิก จุดรับ และประวัติการเบิกของพนักงาน', 'internal', 'owner', True),
        ('car', 'จองรถบริษัท', 'การจองรถ สถานะ และรายการรถที่ใช้งานได้', 'internal', 'owner', True),
        ('lms', 'เรียนรู้ออนไลน์', 'หลักสูตร ความคืบหน้า และใบประกาศของพนักงาน', 'internal', 'owner', True),
        ('kaizen', 'Kaizen / SPARK', 'ข้อเสนอ Kaizen ของพนักงานและสถานะการตรวจ', 'internal', 'owner', True),
        ('oil_sales', 'สั่งซื้อน้ำมัน', 'คำสั่งซื้อ รอบรับ และสินค้า', 'internal', 'owner', True),
        ('profile', 'โปรไฟล์พนักงาน', 'ชื่อ แผนก และสิทธิ์ของตนเองเท่านั้น', 'confidential', 'owner', True),
        ('app_guide', 'คู่มือการใช้งานระบบ', 'วิธีใช้แอปใน Portal (ข้อมูลสาธารณะในองค์กร)', 'public', 'public', False),
        ('skill', 'Skill Matrix', 'ผลประเมินสมรรถนะ ช่องว่าง IDP และความพร้อมเลื่อนตำแหน่งของตนเอง (ดูอย่างเดียว)', 'confidential', 'owner', True),
        ('jd', 'คลัง Job Description', 'ใบกำหนดหน้าที่งานตามหน่วยงาน ตำแหน่ง หน้าที่ KRA (ข้อมูลตำแหน่ง ไม่ใช่ผลประเมินบุคคล)', 'internal', 'all', False),
        ('uniform', 'เลือกชุดยูนิฟอร์ม', 'รอบเลือกชุด โควตา คำขอ และไซซ์ของตนเอง', 'internal', 'owner', True),
        ('tide', 'น้ำขึ้นน้ำลง', 'สถานี ระดับน้ำ คาดการณ์ และเกณฑ์แจ้งเตือน (ไม่มีข้อมูลส่วนบุคคล)', 'public', 'public', False),
    ]
    existing = {s.source_key for s in AIDataSource.query.all()}
    for key, name, desc, cls, scope, mask in default_sources:
        if key not in existing:
            db.session.add(AIDataSource(
                source_key=key, display_name=name, description=desc,
                classification=cls, access_scope=scope, mask_pii=mask,
                is_enabled=True, allow_aggregates=False,
            ))

    if AISuggestedPrompt.query.count() == 0:
        prompts = [
            ('โควตาน้ำมันพืชของฉันเหลือเท่าไหร่?', 'fa-wine-bottle', 1),
            ('จองรถบริษัทยังไง และสถานะการจองของฉัน?', 'fa-car-side', 2),
            ('มีคอร์ส LMS อะไรบ้างที่ฉันยังไม่เรียน?', 'fa-graduation-cap', 3),
            ('สถานะคำสั่งซื้อน้ำมันของฉันเป็นอย่างไร?', 'fa-shopping-cart', 4),
            ('วิธีส่งไอเดีย SPARK และสถานะข้อเสนอของฉัน?', 'fa-lightbulb', 5),
            ('ผล Skill Matrix ของฉันเป็นอย่างไร ต้องพัฒนาอะไรบ้าง?', 'fa-chart-radar', 6),
            ('สถานะคำขอชุดยูนิฟอร์มของฉัน และโควตารอบนี้?', 'fa-shirt', 7),
            ('น้ำขึ้นน้ำลงใช้ยังไง และมีสถานีไหนบ้าง?', 'fa-water', 8),
            ('ระบบนี้มีแอปอะไรบ้าง และใช้ทำอะไร?', 'fa-th-large', 9),
        ]
        for text_val, icon, order in prompts:
            db.session.add(AISuggestedPrompt(text=text_val, icon=icon, sort_order=order, is_active=True))
    else:
        # แอปใหม่ (Skill Matrix / ยูนิฟอร์ม) — เพิ่มคำถามแนะนำถ้ายังไม่มี (แอดมินลบ/แก้ทีหลังได้)
        existing_texts = ' '.join((p.text or '').lower() for p in AISuggestedPrompt.query.all())
        max_order = db.session.query(sql_func.max(AISuggestedPrompt.sort_order)).scalar() or 0
        for needle, text_val, icon in (
            ('skill', 'ผล Skill Matrix ของฉันเป็นอย่างไร ต้องพัฒนาอะไรบ้าง?', 'fa-chart-radar'),
            ('ยูนิฟอร์ม', 'สถานะคำขอชุดยูนิฟอร์มของฉัน และโควตารอบนี้?', 'fa-shirt'),
            ('น้ำขึ้น', 'น้ำขึ้นน้ำลงใช้ยังไง และมีสถานีไหนบ้าง?', 'fa-water'),
            ('kaizen', 'วิธีส่งไอเดีย SPARK และสถานะข้อเสนอของฉัน?', 'fa-lightbulb'),
            ('jd ของแผนก', 'JD ของแผนก DSBI มีตำแหน่งอะไรบ้าง?', 'fa-briefcase'),
            ('กราฟ', 'วาดกราฟผล Skill Matrix ของฉัน', 'fa-chart-column'),
        ):
            if needle not in existing_texts:
                max_order += 1
                db.session.add(AISuggestedPrompt(text=text_val, icon=icon, sort_order=max_order, is_active=True))

    defaults = {
        'enabled': 'true',
        'widget_enabled': 'true',
        'provider': 'auto',
        'groq_model': 'qwen/qwen3.8-27b',
        'gemini_model': 'gemini-3.6-flash',
        'temperature': '0.3',
        'retention_days': '90',
        'pii_mask_enabled': 'true',
        'max_history_turns': '8',
        'chat_audience': 'all',
        'hr_contact': 'แผนกทรัพยากรบุคคล (HR)',
        'playful_enabled': 'true',
        'system_prompt': (
            'คุณคือผู้ช่วยองค์กรอัจฉริยะของ HR Service Center / Portal '
            'ตอบภาษาไทย สุภาพ ชัดเจน วิเคราะห์สถานะ → ความหมาย → ขั้นตอนถัดไป '
            'ใช้ Markdown และอ้างอิงเฉพาะข้อมูลในบริบท ห้ามแต่งตัวเลข '
            'ห้ามเปิดเผยข้อมูลส่วนบุคคลของผู้อื่น'
        ),
    }
    existing_keys = {s.setting_key for s in AIChatSetting.query.all()}
    for k, v in defaults.items():
        if k not in existing_keys:
            db.session.add(AIChatSetting(setting_key=k, value=v))

    _seed_default_play_topic(db)

    try:
        db.session.commit()
    except Exception as seed_err:
        db.session.rollback()
        print(f"AI seed note: {seed_err}")


def _seed_default_play_topic(db):
    """ใส่เรื่องคิวตี้ครั้งเดียว แอดมินลบหรือแก้แล้วจะไม่ถูกเขียนทับ"""
    from app.models import AIChatSetting, AIPlayTopic
    from app.ai_play import default_cutie_topic_fields

    seeded = AIChatSetting.query.filter_by(setting_key='playful_seeded').first()
    if seeded and (seeded.value or '').lower() == 'true':
        return
    if not AIPlayTopic.query.filter_by(slug='cutie').first():
        db.session.add(AIPlayTopic(**default_cutie_topic_fields()))
    if seeded:
        seeded.value = 'true'
    else:
        db.session.add(AIChatSetting(setting_key='playful_seeded', value='true'))


def _run_uniform_migrations(inspector, db, flags):
    """Create uniform shop tables and seed catalog."""
    from sqlalchemy import inspect as sa_inspect

    from app.models import (
        UniformCampaign, UniformProduct, UniformVariant, UniformPackage,
        UniformPackageItem, UniformCartItem, UniformOrder, UniformOrderItem,
        UniformFavorite, UniformSizeProfile, UniformSizeHistory, UniformOrgRule, UniformOrgVersion,
    )

    models = [
        UniformCampaign, UniformProduct, UniformVariant, UniformPackage,
        UniformPackageItem, UniformCartItem, UniformOrder, UniformOrderItem,
        UniformFavorite, UniformSizeProfile, UniformSizeHistory, UniformOrgRule, UniformOrgVersion,
    ]
    tables = set(inspector.get_table_names())
    created_any = False
    for model in models:
        if model.__tablename__ not in tables:
            print(f"Migrating: Creating '{model.__tablename__}' table...")
            model.__table__.create(bind=db.engine, checkfirst=True)
            created_any = True
            print(f"Created '{model.__tablename__}' table.")

    if 'users' in tables:
        columns = [c['name'] for c in inspector.get_columns('users')]
        if 'can_manage_uniform' not in columns:
            print("Migrating: Adding 'can_manage_uniform' column to users...")
            with db.engine.connect() as conn:
                if flags.get('is_sqlite'):
                    conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_uniform BOOLEAN DEFAULT 0"))
                else:
                    conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_uniform TINYINT(1) DEFAULT 0"))
                conn.commit()
            print("Added 'can_manage_uniform' column.")

    def _add_varchar(table, column, length):
        insp = sa_inspect(db.engine)
        try:
            insp.clear_cache()
        except Exception:
            pass
        if table not in set(insp.get_table_names()):
            return
        cols = [c['name'] for c in insp.get_columns(table)]
        if column in cols:
            return
        print(f"Migrating: Adding '{column}' column to {table}...")
        with db.engine.connect() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} VARCHAR({length})"))
            conn.commit()
        print(f"Added '{column}' column.")

    _add_varchar('users', 'org_unit_l3', 80)
    _add_varchar('users', 'uniform_group_override', 40)
    _add_varchar('uniform_orders', 'org_unit_l3', 80)
    _add_varchar('uniform_orders', 'uniform_group', 40)
    _add_varchar('uniform_products', 'option_group', 20)

    def _add_text(table, column):
        insp = sa_inspect(db.engine)
        try:
            insp.clear_cache()
        except Exception:
            pass
        if table not in set(insp.get_table_names()):
            return
        cols = [c['name'] for c in insp.get_columns(table)]
        if column in cols:
            return
        print(f"Migrating: Adding '{column}' column to {table}...")
        with db.engine.connect() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} TEXT"))
            conn.commit()
        print(f"Added '{column}' column.")

    _add_text('uniform_products', 'cuts_json')
    try:
        insp = sa_inspect(db.engine)
        try:
            insp.clear_cache()
        except Exception:
            pass
        if 'users' in set(insp.get_table_names()):
            names = [i.get('name') for i in insp.get_indexes('users')]
            if 'ix_users_org_unit_l3' not in names:
                with db.engine.connect() as conn:
                    conn.execute(text("CREATE INDEX ix_users_org_unit_l3 ON users (org_unit_l3)"))
                    conn.commit()
    except Exception as idx_err:
        print(f"Uniform org index note: {idx_err}")

    try:
        from app.uniform_catalog import seed_catalog, backfill_size_history, backfill_option_groups
        backfill_size_history()
        seed_catalog()
        backfill_option_groups()
        if created_any:
            print("Seeded uniform catalog.")
    except Exception as seed_err:
        db.session.rollback()
        print(f"Uniform seed note: {seed_err}")
    try:
        from app.models import UniformSizeProfile
        from app.uniform_catalog import default_excel_path, import_survey_excel
        if UniformSizeProfile.query.count() == 0:
            path = default_excel_path()
            if path:
                print("Importing uniform survey Excel...")
                result = import_survey_excel(path)
                print(f"Uniform import: {result.get('message')}")
    except Exception as imp_err:
        db.session.rollback()
        print(f"Uniform import note: {imp_err}")

    try:
        from app.uniform_org import ensure_default_rules, sync_org_units_from_excel
        ensure_default_rules()
        result = sync_org_units_from_excel(only_blank=True)
        if result.get('updated'):
            db.session.commit()
        if result.get('updated') or not result.get('ok'):
            print(f"Uniform org: {result.get('message')}")
    except Exception as org_err:
        db.session.rollback()
        print(f"Uniform org seed note: {org_err}")

    def _ensure_index(table, index_name, ddl):
        try:
            insp = sa_inspect(db.engine)
            if table not in set(insp.get_table_names()):
                return
            names = [i.get('name') for i in insp.get_indexes(table)]
            if index_name in names:
                return
            with db.engine.connect() as conn:
                conn.execute(text(ddl))
                conn.commit()
            print(f"Added index {index_name}.")
        except Exception as idx_err:
            print(f"Index {index_name} note: {idx_err}")

    _ensure_index(
        'transaction_logs',
        'ix_transaction_logs_status_id',
        'CREATE INDEX ix_transaction_logs_status_id ON transaction_logs (status, id)',
    )


def _run_skill_migrations(inspector, db, flags):
    """Create Skill Matrix tables and import Excel if empty."""
    from app.models import (
        SkillAssessment, SkillCompetency, SkillCycle, SkillEmployee, SkillIDP,
        SkillJD, SkillJDRequirement, SkillOrgCode, SkillPromotion,
    )

    models = [
        SkillCycle, SkillCompetency, SkillOrgCode, SkillJD, SkillJDRequirement,
        SkillEmployee, SkillAssessment, SkillIDP, SkillPromotion,
    ]
    tables = set(inspector.get_table_names())
    for model in models:
        if model.__tablename__ not in tables:
            print(f"Migrating: Creating '{model.__tablename__}' table...")
            model.__table__.create(bind=db.engine, checkfirst=True)
            print(f"Created '{model.__tablename__}' table.")

    if 'skill_cycles' in inspector.get_table_names() or 'skill_cycles' in tables:
        try:
            cycle_cols = {c['name'] for c in inspect(db.engine).get_columns('skill_cycles')}
        except Exception:
            cycle_cols = set()
        add_cols = {
            'status': "VARCHAR(20) DEFAULT 'open'",
            'starts_on': 'DATE',
            'ends_on': 'DATE',
            'note': 'TEXT',
        }
        for col, spec in add_cols.items():
            if col in cycle_cols:
                continue
            print(f"Migrating: Adding skill_cycles.{col}...")
            with db.engine.connect() as conn:
                conn.execute(text(f'ALTER TABLE skill_cycles ADD COLUMN {col} {spec}'))
                conn.commit()
        try:
            with db.engine.connect() as conn:
                conn.execute(text("UPDATE skill_cycles SET status='open' WHERE status IS NULL AND is_active=1"))
                conn.execute(text("UPDATE skill_cycles SET status='closed' WHERE status IS NULL AND (is_active=0 OR is_active IS NULL)"))
                conn.commit()
        except Exception as e:
            print(f"skill_cycles status backfill note: {e}")

    if 'users' in tables:
        columns = [c['name'] for c in inspector.get_columns('users')]
        if 'can_manage_skill' not in columns:
            print("Migrating: Adding 'can_manage_skill' column to users...")
            with db.engine.connect() as conn:
                if flags.get('is_sqlite'):
                    conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_skill BOOLEAN DEFAULT 0"))
                else:
                    conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_skill TINYINT(1) DEFAULT 0"))
                conn.commit()
            print("Added 'can_manage_skill' column.")
        if 'preferred_lang' not in columns:
            print("Migrating: Adding 'preferred_lang' column to users...")
            with db.engine.connect() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN preferred_lang VARCHAR(8)"))
                conn.commit()
            print("Added 'preferred_lang' column.")

    # MySQL 1412: querying a table in the same session that just ran DDL fails.
    try:
        db.session.rollback()
    except Exception:
        pass
    try:
        from app.skill_import import seed_if_empty
        seed_if_empty()
    except Exception as seed_err:
        db.session.rollback()
        print(f"Skill Matrix seed note: {seed_err}")
        try:
            seed_if_empty()
        except Exception as seed_err2:
            db.session.rollback()
            print(f"Skill Matrix seed retry note: {seed_err2}")


def _seed_existing_recruiters(db):
    """Super Admin เดิมได้สิทธิ์ผู้สรรหาครั้งเดียว เจ้าของ admin/0949 ไม่ต้องพึ่งแฟล็กนี้"""
    from datetime import datetime
    from sqlalchemy import text
    try:
        with db.engine.connect() as conn:
            row = conn.execute(
                text("SELECT value FROM system_settings WHERE `key` = :k"),
                {'k': 'recruit_roles_seeded'},
            ).fetchone()
            if row:
                return
            conn.execute(text(
                "UPDATE users SET can_manage_recruit = 1 "
                "WHERE role = 'superadmin' AND LOWER(employee_id) NOT IN ('admin', '0949')"
            ))
            conn.execute(text(
                "INSERT INTO system_settings (`key`, value, updated_at) VALUES ('recruit_roles_seeded', '1', :now)"
            ), {'now': datetime.now()})
            conn.commit()
            print("Recruit roles: existing superadmins keep recruiter access. Owners stay admin and 0949.")
    except Exception as seed_err:
        print(f"Recruit role seed note: {seed_err}")


def _run_recruit_migrations(inspector, db, flags):
    """Create recruitment tables and the recruiter permission column."""
    from app.recruit_models import (
        RecruitActivity, RecruitCandidate, RecruitInterview, RecruitRequisition, RecruitScorecard,
    )

    models = [RecruitRequisition, RecruitCandidate, RecruitActivity, RecruitInterview, RecruitScorecard]
    tables = set(inspector.get_table_names())
    for model in models:
        if model.__tablename__ not in tables:
            print(f"Migrating: Creating '{model.__tablename__}' table...")
            model.__table__.create(bind=db.engine, checkfirst=True)
            print(f"Created '{model.__tablename__}' table.")

    if 'recruit_candidates' in tables or 'recruit_candidates' in inspect(db.engine).get_table_names():
        try:
            cand_cols = {c['name'] for c in inspect(db.engine).get_columns('recruit_candidates')}
        except Exception:
            cand_cols = set()
        cand_specs = [
            ('resume_path', 'VARCHAR(260)'),
            ('resume_name', 'VARCHAR(160)'),
            ('stage_changed_at', 'DATETIME NULL'),
            ('pool_tags', 'VARCHAR(200)'),
            ('pool_ready_on', 'DATE NULL'),
            ('pool_reason', 'VARCHAR(400)'),
            ('sensitive_hidden', 'INT DEFAULT 0'),
            ('offer_status', "VARCHAR(20) DEFAULT ''"),
            ('offer_ref', 'VARCHAR(32)'),
            ('offer_reason', 'VARCHAR(400)'),
            ('offer_approved_on', 'DATE NULL'),
            ('uniform_size', 'VARCHAR(20)'),
            ('training_note', 'VARCHAR(200)'),
            ('buddy_name', 'VARCHAR(80)'),
            ('degree', 'VARCHAR(80)'),
            ('major', 'VARCHAR(120)'),
            ('university', 'VARCHAR(160)'),
            ('graduation_year', 'VARCHAR(24)'),
            ('certificate', 'VARCHAR(240)'),
            ('employment_period', 'VARCHAR(80)'),
            ('previous_title', 'VARCHAR(120)'),
            ('previous_company', 'VARCHAR(120)'),
            ('previous_period', 'VARCHAR(80)'),
            ('achievements', 'TEXT'),
        ]
        for col, spec in cand_specs:
            if col not in cand_cols:
                print(f"Migrating: Adding recruit_candidates.{col}...")
                with db.engine.connect() as conn:
                    conn.execute(text(f"ALTER TABLE recruit_candidates ADD COLUMN {col} {spec}"))
                    conn.commit()
        skills_type = ''
        try:
            for col in inspect(db.engine).get_columns('recruit_candidates'):
                if col['name'] == 'skills':
                    skills_type = str(col.get('type') or '').lower()
        except Exception:
            skills_type = ''
        if skills_type and 'text' not in skills_type and not flags.get('is_sqlite'):
            print("Migrating: Widening recruit_candidates.skills to TEXT...")
            with db.engine.connect() as conn:
                conn.execute(text("ALTER TABLE recruit_candidates MODIFY skills TEXT"))
                conn.commit()
        with db.engine.connect() as conn:
            conn.execute(text(
                "UPDATE recruit_candidates SET stage_changed_at = COALESCE(last_activity_at, created_at) "
                "WHERE stage_changed_at IS NULL"
            ))
            conn.commit()

    if 'recruit_requisitions' in inspect(db.engine).get_table_names():
        req_cols = {c['name'] for c in inspect(db.engine).get_columns('recruit_requisitions')}
        req_specs = [
            ('jd_code', 'VARCHAR(40) NULL'),
            ('approval_status', "VARCHAR(20) NOT NULL DEFAULT 'approved'"),
            ('approved_on', 'DATE NULL'),
            ('approval_note', 'VARCHAR(400)'),
            ('requested_by_id', 'INT NULL'),
            ('hiring_manager_id', 'INT NULL'),
            ('salary_min', 'INT DEFAULT 0'),
            ('salary_max', 'INT DEFAULT 0'),
            ('interview_pack', 'TEXT'),
            ('apply_token', 'VARCHAR(64) NULL'),
            ('apply_open', 'INT NOT NULL DEFAULT 0'),
        ]
        for col, spec in req_specs:
            if col not in req_cols:
                print(f"Migrating: Adding recruit_requisitions.{col}...")
                with db.engine.connect() as conn:
                    conn.execute(text(f"ALTER TABLE recruit_requisitions ADD COLUMN {col} {spec}"))
                    conn.commit()
        try:
            index_names = {ix['name'] for ix in inspect(db.engine).get_indexes('recruit_requisitions')}
        except Exception:
            index_names = set()
        if 'ix_recruit_req_apply_token' not in index_names:
            try:
                with db.engine.connect() as conn:
                    conn.execute(text(
                        "CREATE UNIQUE INDEX ix_recruit_req_apply_token ON recruit_requisitions (apply_token)"
                    ))
                    conn.commit()
            except Exception:
                pass
        with db.engine.connect() as conn:
            conn.execute(text(
                "UPDATE recruit_requisitions SET approved_on = opened_on "
                "WHERE (approval_status = 'approved' OR approval_status IS NULL OR approval_status = '') "
                "AND approved_on IS NULL"
            ))
            conn.commit()

    if 'users' in tables or 'users' in inspector.get_table_names():
        columns = [c['name'] for c in inspect(db.engine).get_columns('users')]
        if 'can_manage_recruit' not in columns:
            print("Migrating: Adding 'can_manage_recruit' column to users...")
            with db.engine.connect() as conn:
                if flags.get('is_sqlite'):
                    conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_recruit BOOLEAN DEFAULT 0"))
                else:
                    conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_recruit TINYINT(1) DEFAULT 0"))
                conn.commit()
            print("Added 'can_manage_recruit' column.")
        columns = [c['name'] for c in inspect(db.engine).get_columns('users')]
        if 'recruit_dept' not in columns:
            print("Migrating: Adding 'recruit_dept' column to users...")
            with db.engine.connect() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN recruit_dept VARCHAR(80) NULL"))
                conn.commit()
            print("Added 'recruit_dept' column.")

    _seed_existing_recruiters(db)

    try:
        db.session.rollback()
    except Exception:
        pass
    try:
        from app.recruit_seed import seed_if_empty
        seed_if_empty()
    except Exception as seed_err:
        db.session.rollback()
        print(f"Recruit seed note: {seed_err}")
    try:
        from app.recruit_service import sync_candidate_jd_matches
        sync_candidate_jd_matches()
    except Exception as sync_err:
        db.session.rollback()
        print(f"Recruit JD sync note: {sync_err}")

