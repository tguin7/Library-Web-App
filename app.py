import hmac
import re
import secrets
import bcrypt
import pymysql
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
import db
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from config import SECRET_KEY

app = Flask(__name__)

#check that secret key is configured 
if not SECRET_KEY or SECRET_KEY == 'replace-with-a-random-secret':
    raise RuntimeError('Set a random SECRET_KEY in .env first.')

#configure session and cookie
app.config.update(SECRET_KEY=SECRET_KEY, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE='Lax')

#close connection when app ends
app.teardown_appcontext(db.close_db)

#rate limit using client IP
limiter = Limiter(get_remote_address, app=app, storage_uri="memory://")

#Generate token for session templates use
@app.context_processor
def csrf_context():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_urlsafe(32)
    return {'csrf_token': session['csrf']}

#verify token and reject req with invali tokens
@app.before_request
def check_csrf():
    if request.method == 'POST':
        token = session.get('csrf', '')
        if not token or not hmac.compare_digest(token, request.form.get('csrf', '')):
            abort(400, 'Invalid form token. Reload the page.')

#display home
@app.route('/')
def index():
    return render_template('index.html')

#new patron registration and validate info
@app.route('/register', methods=['GET', 'POST'])
def register():
    memberships, zips = db.registration_options()
    if request.method == 'POST':
        first, last, email, street, zip_code, membership = [request.form.get(k, '').strip() for k in ('first','last','email','street','zip','membership')]
        email = email.lower()
        password = request.form.get('password', '')
        phones = list(dict.fromkeys(p.strip() for p in request.form.get('phones','').splitlines() if p.strip()))
        error = None
        if not first or len(first)>60 or not last or len(last)>60 or not street or len(street)>150:
            error = 'Enter valid names and street address.'
        elif len(email)>120 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
            error = 'Enter a valid email.'
        elif not 8 <= len(password.encode('utf-8')) <= 72:
            error = 'Password must be 8–72 UTF-8 bytes.'
        elif not phones or any(len(p)>20 or not re.fullmatch(r'[0-9+(). -]{7,20}', p) or sum(c.isdigit() for c in p)<7 for p in phones):
            error = 'Enter valid phone numbers, one per line.'
        elif zip_code not in {z['Zip'] for z in zips} or membership not in {m['Membership_Type'] for m in memberships}:
            error = 'Choose a listed ZIP and membership.'
        if not error:
            try:
                hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
                card = db.register_patron(first,last,email,hashed,street,zip_code,membership,phones)
                flash(f'Registration successful. Library card: {card}. Please sign in.')
                return redirect(url_for('login'))
            except pymysql.err.IntegrityError as exc:
                error = 'Email already registered.' if exc.args[0] == 1062 else 'Registration violates a database constraint.'
            except pymysql.MySQLError:
                app.logger.exception('Registration database failure')
                error = 'Database error. Please try again.'
        flash(error)
    return render_template('register.html', memberships=memberships, zips=zips)

#login for staff and patrons,, limit unsuccesful login attempts
@app.route('/login', methods=['GET','POST'])
@limiter.limit("5 per minute", methods=["POST"], deduct_when=lambda response: response.status_code == 200)
def login():
    if request.method == 'POST':
        role = request.form.get('role','')
        email = request.form.get('email','').strip().lower()
        password = request.form.get('password','').encode()
        account = db.find_account(role,email) if role in ('patron','staff') and len(email)<=120 and 0<len(password)<=72 else None
        if account and bcrypt.checkpw(password, account['Password_Hash'].encode()):
            session.clear()
            session.update(account_id=account['account_id'], role=role, name=account['First_Name'])
            return redirect(url_for('dashboard'))
        flash('Invalid email, password or role.')
    return render_template('login.html')

#log out
@app.post('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

from functools import wraps
from datetime import date, datetime

#restrict access to routes based on role
def role_required(role):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            if not session.get('account_id'): return redirect(url_for('login'))
            if session.get('role')!=role: abort(403)
            return fn(*args,**kwargs)
        return wrapped
    return decorate

#validate ID
def positive(value):
    try:
        n=int(value)
        if 1<=n<=2147483647: return n
    except (ValueError,TypeError): pass
    raise db.RuleError('Enter a positive integer ID.')

#Get requested page 
def page_number():
    return max(1,min(100000,request.args.get('page',1,type=int)))

#convert timepstamp to datetime object
def stamp_value(key):
    try: return datetime.fromisoformat(request.form.get(key,''))
    except ValueError: raise db.RuleError('Invalid timestamp.')

#execute db operation and show result
def perform(fn):
    try:
        flash(fn())
    except db.RuleError as exc:
        flash(str(exc))
    except pymysql.MySQLError as exc:
        app.logger.exception('Database operation failed')
        flash('Database busy; retry the operation.' if exc.args[0] in (1205,1213) else 'Database rejected the operation. Verify the IDs and retry.')

#allow users to search and filter materials
@app.get('/catalog')
def catalog():
    f={k:request.args.get(k,'').strip() for k in ('title','creator','genre','language','year_min','year_max','type','isbn','sort','available')}
    for k in ('year_min','year_max'):
        if f[k]:
            try:
                f[k]=int(f[k])
                if not 1450<=f[k]<=2100: raise ValueError()
            except (ValueError,AssertionError): abort(400,'Invalid year.')
    if f['year_min'] and f['year_max'] and f['year_min']>f['year_max']: abort(400,'Invalid year range.')
    page=page_number(); rows,total=db.search_catalog(f,page)
    genres,languages=db.catalog_options()
    return render_template('catalog.html',rows=rows,total=total,page=page,pages=max(1,(total+19)//20),f=f,genres=genres,languages=languages)

#Display info about selected material
@app.get('/material/<int:cid>')
def material(cid):
    result=db.material_detail(cid)
    if not result: abort(404)
    item,creators,copies,digital=result
    return render_template('material.html',item=item,creators=creators,copies=copies,digital=digital)

#display dashboard
@app.get('/dashboard')
def dashboard():
    if not session.get('account_id'): return redirect(url_for('login'))
    if session.get('role')=='staff': return redirect(url_for('staff_desk'))
    if session.get('role')!='patron': abort(403)
    loans,holds,accesses=db.patron_dashboard(session['account_id'])
    return render_template('dashboard.html',loans=loans,holds=holds,accesses=accesses,fines=sum(l['Fine'] for l in loans))

#staff process physical checkouts and returns
@app.route('/staff',methods=['GET','POST'])
@role_required('staff')
def staff_desk():
    if request.method=='POST':
        def action():
            if request.form.get('action')=='checkout':
                n=db.checkout(session['account_id'],positive(request.form.get('card')),positive(request.form.get('cid')),positive(request.form.get('copy')))
                return f'Checkout successful. Loan ID: {n}.'
            if request.form.get('action')=='return':
                fine=db.return_loan(positive(request.form.get('loan')))
                return f'Return successful. Fine: ${fine:.2f}.'
            raise db.RuleError('Unknown operation.')
        perform(action)
        return redirect(url_for('staff_desk'))
    return render_template('staff.html')

#Allow a patron to place a hold
@app.post('/material/<int:cid>/hold')
@role_required('patron')
def hold(cid):
    def action():
        db.place_hold(session['account_id'],cid); return 'Hold placed.'
    perform(action)
    return redirect(url_for('material',cid=cid))

#allow user to borrow material
@app.post('/material/<int:cid>/borrow')
@role_required('patron')
def borrow(cid):
    def action():
        db.borrow_digital(session['account_id'],cid); return 'Digital access started.'
    perform(action)
    return redirect(url_for('material',cid=cid))

#allow user to cancel hold
@app.post('/material/<int:cid>/cancel')
@role_required('patron')
def cancel(cid):
    def action():
        db.cancel_hold(session['account_id'],cid,stamp_value('stamp')); return 'Hold cancelled.'
    perform(action)
    return redirect(url_for('dashboard'))

#End existing digital access
@app.post('/material/<int:cid>/end')
@role_required('patron')
def end(cid):
    def action():
        db.end_access(session['account_id'],cid,stamp_value('stamp')); return 'Digital access ended.'
    perform(action)
    return redirect(url_for('dashboard'))

#staff members generate and biew library reports
@app.get('/reports')
@role_required('staff')
def reports():
    report=request.args.get('report','overdue'); page=page_number()
    month=request.args.get('month',date.today().strftime('%Y-%m')); genre=request.args.get('genre','')
    genres,_=db.catalog_options()
    if report=='overdue': rows=db.overdue_report(page)
    elif report=='top':
        try:
            start=date.fromisoformat(month+'-01'); enddate=date(start.year+(start.month==12),start.month%12+1,1)
        except ValueError: abort(400,'Invalid month.')
        rows=db.top_titles(start,enddate)
    elif report=='genre': rows=db.genre_report(genre) if genre else []
    else: abort(400)
    return render_template('reports.html',report=report,rows=rows,page=page,month=month,genre=genre,genres=genres)

#rate limit 
@app.errorhandler(429)
def rate_limit(error):
    return ("Too many login attempts. Try again after one minute", 429)

if __name__=='__main__':
    app.run()
