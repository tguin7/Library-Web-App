# Pinecrest Public Library 

A library management application for patrons and staff, emphasizing SQL query optimization and safe concurrent access. All application SQL is centralized in db.py using parameterized raw SQL.

## Technology Stack
- Backend: Python 3.10+, Flask
- Frontend: Jinja2, HTML, CSS
- Database: MySQL 8.0.18+ (InnoDB), PyMySQL
- Security: bcrypt, CSRF tokens, role-based access, Flask-Limiter

## Features
### Patron
    - Register and log in
    - Search and filter the catalog
    - View material details and availability
    - Place and cancel reservations
    - View loans, fines and borrowing history
    - Borrow e-books and start/end stream
### Staff
    - Log in with staff credentials
    - Check out and return physical copies
    - Enforce membership loan limits and calculate fines
    - View overdue loans and patron contact information
    - View loans by genre and membership type
    - View top 10 borrowed titles by month

## Project Structure
| File | Description |
| --- | --- |
| schema.sql | Creates normalized database and integrity constraints |
| load_data.sql | Generates repeatable synthetic data using a fixed random seed |
| app.py | Application SQL, transactions, and locking |
|db.py | Flask routes, authentication, request handling and validation |
| config.py | Database and application configuration |
| requirements.txt | Python dependencies |
| .env | Local credentials and secret key |
| indexes.sql | Creates the indexes designed for Part C |
| broken_test.py | Demonstrates race conditions with intentional unsafe implementation |
| safe_test.py | Tests corrected checkout and digital borrowing operations |
| templates | Jinja2 HTML templates |


## Setup
### 1. Requirements
Install MySQL 8.0.18+ or newer and Python 3.10+ or newer. Open a terminal project directory.
### 2. Create a virtual environment: 
`python -m venv .venv`. Activate with `source .venv/bin/activate` (Linux/WSL) or `.venv\Scripts\Activate.ps1` (Windows PowerShell).
### 3. Install Dependencies
`python -m pip install -r requirements.txt`.
### 4. Configure Environment Variables
 Copy `.env.example` to `.env` (`cp` on Linux, `Copy-Item` on PowerShell). Set DB credentials and generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`. Set SECRET_KEY to that value. Do not commit `.env`.
### 5. Create and Populate the Database
 If you already loaded the database, skip this step. On a fresh disposable database, execute `schema.sql` using MySQL Workbench or `mysql -u root -p < schema.sql` in a shell supporting input redirection. WARNING: schema.sql drops the existing pinecrest_library database. Set the load script's DB_CONFIG password locally as necessary, then run `python load_data.py` once. Do not rerun on populated data. The included script is unchanged and has a placeholder password.

### 6. Create Indexes(Part C)
 Execute `indexes.sql` using MySQL Workbench or MySQL command Line.
`mysql -u root -p < indexes.sql`
These indexes are designed to improve catalog searches, patron dashboards, staff reports and active digital access queries.

### 7. Add Concurrency Constraint(Part D3)
Execute the following SQL statement in MySQL Workbench:
```sql
USE pinecrest_library;

ALTER TABLE LOAN
ADD COLUMN Open_Copy VARCHAR(40)
GENERATED ALWAYS AS (
    IF(Return_Date IS NULL), CONCAT(Catalog_ID, '#', Copy_Number), NULL
) STORED,
ADD UNIQUE INDEX uq_one_open_loan(Open_Copy);
```

### 8. Run the Application
`python app.py `

Open this address in web browser:
http://127.0.0.1:5000

### 9. Test Accounts
| ROLE | Email | Password | 
| --- | --- | --- |
|Staff | staff1@pinecrest.org | password123 | Patron: patron1@example.com | password123 |
Synthetic accounts are only for local demonstration.

## Concurrency Testing(Part D4)
Both concurrency test scripts use MySQL account with permission to create temporary test databases. The safe test also requires permission to drop its temporary database.

### Broken Implementation(D4a)
Run:
`python broken_test.py`
Enter local MySQL password when prompted

### Safe Implementation(D4b)
Run:
`python safe_test.py`
The temporary database is automatically removed after testing

## Assumptions / schema notes
- Passwords are stored as salted bcrypt hashes; duplicate patron emails are prevented by a database constraint.
- Application SQL uses bound parameters, and protected routes enforce user roles.
- POST requests require CSRF tokens; failed login attempts are rate-limited to five per minute per client IP.
- Digital access simulates lending and streaming availability; it does not deliver actual media. E-book accesses are not automatically expired.
- Email uniqueness is enforced separately for patron and staff accounts. Registration ZIP codes are selected from the existing lookup table.
- Fines use current membership rules; payments are not tracked. Staff borrowing reports count physical loans.
- The loader uses a fixed reference date, while the application uses the current date/time. Overdue totals may therefore change over time.
- The application is intended for local coursework, not public production deployment.