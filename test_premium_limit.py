"""B4 integration test. Run from the Flask project folder against a test database."""
import secrets
import bcrypt
from app import app
import db


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run():
    card = None
    outstanding = []
    with app.app_context():
        try:
            # Test-only verification SQL, executed through db.py's fetch helper.
            rules = db.fetch('SELECT Max_Loans, Loan_Period FROM MEMBERSHIP_RULES WHERE Membership_Type=%s', ('Premium',))
            require(rules and rules[0]['Max_Loans'] == 10, 'Expected Premium limit of 10.')
            staff = db.find_account('staff', 'staff1@pinecrest.org')
            require(staff is not None, 'Seeded staff account missing.')
            copies = db.fetch('''SELECT c.Catalog_ID, c.Copy_Number FROM COPY c
                WHERE c.Status=%s AND NOT EXISTS (SELECT 1 FROM LOAN l
                WHERE l.Catalog_ID=c.Catalog_ID AND l.Copy_Number=c.Copy_Number
                AND l.Return_Date IS NULL)
                ORDER BY c.Catalog_ID,c.Copy_Number LIMIT %s''', ('Available', 11))
            require(len(copies) == 11, 'Need 11 available copies.')
            _, zips = db.registration_options()
            require(zips, 'ZIP_CODE must contain at least one row.')
            email = f'premium-test-{secrets.token_hex(8)}@example.com'
            hashed = bcrypt.hashpw(secrets.token_urlsafe(24).encode(), bcrypt.gensalt()).decode()
            card = db.register_patron('Premium', 'LimitTest', email, hashed,
                                      '123 Test St', zips[0]['Zip'], 'Premium', ['214-555-0100'])
            print(f'Test patron: {card} ({email})', flush=True)

            def count_open():
                n = db.fetch('SELECT COUNT(*) AS n FROM LOAN WHERE Library_Card_Number=%s AND Return_Date IS NULL', (card,))[0]['n']
                db.get_db().rollback()  # End the verification read snapshot.
                return n

            def checkout(copy):
                return db.checkout(staff['account_id'], card, copy['Catalog_ID'], copy['Copy_Number'])

            require(count_open() == 0, 'New patron should have no loans.')
            for i, copy in enumerate(copies[:10], 1):
                outstanding.append(checkout(copy))
                require(count_open() == i, f'Expected {i} open loans.')
                print(f'PASS: checkout {i}/10')

            extra = copies[10]
            try:
                loan = checkout(extra)
            except db.RuleError as exc:
                require(str(exc) == 'Patron has reached the loan limit.', f'Wrong rejection reason: {exc}')
                print(f'PASS: checkout 11 rejected: {exc}')
            else:
                outstanding.append(loan)
                raise AssertionError('Checkout 11 unexpectedly succeeded.')
            require(count_open() == 10, 'Rejected checkout changed loan count.')
            status = db.fetch('SELECT Status FROM COPY WHERE Catalog_ID=%s AND Copy_Number=%s', (extra['Catalog_ID'], extra['Copy_Number']))[0]['Status']
            db.get_db().rollback()
            require(status == 'Available', 'Rejected checkout changed copy status.')
            db.return_loan(outstanding[0])
            outstanding.pop(0)
            require(count_open() == 9, 'Return should reduce open loans to 9.')
            print('PASS: return frees one loan slot')
            outstanding.append(checkout(extra))
            require(count_open() == 10, 'Replacement checkout should restore count to 10.')
            print('PASS: replacement checkout succeeds')
        finally:
            # Return all remaining test loans using the real application logic.
            failures = []
            for loan in outstanding:
                try:
                    db.return_loan(loan)
                except Exception as exc:
                    failures.append((loan, str(exc)))
            if failures:
                raise RuntimeError(f'Cleanup failed; manually return these loans: {failures}')
            if card is not None:
                require(count_open() == 0, 'Cleanup left open loans.')
                print('Cleanup: all test loans returned; test patron and loan history retained.')
        print('PASS: Premium loan-limit integration test completed.')


if __name__ == '__main__':
    run()
