import os

import pymysql
from dotenv import load_dotenv
from sqlalchemy.engine.url import make_url

load_dotenv()
uri = os.environ.get('SQLALCHEMY_DATABASE_URI')
if not uri or not uri.startswith('mysql'):
    raise SystemExit('Set SQLALCHEMY_DATABASE_URI to a MySQL URL in .env')

url = make_url(uri)
conn = pymysql.connect(
    host=url.host,
    user=url.username,
    password=url.password,
    database=url.database,
    port=url.port or 3306,
)
cur = conn.cursor()
cur.execute("SHOW TABLES LIKE '%lms%'")
for row in cur.fetchall():
    print("TABLE:", row[0])
    cur2 = conn.cursor()
    cur2.execute("SHOW COLUMNS FROM `%s`" % row[0].replace('`', ''))
    for col in cur2.fetchall():
        print(f"  {col[0]:30s} {col[1]}")
conn.close()
