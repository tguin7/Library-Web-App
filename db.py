import pymysql
from flask import g
from config import DB_CONFIG

#open or reuse db connection
def get_db():
    if 'db' not in g:
        g.db = pymysql.connect(**DB_CONFIG, cursorclass=pymysql.cursors.DictCursor)
    return g.db


def close_db(error=None):
    conn = g.pop('db', None)
    if conn is not None:
        conn.close()

#Get membership type and zip codes
def registration_options():
    with get_db().cursor() as cur:
        cur.execute('SELECT Membership_Type FROM MEMBERSHIP_RULES ORDER BY Membership_Type')
        memberships = cur.fetchall()
        cur.execute('SELECT Zip, City, State FROM ZIP_CODE ORDER BY Zip')
        return memberships, cur.fetchall()

#register a person
def register_patron(first, last, email, password_hash, street, zip_code, membership, phones):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute('''INSERT INTO PATRON_MAIN
                (First_Name, Last_Name, Email_Address, Password_Hash, Street, Zip, Membership_Type, Join_Date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, CURRENT_DATE)''',
                (first, last, email, password_hash, street, zip_code, membership))
            card = cur.lastrowid
            cur.executemany('''INSERT INTO PATRON_PHONE (Library_Card_Number, Phone_Number)
                VALUES (%s, %s)''', [(card, phone) for phone in phones])
        conn.commit()
        return card
    except Exception:
        conn.rollback()
        raise

#find a patron or staff for login
def find_account(role, email):
    with get_db().cursor() as cur:
        if role == 'patron':
            cur.execute('''SELECT Library_Card_Number AS account_id, First_Name, Last_Name, Password_Hash
                FROM PATRON_MAIN WHERE Email_Address = %s''', (email,))
        elif role == 'staff':
            cur.execute('''SELECT Employee_ID AS account_id, First_Name, Last_Name, Password_Hash
                FROM STAFF WHERE Email_Address = %s''', (email,))
        else:
            raise ValueError('Invalid role')
        return cur.fetchone()


class RuleError(ValueError):
    pass


# Capacity and active usage are computed independently to avoid multiplying rows.
CAPACITY = '''SELECT m.Catalog_ID, m.Material_Type,
    CASE WHEN m.Material_Type = 'EBOOK' THEN e.Simultaneous_Licenses
         WHEN m.Material_Type = 'STREAMING_TITLE' THEN
           CASE WHEN s.License_Expiration >= CURRENT_DATE THEN s.Max_Concurrent_Streams ELSE 0 END
         ELSE 0 END AS capacity
    FROM MATERIAL m LEFT JOIN EBOOK e ON e.Catalog_ID=m.Catalog_ID
    LEFT JOIN STREAMING_TITLE s ON s.Catalog_ID=m.Catalog_ID'''


def fetch(sql, params=()):
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()

#genres and languages for catalog filters
def catalog_options():
    return (fetch('SELECT DISTINCT Genre FROM MATERIAL ORDER BY Genre'),
            fetch('SELECT DISTINCT Language FROM MATERIAL ORDER BY Language'))

#Apply search filters, sorting and pagination
def search_catalog(f, page):
    # Only fixed, developer-written fragments are appended; all values are bound.
    clauses, args = [], []
    for key, clause in [('title','m.Title LIKE %s'), ('creator', '''EXISTS (SELECT 1 FROM CREATES c JOIN CREATOR r ON r.Creator_ID=c.Creator_ID WHERE c.Catalog_ID=m.Catalog_ID AND r.Name LIKE %s)'''), ('genre','m.Genre=%s'), ('language','m.Language=%s'), ('year_min','m.Release_Year >= %s'), ('year_max','m.Release_Year <= %s'), ('type','m.Material_Type=%s'), ('isbn','EXISTS (SELECT 1 FROM BOOK b WHERE b.Catalog_ID=m.Catalog_ID AND b.ISBN=%s)')]:
        if f.get(key) not in ('', None):
            clauses.append(clause)
            args.append('%'+f[key]+'%' if key in ('title','creator') else f[key])
    if f.get('available'):
        clauses.append('''(EXISTS (SELECT 1 FROM COPY cp WHERE cp.Catalog_ID=m.Catalog_ID AND cp.Status='Available') OR
            (m.Material_Type IN ('EBOOK','STREAMING_TITLE') AND
             (SELECT cap.capacity FROM ('''+CAPACITY+''') cap WHERE cap.Catalog_ID=m.Catalog_ID) >
             (SELECT COUNT(*) FROM DIGITAL_ACCESS da WHERE da.Catalog_ID=m.Catalog_ID AND da.Access_End IS NULL)))''')
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    order = 'm.Release_Year, m.Catalog_ID' if f.get('sort')=='year' else 'm.Title, m.Catalog_ID'
    total = fetch('SELECT COUNT(*) AS n FROM MATERIAL m'+where,args)[0]['n']
    rows = fetch('SELECT m.Catalog_ID,m.Title,m.Release_Year,m.Genre,m.Language,m.Material_Type FROM MATERIAL m'+where+' ORDER BY '+order+' LIMIT %s OFFSET %s',args+[20,(page-1)*20])
    return rows,total

#Get material details
def material_detail(cid):
    rows = fetch('''SELECT m.*, p.Name AS Publisher, b.ISBN,b.Page_Count,b.Format,
        cd.Track_Count,cd.Total_Duration,d.Runtime,d.MPAA_Rating,d.Region_Code,
        e.File_Format,e.File_Size,s.Access_URL,s.License_Expiration
        FROM MATERIAL m JOIN PUBLISHER_MAIN p ON p.Publisher_ID=m.Publisher_ID
        LEFT JOIN BOOK b ON b.Catalog_ID=m.Catalog_ID
        LEFT JOIN MUSIC_CD cd ON cd.Catalog_ID=m.Catalog_ID
        LEFT JOIN DVD d ON d.Catalog_ID=m.Catalog_ID
        LEFT JOIN EBOOK e ON e.Catalog_ID=m.Catalog_ID
        LEFT JOIN STREAMING_TITLE s ON s.Catalog_ID=m.Catalog_ID WHERE m.Catalog_ID=%s''',(cid,))
    if not rows: return None
    item = rows[0]
    creators = fetch('''SELECT r.Name,c.Role FROM CREATES c JOIN CREATOR r ON r.Creator_ID=c.Creator_ID WHERE c.Catalog_ID=%s ORDER BY r.Name,c.Role''',(cid,))
    copies = fetch('''SELECT cp.Copy_Number,cp.Status,cp.`Condition`,sh.Location,sh.Section,se.Floor FROM COPY cp JOIN SHELF_MAIN sh ON sh.Shelf_ID=cp.Shelf_ID JOIN SECTION se ON se.Section=sh.Section WHERE cp.Catalog_ID=%s ORDER BY cp.Copy_Number''',(cid,))
    digital = fetch('''SELECT cap.capacity, (SELECT COUNT(*) FROM DIGITAL_ACCESS da WHERE da.Catalog_ID=cap.Catalog_ID AND da.Access_End IS NULL) AS active FROM ('''+CAPACITY+''') cap WHERE cap.Catalog_ID=%s''',(cid,))[0]
    return item,creators,copies,digital


from contextlib import contextmanager

#start transaction
@contextmanager
def transaction():
    conn=get_db()
    conn.begin()
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise

#lock records and check limits and availability also checks out physical copies
def checkout(staff, card, cid, copy):
    with transaction() as cur:
        # Patron first, then copy; read the count only after locking the patron.
        cur.execute('''SELECT p.Library_Card_Number,r.Max_Loans,r.Loan_Period FROM PATRON_MAIN p JOIN MEMBERSHIP_RULES r ON r.Membership_Type=p.Membership_Type WHERE p.Library_Card_Number=%s FOR UPDATE''',(card,))
        patron=cur.fetchone()
        if not patron: raise RuleError('Patron not found.')
        cur.execute('''SELECT COUNT(*) AS n FROM LOAN WHERE Library_Card_Number=%s AND Return_Date IS NULL''',(card,))
        if cur.fetchone()['n'] >= patron['Max_Loans']: raise RuleError('Patron has reached the loan limit.')
        cur.execute('SELECT Status FROM COPY WHERE Catalog_ID=%s AND Copy_Number=%s FOR UPDATE',(cid,copy))
        row=cur.fetchone()
        if not row or row['Status']!='Available': raise RuleError('Copy is not available.')
        cur.execute('''INSERT INTO LOAN (Checkout_Date,Due_Date,Return_Date,Fine,Library_Card_Number,Employee_ID,Catalog_ID,Copy_Number) VALUES (CURRENT_DATE,DATE_ADD(CURRENT_DATE,INTERVAL %s DAY),NULL,0,%s,%s,%s,%s)''',(patron['Loan_Period'],card,staff,cid,copy))
        loan=cur.lastrowid
        cur.execute("UPDATE COPY SET Status='Checked Out' WHERE Catalog_ID=%s AND Copy_Number=%s",(cid,copy))
        return loan


#lock recrods and return
def return_loan(loan):
    # Nonlocking lookup outside transaction to discover the lock keys.
    rows=fetch('SELECT Library_Card_Number,Catalog_ID,Copy_Number FROM LOAN WHERE Loan_ID=%s',(loan,))
    get_db().rollback()
    if not rows: raise RuleError('Loan not found.')
    row=rows[0]
    with transaction() as cur:
        cur.execute('''SELECT r.Fine_Rate FROM PATRON_MAIN p JOIN MEMBERSHIP_RULES r ON r.Membership_Type=p.Membership_Type WHERE p.Library_Card_Number=%s FOR UPDATE''',(row['Library_Card_Number'],))
        rate=cur.fetchone()['Fine_Rate']
        cur.execute('SELECT Status FROM COPY WHERE Catalog_ID=%s AND Copy_Number=%s FOR UPDATE',(row['Catalog_ID'],row['Copy_Number']))
        status=cur.fetchone()['Status']
        cur.execute('SELECT Return_Date FROM LOAN WHERE Loan_ID=%s FOR UPDATE',(loan,))
        if cur.fetchone()['Return_Date'] is not None: raise RuleError('Loan already returned.')
        cur.execute('''UPDATE LOAN SET Return_Date=CURRENT_DATE,Fine=GREATEST(DATEDIFF(CURRENT_DATE,Due_Date),0)*%s WHERE Loan_ID=%s''',(rate,loan))
        if status=='Checked Out':
            cur.execute("UPDATE COPY SET Status='Available' WHERE Catalog_ID=%s AND Copy_Number=%s",(row['Catalog_ID'],row['Copy_Number']))
        cur.execute('SELECT Fine FROM LOAN WHERE Loan_ID=%s',(loan,))
        return cur.fetchone()['Fine']

#lock patron and make a hold
def place_hold(card,cid):
    with transaction() as cur:
        cur.execute('SELECT Library_Card_Number FROM PATRON_MAIN WHERE Library_Card_Number=%s FOR UPDATE',(card,))
        if not cur.fetchone(): raise RuleError('Patron not found.')
        cur.execute("SELECT 1 FROM RESERVATION WHERE Library_Card_Number=%s AND Catalog_ID=%s AND Status='Pending'",(card,cid))
        if cur.fetchone(): raise RuleError('You already have a pending hold.')
        cur.execute("INSERT INTO RESERVATION (Library_Card_Number,Catalog_ID,Reservation_Date,Status) VALUES (%s,%s,NOW(),'Pending')",(card,cid))

#cancel hold
def cancel_hold(card,cid,stamp):
    with transaction() as cur:
        cur.execute("UPDATE RESERVATION SET Status='Cancelled' WHERE Library_Card_Number=%s AND Catalog_ID=%s AND Reservation_Date=%s AND Status='Pending'",(card,cid,stamp))
        if not cur.rowcount: raise RuleError('Pending hold not found.')

#check digital capacity an access
def borrow_digital(card,cid):
    with transaction() as cur:
        cur.execute('SELECT Material_Type FROM MATERIAL WHERE Catalog_ID=%s FOR UPDATE',(cid,))
        row=cur.fetchone()
        if not row or row['Material_Type'] not in ('EBOOK','STREAMING_TITLE'): raise RuleError('Not a digital title.')
        kind=row['Material_Type']
        cur.execute('SELECT capacity FROM ('+CAPACITY+') cap WHERE cap.Catalog_ID=%s',(cid,))
        capacity=cur.fetchone()['capacity'] or 0
        cur.execute('SELECT COUNT(*) AS n FROM DIGITAL_ACCESS WHERE Catalog_ID=%s AND Access_End IS NULL',(cid,))
        if cur.fetchone()['n']>=capacity: raise RuleError('No free digital licenses or streams.')
        cur.execute('SELECT 1 FROM DIGITAL_ACCESS WHERE Catalog_ID=%s AND Library_Card_Number=%s AND Access_End IS NULL',(cid,card))
        if cur.fetchone(): raise RuleError('You already have an active access.')
        cur.execute('''INSERT INTO DIGITAL_ACCESS (Library_Card_Number,Catalog_ID,Access_Begin,Access_End,Access_Type,Material_Type) VALUES (%s,%s,NOW(),NULL,%s,%s)''',(card,cid,'Download' if kind=='EBOOK' else 'Stream',kind))

#end digital access
def end_access(card,cid,stamp):
    with transaction() as cur:
        cur.execute('SELECT Catalog_ID FROM MATERIAL WHERE Catalog_ID=%s FOR UPDATE',(cid,))
        cur.fetchone()
        cur.execute('UPDATE DIGITAL_ACCESS SET Access_End=NOW() WHERE Library_Card_Number=%s AND Catalog_ID=%s AND Access_Begin=%s AND Access_End IS NULL',(card,cid,stamp))
        if not cur.rowcount: raise RuleError('Active access not found.')

#get loans, fines and active accesses
def patron_dashboard(card, page=1):
    loans=fetch('''SELECT l.Loan_ID,l.Catalog_ID,l.Copy_Number,m.Title,l.Checkout_Date,l.Due_Date,l.Return_Date,
        CASE WHEN l.Return_Date IS NULL THEN GREATEST(DATEDIFF(CURRENT_DATE,l.Due_Date),0)*r.Fine_Rate ELSE l.Fine END AS Fine
        FROM LOAN l JOIN MATERIAL m ON m.Catalog_ID=l.Catalog_ID JOIN PATRON_MAIN p ON p.Library_Card_Number=l.Library_Card_Number JOIN MEMBERSHIP_RULES r ON r.Membership_Type=p.Membership_Type WHERE l.Library_Card_Number=%s ORDER BY l.Return_Date IS NOT NULL,l.Checkout_Date DESC,l.Loan_ID DESC''',(card,))
    holds=fetch('''SELECT h.Catalog_ID,m.Title,h.Reservation_Date,h.Status FROM RESERVATION h JOIN MATERIAL m ON m.Catalog_ID=h.Catalog_ID WHERE h.Library_Card_Number=%s ORDER BY h.Reservation_Date DESC''',(card,))
    accesses=fetch('''SELECT a.Catalog_ID,m.Title,a.Access_Begin,a.Access_Type FROM DIGITAL_ACCESS a JOIN MATERIAL m ON m.Catalog_ID=a.Catalog_ID WHERE a.Library_Card_Number=%s AND a.Access_End IS NULL ORDER BY a.Access_Begin DESC''',(card,))
    return loans,holds,accesses


def overdue_report(page):
    return fetch('''SELECT l.Loan_ID,m.Title,l.Due_Date,p.Library_Card_Number,p.First_Name,p.Last_Name,p.Email_Address,p.Street,p.Zip,z.City,z.State,
        (SELECT GROUP_CONCAT(ph.Phone_Number ORDER BY ph.Phone_Number SEPARATOR ', ') FROM PATRON_PHONE ph WHERE ph.Library_Card_Number=p.Library_Card_Number) AS Phones,
        DATEDIFF(CURRENT_DATE,l.Due_Date)*r.Fine_Rate AS Fine
        FROM LOAN l JOIN MATERIAL m ON m.Catalog_ID=l.Catalog_ID JOIN PATRON_MAIN p ON p.Library_Card_Number=l.Library_Card_Number JOIN ZIP_CODE z ON z.Zip=p.Zip JOIN MEMBERSHIP_RULES r ON r.Membership_Type=p.Membership_Type WHERE l.Return_Date IS NULL AND l.Due_Date<CURRENT_DATE ORDER BY l.Due_Date,l.Loan_ID LIMIT 50 OFFSET %s''',((page-1)*50,))

#top 10 titles
def top_titles(start,end):
    return fetch('''SELECT m.Catalog_ID,m.Title,COUNT(*) AS Loans FROM LOAN l JOIN MATERIAL m ON m.Catalog_ID=l.Catalog_ID WHERE l.Checkout_Date >= %s AND l.Checkout_Date < %s GROUP BY m.Catalog_ID,m.Title ORDER BY Loans DESC,m.Catalog_ID LIMIT 10''',(start,end))

#count loans based on genre
def genre_report(genre):
    return fetch('''SELECT r.Membership_Type,COALESCE(x.Loans,0) AS Loans FROM MEMBERSHIP_RULES r LEFT JOIN (SELECT p.Membership_Type,COUNT(*) AS Loans FROM LOAN l JOIN PATRON_MAIN p ON p.Library_Card_Number=l.Library_Card_Number JOIN MATERIAL m ON m.Catalog_ID=l.Catalog_ID WHERE m.Genre=%s GROUP BY p.Membership_Type) x ON x.Membership_Type=r.Membership_Type ORDER BY r.Membership_Type''',(genre,))
