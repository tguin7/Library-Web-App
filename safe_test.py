import importlib
import re
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import bcrypt
import pymysql
from flask import Flask

WORKERS = 20
ROUNDS = 10

#end if conditions not met
def require(condition, message):
    if not condition:
        raise RuntimeError(message)

#read original schema and extract for test
def schema_statements():
    # Never execute the original DROP/CREATE DATABASE or USE statements.
    # Accept only unqualified CREATE TABLE statements from the supplied schema.
    text = Path(__file__).with_name('schema.sql').read_text(encoding='utf-8-sig')
    text = re.sub(r'--[^\n]*', '', text)
    tables = []
    for statement in text.split(';'):
        s = statement.strip()
        if not s:
            continue
        if re.fullmatch(r'(?:DROP DATABASE IF EXISTS|CREATE DATABASE|USE)\s+pinecrest_library(?:\s+CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci)?', s, re.I):
            continue
        require(re.match(r'CREATE TABLE\s+[A-Z_]+\s*\(', s, re.I), 'Unexpected schema statement; refusing to execute: '+s[:100])
        require(not re.search(r'\bREFERENCES\s+`?\w+`?\s*\.', s, re.I), 'Cross-schema reference refused')
        tables.append(s)
    require(len(tables) == 20, 'Expected original 20-table schema')
    return tables


#fill the isolated db with minimum records needed
def seed(cur):
    cur.execute("INSERT INTO ZIP_CODE VALUES ('75080','Richardson','TX')")
    cur.execute("INSERT INTO MEMBERSHIP_RULES VALUES ('Premium',10,21,0.15)")
    cur.execute("INSERT INTO SECTION VALUES ('Test',1)")
    cur.execute("INSERT INTO SHELF_MAIN (Shelf_ID,Location,Section) VALUES (1,'Test shelf','Test')")
    cur.execute("INSERT INTO PUBLISHER_MAIN (Publisher_ID,Name,Street,Zip) VALUES (1,'Test publisher','1 Test St','75080')")
    hashed = bcrypt.hashpw(uuid.uuid4().hex.encode(), bcrypt.gensalt(rounds=4)).decode()
    cur.executemany("""INSERT INTO PATRON_MAIN (Library_Card_Number,First_Name,Last_Name,Email_Address,Password_Hash,Street,Zip,Membership_Type,Join_Date)
        VALUES (%s,'Test','Patron',%s,%s,'1 Test St','75080','Premium',CURRENT_DATE)""", [(i,f'patron{i}@example.invalid',hashed) for i in range(1,WORKERS+1)])
    cur.executemany("""INSERT INTO STAFF (Employee_ID,First_Name,Last_Name,Email_Address,Password_Hash,Phone_Number,Job_Title,Hire_Date)
        VALUES (%s,'Test','Staff',%s,%s,'555-0100','Librarian',CURRENT_DATE)""", [(i,f'staff{i}@example.invalid',hashed) for i in range(1,WORKERS+1)])
    cur.execute("""INSERT INTO MATERIAL (Catalog_ID,Title,Release_Year,Genre,Language,Material_Type,Publisher_ID)
        VALUES (1,'Test book',2026,'Fiction','English','BOOK',1),(2,'Test ebook',2026,'Fiction','English','EBOOK',1)""")
    cur.execute("INSERT INTO BOOK VALUES (1,'9780000000001',100,'Paperback')")
    cur.execute("INSERT INTO EBOOK VALUES (2,'EPUB',1.00,1)")
    cur.execute("""INSERT INTO COPY (Catalog_ID,Copy_Number,Status,Acquired_Date,`Condition`,Shelf_ID,Material_Type)
        VALUES (1,1,'Available',CURRENT_DATE,'Good',1,'BOOK')""")


#confirm that d3 and unique index exist
def verify_d3(cur):
    cur.execute('SHOW INDEX FROM LOAN WHERE Key_name = %s', ('uq_one_open_loan',))
    rows = cur.fetchall()
    require(len(rows)==1 and rows[0]['Non_unique']==0 and rows[0]['Column_name'].lower()=='open_copy', 'D3 unique index missing')
    cur.execute("SHOW FULL COLUMNS FROM LOAN LIKE 'open_copy'")
    require('GENERATED' in cur.fetchone()['Extra'].upper(), 'D3 generated column missing')

#restore test data 
def reset(conn):
    with conn.cursor() as cur:
        verify_d3(cur)
        cur.execute('DELETE FROM LOAN')
        cur.execute('DELETE FROM DIGITAL_ACCESS')
        cur.execute("UPDATE COPY SET Status='Available' WHERE Catalog_ID=1 AND Copy_Number=1")
        cur.execute('UPDATE EBOOK SET Simultaneous_Licenses=1 WHERE Catalog_ID=2')
    conn.commit()

#run request using checkout or borriwng functions
def race(db, app, name, database):
    barrier = threading.Barrier(WORKERS, timeout=30)
    def worker(i):
        with app.app_context():
            try:
                conn = db.get_db()
                with conn.cursor() as cur:
                    cur.execute('SELECT DATABASE() AS db, CONNECTION_ID() AS cid')
                    row = cur.fetchone()
                require(row['db']==database, 'Worker connected to unexpected database')
                conn.rollback()  # No stale snapshot before application transaction.
                barrier.wait()
                try:
                    if name=='checkout':
                        db.checkout(i,i,1,1)
                    else:
                        db.borrow_digital(i,2)
                    return ('success', '', row['cid'])
                except db.RuleError as exc:
                    return ('rejected', str(exc), row['cid'])
                except Exception as exc:
                    return ('error', repr(exc), row['cid'])
            except Exception as exc:
                barrier.abort()
                return ('error', repr(exc), None)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(worker, range(1,WORKERS+1)))
    counts = Counter(x[0] for x in results)
    reasons = Counter(x[1] for x in results if x[0]=='rejected')
    errors = Counter(x[1] for x in results if x[0]=='error')
    unique = len({x[2] for x in results if x[2] is not None})
    print(f"success={counts['success']} rejected={counts['rejected']} errors={counts['error']} distinct_connections={unique}", flush=True)
    for reason,n in reasons.items(): print(f'  Rejected ({n}): {reason}')
    for reason,n in errors.items(): print(f'  ERROR ({n}): {reason}')
    expected = 'Copy is not available.' if name=='checkout' else 'No free digital licenses or streams.'
    return counts, (counts['success']==1 and counts['rejected']==WORKERS-1 and counts['error']==0 and unique==WORKERS and reasons=={expected:WORKERS-1})

#check final db state
def verify(conn, name):
    with conn.cursor() as cur:
        if name=='checkout':
            cur.execute('SELECT COUNT(*) AS active FROM LOAN WHERE Catalog_ID=1 AND Copy_Number=1 AND Return_Date IS NULL')
            active = cur.fetchone()['active']
            cur.execute('SELECT Status FROM COPY WHERE Catalog_ID=1 AND Copy_Number=1')
            status = cur.fetchone()['Status']
            print(f'  SQL verification: open loans={active}, copy status={status}')
            ok = active==1 and status=='Checked Out'
        else:
            cur.execute('''SELECT e.Simultaneous_Licenses AS capacity,
                (SELECT COUNT(*) FROM DIGITAL_ACCESS a WHERE a.Catalog_ID=e.Catalog_ID AND a.Access_End IS NULL) AS active
                FROM EBOOK e WHERE e.Catalog_ID=2''')
            row=cur.fetchone()
            print(f"  SQL verification: active accesses={row['active']}, capacity={row['capacity']}, free={row['capacity']-row['active']}")
            ok=row['active']==row['capacity']==1
        verify_d3(cur)
    conn.rollback()
    return ok

#set up isolated db and run both test then cleanup
def main():
    tables = schema_statements()
    # Reuse connection credentials, but never select or query the working database.
    config = importlib.import_module('config')
    settings = dict(config.DB_CONFIG)
    settings.pop('database',None)
    settings.pop('db',None)
    settings.pop('cursorclass',None)
    settings.update(autocommit=False, cursorclass=pymysql.cursors.DictCursor)
    database = 'pinecrest_d4_safe_'+uuid.uuid4().hex
    admin = pymysql.connect(**settings)
    created=False
    conn=None
    try:
        with admin.cursor() as cur:
            cur.execute('SELECT VERSION() AS version')
            version=cur.fetchone()['version']
            match=re.match(r'^(\d+)\.(\d+)\.(\d+)',version)
            require(match and 'mariadb' not in version.lower() and int(match[1])==8 and tuple(map(int,match.groups())) >= (8,0,18), 'MySQL 8.0.18+ required: '+version)
            # No IF NOT EXISTS: never reuse an existing database.
            cur.execute(f'CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
            created=True
        print(f'Isolated database: {database} (MySQL {version})',flush=True)
        conn=pymysql.connect(**settings,database=database)
        with conn.cursor() as cur:
            for sql in tables: cur.execute(sql)
            cur.execute("""ALTER TABLE LOAN ADD COLUMN open_copy VARCHAR(40)
                GENERATED ALWAYS AS (IF(Return_Date IS NULL, CONCAT(Catalog_ID,'#',Copy_Number),NULL)) STORED,
                ADD UNIQUE INDEX uq_one_open_loan (open_copy)""")
            verify_d3(cur)
            seed(cur)
        conn.commit()
        # Runtime-only config replacement, before importing db.py. No file edits.
        isolated=dict(config.DB_CONFIG)
        isolated.pop('db',None)
        isolated['database']=database
        isolated['autocommit']=False
        config.DB_CONFIG=isolated
        db=importlib.import_module('db')
        require(db.DB_CONFIG.get('database')==database,'db.py did not accept isolated configuration')
        app=Flask('pinecrest_d4_safe_test')
        app.teardown_appcontext(db.close_db)
        totals=Counter()
        passed=0
        for name in ('checkout','ebook'):
            for n in range(1,ROUNDS+1):
                reset(conn)
                print(f'\n{name.upper()} repetition {n}/{ROUNDS}: ',end='',flush=True)
                counts,ok=race(db,app,name,database)
                totals.update(counts)
                verified=verify(conn,name)
                passed+=int(ok and verified)
                print('  PASS' if ok and verified else '  FAIL')
        print(f'\nSUMMARY: {passed}/{2*ROUNDS} rounds passed; success={totals["success"]}, rejected={totals["rejected"]}, errors={totals["error"]}')
        return 0 if passed==2*ROUNDS else 1
    finally:
        if conn is not None: conn.close()
        try:
            if created:
                with admin.cursor() as cur:
                    cur.execute(f'DROP DATABASE `{database}`')
                print(f'Cleaned up disposable database: {database}')
        finally:
            admin.close()


if __name__=='__main__':
    raise SystemExit(main())
