#!/usr/bin/env python3

import argparse
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
import hashlib
import re
import secrets
import sys
import threading

import pymysql

WORKERS = 20
TIMEOUT = 60
# Extracted from the provided original schema.sql; no DROP/USE statements.
DDL = (
    'CREATE TABLE ZIP_CODE (\n    Zip   CHAR(10) PRIMARY KEY,\n    City  VARCHAR(100) NOT NULL,\n    State CHAR(2) NOT NULL\n) ENGINE=InnoDB;',
    'CREATE TABLE MEMBERSHIP_RULES (\n    Membership_Type VARCHAR(30) PRIMARY KEY,\n    Max_Loans       INT NOT NULL CHECK (Max_Loans > 0),\n    Loan_Period     INT NOT NULL CHECK (Loan_Period > 0),\n    Fine_Rate       DECIMAL(5,2) NOT NULL CHECK (Fine_Rate >= 0)\n) ENGINE=InnoDB;',
    'CREATE TABLE SECTION (\n    Section VARCHAR(60) PRIMARY KEY,\n    Floor   INT NOT NULL\n) ENGINE=InnoDB;',
    'CREATE TABLE PATRON_MAIN (\n    Library_Card_Number INT AUTO_INCREMENT PRIMARY KEY,\n    First_Name          VARCHAR(60) NOT NULL,\n    Last_Name           VARCHAR(60) NOT NULL,\n    Email_Address       VARCHAR(120) NOT NULL UNIQUE,\n    Password_Hash       VARCHAR(255) NOT NULL,\n    Street              VARCHAR(150) NOT NULL,\n    Zip                 CHAR(10) NOT NULL,\n    Membership_Type     VARCHAR(30) NOT NULL,\n    Join_Date           DATE NOT NULL,\n    CONSTRAINT fk_patron_zip FOREIGN KEY (Zip)\n        REFERENCES ZIP_CODE(Zip)\n        ON DELETE RESTRICT, -- Prevent deleting a zip code still used by patrons.\n    CONSTRAINT fk_patron_membership FOREIGN KEY (Membership_Type)\n        REFERENCES MEMBERSHIP_RULES(Membership_Type)\n        ON DELETE RESTRICT  -- Prevent deleting a membership tier while patrons hold it.\n) ENGINE=InnoDB;',
    'CREATE TABLE STAFF (\n    Employee_ID   INT AUTO_INCREMENT PRIMARY KEY,\n    First_Name    VARCHAR(60) NOT NULL,\n    Last_Name     VARCHAR(60) NOT NULL,\n    Email_Address VARCHAR(120) NOT NULL UNIQUE,\n    Password_Hash VARCHAR(255) NOT NULL,\n    Phone_Number  VARCHAR(20) NOT NULL,\n    Job_Title     VARCHAR(80) NOT NULL,\n    Hire_Date     DATE NOT NULL\n) ENGINE=InnoDB;',
    'CREATE TABLE PUBLISHER_MAIN (\n    Publisher_ID INT AUTO_INCREMENT PRIMARY KEY,\n    Name         VARCHAR(150) NOT NULL,\n    Street       VARCHAR(150) NOT NULL,\n    Zip          CHAR(10) NOT NULL,\n    Phone_Number VARCHAR(20),\n    Website      VARCHAR(255),\n    CONSTRAINT fk_publisher_zip FOREIGN KEY (Zip)\n        REFERENCES ZIP_CODE(Zip)\n        ON DELETE RESTRICT  -- Prevent deleting a zip code still referenced by a publisher.\n) ENGINE=InnoDB;',
    "CREATE TABLE MATERIAL (\n    Catalog_ID    INT AUTO_INCREMENT PRIMARY KEY,\n    Title         VARCHAR(255) NOT NULL,\n    Release_Year  SMALLINT NOT NULL CHECK (Release_Year BETWEEN 1450 AND 2100),\n    Genre         VARCHAR(60) NOT NULL,\n    Language      VARCHAR(40) NOT NULL,\n    Material_Type ENUM('BOOK', 'MUSIC_CD', 'DVD', 'EBOOK', 'STREAMING_TITLE') NOT NULL,\n    Publisher_ID  INT NOT NULL,\n    UNIQUE KEY uq_material_catalog_type (Catalog_ID, Material_Type),\n    CONSTRAINT fk_material_publisher FOREIGN KEY (Publisher_ID)\n        REFERENCES PUBLISHER_MAIN(Publisher_ID)\n        ON DELETE RESTRICT  -- Prevent deleting a publisher that still has cataloged materials.\n) ENGINE=InnoDB;",
    "CREATE TABLE BOOK (\n    Catalog_ID INT PRIMARY KEY,\n    ISBN       VARCHAR(20) NOT NULL UNIQUE,\n    Page_Count INT NOT NULL CHECK (Page_Count > 0),\n    Format     ENUM('Hardcover', 'Paperback') NOT NULL,\n    CONSTRAINT fk_book_material FOREIGN KEY (Catalog_ID)\n        REFERENCES MATERIAL(Catalog_ID)\n        ON DELETE CASCADE   -- Subclass row cannot exist without its parent material.\n) ENGINE=InnoDB;",
    'CREATE TABLE EBOOK (\n    Catalog_ID            INT PRIMARY KEY,\n    File_Format           VARCHAR(20) NOT NULL,\n    File_Size             DECIMAL(8,2) NOT NULL CHECK (File_Size > 0),\n    Simultaneous_Licenses INT NOT NULL CHECK (Simultaneous_Licenses >= 0),\n    CONSTRAINT fk_ebook_material FOREIGN KEY (Catalog_ID)\n        REFERENCES MATERIAL(Catalog_ID)\n        ON DELETE CASCADE   -- Subclass row cannot exist without its parent material.\n) ENGINE=InnoDB;',
    'CREATE TABLE SHELF_MAIN (\n    Shelf_ID INT AUTO_INCREMENT PRIMARY KEY,\n    Location VARCHAR(100) NOT NULL,\n    Section  VARCHAR(60) NOT NULL,\n    CONSTRAINT fk_shelf_section FOREIGN KEY (Section)\n        REFERENCES SECTION(Section)\n        ON DELETE RESTRICT  -- Prevent deleting a section that still contains shelves.\n) ENGINE=InnoDB;',
    "CREATE TABLE COPY (\n    Catalog_ID    INT NOT NULL,\n    Copy_Number   INT NOT NULL CHECK (Copy_Number > 0),\n    Status        ENUM('Available', 'Checked Out', 'Lost', 'Damaged') NOT NULL DEFAULT 'Available',\n    Acquired_Date DATE NOT NULL,\n    `Condition`   VARCHAR(40) NOT NULL,\n    Shelf_ID      INT NOT NULL,\n    Material_Type ENUM('BOOK', 'MUSIC_CD', 'DVD', 'EBOOK', 'STREAMING_TITLE') NOT NULL,\n    PRIMARY KEY (Catalog_ID, Copy_Number),\n    CONSTRAINT chk_copy_physical_only CHECK (Material_Type IN ('BOOK', 'MUSIC_CD', 'DVD')),\n    CONSTRAINT fk_copy_material FOREIGN KEY (Catalog_ID, Material_Type)\n        REFERENCES MATERIAL(Catalog_ID, Material_Type)\n        ON DELETE RESTRICT, -- Prevent deleting a material while physical copies exist.\n    CONSTRAINT fk_copy_shelf FOREIGN KEY (Shelf_ID)\n        REFERENCES SHELF_MAIN(Shelf_ID)\n        ON DELETE RESTRICT  -- Prevent deleting a shelf that still holds copies.\n) ENGINE=InnoDB;",
    'CREATE TABLE LOAN (\n    Loan_ID             INT AUTO_INCREMENT PRIMARY KEY,\n    Checkout_Date       DATE NOT NULL,\n    Due_Date            DATE NOT NULL,\n    Return_Date         DATE NULL,\n    Fine                DECIMAL(7,2) NOT NULL DEFAULT 0.00 CHECK (Fine >= 0),\n    Library_Card_Number INT NOT NULL,\n    Employee_ID         INT NOT NULL,\n    Catalog_ID          INT NOT NULL,\n    Copy_Number         INT NOT NULL,\n    CONSTRAINT chk_loan_dates CHECK (\n        Due_Date > Checkout_Date AND (Return_Date IS NULL OR Return_Date >= Checkout_Date)\n    ),\n    CONSTRAINT fk_loan_patron FOREIGN KEY (Library_Card_Number)\n        REFERENCES PATRON_MAIN(Library_Card_Number)\n        ON DELETE RESTRICT, -- Preserve loan and fine history for patrons.\n    CONSTRAINT fk_loan_staff FOREIGN KEY (Employee_ID)\n        REFERENCES STAFF(Employee_ID)\n        ON DELETE RESTRICT, -- Preserve audit trail of which staff member processed the checkout.\n    CONSTRAINT fk_loan_copy FOREIGN KEY (Catalog_ID, Copy_Number)\n        REFERENCES COPY(Catalog_ID, Copy_Number)\n        ON DELETE RESTRICT  -- Preserve circulation history; do not delete copies with loan records.\n) ENGINE=InnoDB;',
    "CREATE TABLE DIGITAL_ACCESS (\n    Library_Card_Number INT NOT NULL,\n    Catalog_ID          INT NOT NULL,\n    Access_Begin        DATETIME NOT NULL,\n    Access_End          DATETIME NULL,\n    Access_Type         ENUM('Download', 'Stream') NOT NULL,\n    Material_Type       ENUM('BOOK', 'MUSIC_CD', 'DVD', 'EBOOK', 'STREAMING_TITLE') NOT NULL,\n    PRIMARY KEY (Library_Card_Number, Catalog_ID, Access_Begin),\n    CONSTRAINT chk_digital_only CHECK (Material_Type IN ('EBOOK', 'STREAMING_TITLE')),\n    CONSTRAINT chk_digital_dates CHECK (Access_End IS NULL OR Access_End >= Access_Begin),\n    CONSTRAINT fk_da_patron FOREIGN KEY (Library_Card_Number)\n        REFERENCES PATRON_MAIN(Library_Card_Number)\n        ON DELETE RESTRICT, -- Preserve digital borrowing history.\n    CONSTRAINT fk_da_material FOREIGN KEY (Catalog_ID, Material_Type)\n        REFERENCES MATERIAL(Catalog_ID, Material_Type)\n        ON DELETE RESTRICT  -- Preserve digital access records for cataloged titles.\n) ENGINE=InnoDB;",
)

# open connection to server 
def connect(settings, database=None):
    if database is not None and not re.fullmatch(r'pinecrest_d4_broken_[0-9a-f]{16}', database):
        raise RuntimeError('Refusing non-test database.')
    return pymysql.connect(**settings, database=database, autocommit=True,
                           connect_timeout=10, read_timeout=TIMEOUT,
                           write_timeout=TIMEOUT,
                           cursorclass=pymysql.cursors.DictCursor)


#new database with fake records
def prepare(settings, database):
    # No default database and no user-supplied schema names. CREATE must succeed
    # (never reuse a database, even if its random name happens to exist).
    with connect(settings) as conn, conn.cursor() as cur:
        cur.execute('SELECT VERSION() AS version')
        version = cur.fetchone()['version']
        print('Server:', version)
        match = re.match(r'^(\d+)\.(\d+)\.(\d+)', version)
        if not match or 'mariadb' in version.lower() or int(match[1]) != 8 or tuple(map(int, match.groups())) < (8, 0, 18):
            raise RuntimeError('Assignment requires MySQL 8.0.18 or newer (MySQL 8 series).')
        cur.execute(f'CREATE DATABASE `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
    print('Created isolated database:', database, flush=True)
    # connect to databse and execute the embedded CREATE TABLE statements
    with connect(settings, database) as conn, conn.cursor() as cur:
        for ddl in DDL:
            cur.execute(ddl)
        # Synthetic fixtures only. Password fields are unusable random digests;
        # these scratch accounts are never used for authentication.
        cur.execute("INSERT INTO ZIP_CODE VALUES (%s,%s,%s)", ('75080','Richardson','TX'))
        cur.execute('INSERT INTO MEMBERSHIP_RULES VALUES (%s,%s,%s,%s)', ('Premium',10,21,0.15))
        cur.execute('INSERT INTO SECTION VALUES (%s,%s)', ('Test Section',1))
        cur.execute('INSERT INTO SHELF_MAIN (Shelf_ID,Location,Section) VALUES (%s,%s,%s)', (1,'Test Shelf','Test Section'))
        cur.execute('INSERT INTO PUBLISHER_MAIN (Publisher_ID,Name,Street,Zip) VALUES (%s,%s,%s,%s)', (1,'Test Publisher','1 Test St','75080'))
        #create a fake patron and staff per worker with matching IDS
        cur.executemany('''INSERT INTO PATRON_MAIN
            (Library_Card_Number,First_Name,Last_Name,Email_Address,Password_Hash,Street,Zip,Membership_Type,Join_Date)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,CURRENT_DATE)''',
            [(i,'Test',f'Patron {i}',f'patron{i}@example.invalid',hashlib.sha256(secrets.token_bytes(32)).hexdigest(),'1 Test St','75080','Premium') for i in range(1,WORKERS+1)])
        cur.executemany('''INSERT INTO STAFF
            (Employee_ID,First_Name,Last_Name,Email_Address,Password_Hash,Phone_Number,Job_Title,Hire_Date)
            VALUES (%s,%s,%s,%s,%s,%s,%s,CURRENT_DATE)''',
            [(i,'Test',f'Staff {i}',f'staff{i}@example.invalid',hashlib.sha256(secrets.token_bytes(32)).hexdigest(),'555-0100','Test Clerk') for i in range(1,WORKERS+1)])
        #Create physical book and ebook one per each
        cur.executemany('''INSERT INTO MATERIAL (Catalog_ID,Title,Release_Year,Genre,Language,Material_Type,Publisher_ID)
            VALUES (%s,%s,%s,%s,%s,%s,%s)''', [(1,'Last physical copy',2026,'Fiction','English','BOOK',1),(2,'Last e-book license',2026,'Fiction','English','EBOOK',1)])
        cur.execute('INSERT INTO BOOK VALUES (%s,%s,%s,%s)', (1,'9780000000001',100,'Paperback'))
        cur.execute('INSERT INTO COPY (Catalog_ID,Copy_Number,Status,Acquired_Date,`Condition`,Shelf_ID,Material_Type) VALUES (%s,%s,%s,CURRENT_DATE,%s,%s,%s)', (1,1,'Available','Good',1,'BOOK'))
        cur.execute('INSERT INTO EBOOK VALUES (%s,%s,%s,%s)', (2,'EPUB',2.0,1))
        #print loan definition to show that protection is absent
        cur.execute('SHOW CREATE TABLE LOAN')
        ddl = cur.fetchone()['Create Table']
        print('\nScratch LOAN definition (no D3 constraint):\n'+ddl)
        #verify that there is no existing loan or digital recrod before test
        cur.execute('SELECT COUNT(*) AS n FROM LOAN')
        assert cur.fetchone()['n']==0
        cur.execute('SELECT COUNT(*) AS n FROM DIGITAL_ACCESS')
        assert cur.fetchone()['n']==0

#simulate checkout
def broken_checkout(cur, patron, after_read):
    # Deliberately unsafe: each statement commits independently. No locking read.
    cur.execute('''SELECT r.Max_Loans,r.Loan_Period FROM PATRON_MAIN p
        JOIN MEMBERSHIP_RULES r ON r.Membership_Type=p.Membership_Type
        WHERE p.Library_Card_Number=%s''', (patron,))
    rules = cur.fetchone()
    cur.execute('SELECT COUNT(*) AS n FROM LOAN WHERE Library_Card_Number=%s AND Return_Date IS NULL', (patron,))
    count = cur.fetchone()['n']
    cur.execute('SELECT Status FROM COPY WHERE Catalog_ID=%s AND Copy_Number=%s', (1,1))
    status = cur.fetchone()['Status']
    allowed = status=='Available' and count < rules['Max_Loans']
    # Test-only scheduling barrier: all workers finish reading BEFORE any writes.
    # This is not a database lock and does not protect the write.
    after_read.wait(TIMEOUT)
    if not allowed:
        return False, f'observed status={status}, open loans={count}'
    cur.execute('''INSERT INTO LOAN (Checkout_Date,Due_Date,Return_Date,Fine,Library_Card_Number,Employee_ID,Catalog_ID,Copy_Number)
        VALUES (CURRENT_DATE,DATE_ADD(CURRENT_DATE,INTERVAL %s DAY),NULL,0,%s,%s,%s,%s)''', (rules['Loan_Period'],patron,patron,1,1))
    loan_id = cur.lastrowid
    # Unconditional update using stale availability decision (intentional).
    cur.execute('UPDATE COPY SET Status=%s WHERE Catalog_ID=%s AND Copy_Number=%s', ('Checked Out',1,1))
    return True, f'observed {status}; inserted Loan_ID={loan_id}'


#simulate borrowing
def broken_borrow(cur, patron, after_read):
    cur.execute('SELECT Simultaneous_Licenses FROM EBOOK WHERE Catalog_ID=%s', (2,))
    capacity = cur.fetchone()['Simultaneous_Licenses']
    cur.execute('SELECT COUNT(*) AS n FROM DIGITAL_ACCESS WHERE Catalog_ID=%s AND Access_End IS NULL', (2,))
    active = cur.fetchone()['n']
    after_read.wait(TIMEOUT)
    if active >= capacity:
        return False, f'observed active={active}, capacity={capacity}'
    cur.execute('''INSERT INTO DIGITAL_ACCESS (Library_Card_Number,Catalog_ID,Access_Begin,Access_End,Access_Type,Material_Type)
        VALUES (%s,%s,NOW(),NULL,%s,%s)''', (patron,2,'Download','EBOOK'))
    return True, f'observed active={active}, capacity={capacity}; inserted access'

#run selected operation for 20 workers at same time
def race(settings, database, label, operation):
    start = threading.Barrier(WORKERS)
    after_read = threading.Barrier(WORKERS)
    def worker(patron):
        try:
            with connect(settings,database) as conn, conn.cursor() as cur:
                cur.execute('SELECT CONNECTION_ID() AS id')
                connection_id = cur.fetchone()['id']
                start.wait(TIMEOUT)
                ok, message = operation(cur,patron,after_read)
                return patron,connection_id,'SUCCESS' if ok else 'REJECTED',message
        except Exception as exc:
            start.abort()
            after_read.abort()
            return patron,None,'ERROR',f'{type(exc).__name__}: {exc}'
    print(f'\n=== {label}: {WORKERS} simultaneous requests ===',flush=True)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(worker,range(1,WORKERS+1)))
    for patron,cid,status,message in results:
        print(f'Worker {patron:02d} | connection={cid} | {status}: {message}')
    successes = sum(r[2]=='SUCCESS' for r in results)
    errors = sum(r[2]=='ERROR' for r in results)
    print(f'Successful requests: {successes}/{WORKERS}; rejected: {WORKERS-successes-errors}; errors: {errors}')
    return successes,errors

#use a seperate connection to verify what was stored in the db
def verify(settings, database):
    with connect(settings,database) as conn, conn.cursor() as cur:
        queries = [
            '''SELECT c.Catalog_ID,c.Copy_Number,c.Status,COUNT(l.Loan_ID) AS Open_Loans
FROM COPY c LEFT JOIN LOAN l ON l.Catalog_ID=c.Catalog_ID AND l.Copy_Number=c.Copy_Number AND l.Return_Date IS NULL
WHERE c.Catalog_ID=1 AND c.Copy_Number=1 GROUP BY c.Catalog_ID,c.Copy_Number,c.Status''',
            '''SELECT Catalog_ID,Copy_Number,COUNT(*) AS Open_Loans FROM LOAN
WHERE Return_Date IS NULL GROUP BY Catalog_ID,Copy_Number HAVING COUNT(*)>1''',
            '''SELECT e.Catalog_ID,e.Simultaneous_Licenses,COUNT(a.Library_Card_Number) AS Active_Accesses,
COUNT(a.Library_Card_Number)-e.Simultaneous_Licenses AS Excess
FROM EBOOK e LEFT JOIN DIGITAL_ACCESS a ON a.Catalog_ID=e.Catalog_ID AND a.Access_End IS NULL
WHERE e.Catalog_ID=2 GROUP BY e.Catalog_ID,e.Simultaneous_Licenses''',
        ]
        results=[]
        print('\n=== SQL verification (fresh connection) ===')
        for sql in queries:
            print(sql+';')
            cur.execute(sql)
            rows=cur.fetchall(); results.append(rows)
            for row in rows: print(dict(row))
            if not rows: print('(no rows)')
        loans=results[0][0]['Open_Loans']; digital=results[2][0]['Active_Accesses']; capacity=results[2][0]['Simultaneous_Licenses']
        print(f'\nDouble checkout: {loans>1}; open loans={loans}, allowed=1')
        print(f'Excess digital borrowing: {digital>capacity}; active={digital}, capacity={capacity}')
        return loans,digital,capacity


#read connection arg, prepare db and run both tests
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user',default='root',help='MySQL user allowed to create a scratch database')
    parser.add_argument('--port',type=int,default=3306)
    args=parser.parse_args()
    settings=dict(host='127.0.0.1',port=args.port,user=args.user,password=getpass('Local MySQL password: '),charset='utf8mb4')
    database='pinecrest_d4_broken_'+secrets.token_hex(8)
    try:
        prepare(settings,database)
        physical=race(settings,database,'Broken checkout',broken_checkout)
        digital=race(settings,database,'Broken e-book borrowing',broken_borrow)
        loans,accesses,capacity=verify(settings,database)
        complete=physical[1]==digital[1]==0 and physical[0]==loans and digital[0]==accesses
        demonstrated=loans>1 and accesses>capacity
        print('\nRESULT:', 'BOTH RACES DEMONSTRATED' if complete and demonstrated else 'INCOMPLETE: inspect errors and SQL counts')
        return 0 if complete and demonstrated else 1
    except Exception as exc:
        print(f'Test failed: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 1
    finally:
        print('Scratch database name (if created):',database)
        print('No database is dropped or altered by this script. Evidence is retained.')


if __name__=='__main__':
    sys.exit(main())
