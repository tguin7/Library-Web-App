# Pinecrest Public Library — Part B (B1–B6)

Flask, Jinja2, PyMySQL, HTML/CSS. Every application SQL statement is in `db.py`. The supplied `schema.sql` and `load_data.py` are unchanged. No ORM, migrations, or new indexes.

## Setup
1. Install MySQL 8.0.18+ and Python 3.10+. Open a terminal in this folder.
2. Create a virtual environment: `python -m venv .venv`. Activate with `source .venv/bin/activate` (Linux/WSL) or `.venv\Scripts\Activate.ps1` (Windows PowerShell).
3. `python -m pip install -r requirements.txt`.
4. Copy `.env.example` to `.env` (`cp` on Linux, `Copy-Item` on PowerShell). Set DB credentials and generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`. Set SECRET_KEY to that value. Do not commit `.env`.
5. If you already loaded the database, skip this step. On a fresh disposable database, execute `schema.sql` using MySQL Workbench or `mysql -u root -p < schema.sql` in a shell supporting input redirection. WARNING: schema.sql drops the existing pinecrest_library database. Set the load script's DB_CONFIG password locally as necessary, then run `python load_data.py` once. Do not rerun on populated data. The included script is unchanged and has a placeholder password.
6. Run `python app.py`, visit http://127.0.0.1:5000. If using WSL with MySQL on Windows, configure DB_HOST to the reachable Windows MySQL host if localhost fails.
7. Staff login: staff1@pinecrest.org / password123 (choose staff). Patron: patron1@example.com / password123 (choose patron). Synthetic accounts are only for local demonstration.

## Features
- B1 `/register`, `/login`: patron registration, multiple phones, database unique email, bcrypt, role sessions.
- B2 `/catalog`: eight filter types, all combinable, title/year ordering, 20 results per page.
- B3 `/material/<id>`: metadata, creators, copies/shelves or digital capacity.
- B4 `/staff`: checkout by card/catalog/copy IDs, return by loan ID.
- B5 material detail: place hold, borrow/start stream; patron dashboard: cancel/end access.
- B6 `/dashboard`, `/reports`: loans, fines, history; overdue contacts, monthly top 10, genre totals by membership.

See SQL_GUIDE.md for all query explanations and TESTING.md for manual MySQL verification. No live MySQL integration tests were run in the generation environment. Python compilation and Jinja syntax parsing passed.

## Assumptions / schema notes
- No schema modifications needed for B1–B6. ZIP choices are restricted to the existing lookup table. Email uniqueness is per role.
- Dates use MySQL's current date/time. The loader uses a fixed date, so overdue counts will change as time passes. An open loan/access has NULL return/end. Expired streaming titles have zero free capacity.
- Digital access is a database simulation, not actual media delivery. Patrons can explicitly end an access. No automatic expiration of e-book loans is specified or implemented.
- Fines use current membership rules, and no payments are tracked; all assessed/accrued fines are treated as owed. Reports count physical LOAN rows, not digital access events. The overdue report paginates 50 per page.
- Duplicate pending holds and duplicate active digital access for the same patron/title are refused. The schema timestamps have second resolution, so immediate reborrow/rehold within the same second can trigger a duplicate-key error; retry after the clock advances.
- Registration, checkout, return and digital writes are transactions. Locking is included as groundwork for Part D; membership rows are also locked by the join, which can reduce concurrency. Part D still needs dedicated concurrency tests, lock analysis and the D3 generated-column unique constraint. No D3 changes are applied here. Part C indexes are intentionally not installed, to preserve baseline measurements.
- Local coursework app: use a dedicated least-privilege MySQL account for real deployments, HTTPS, secure cookies and rate limiting before public exposure.
