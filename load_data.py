import random
import time
from datetime import date, datetime, timedelta
import bcrypt
import pymysql


# Configuration (update credentials as needed)
DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 3306,
    "user": "root",
    "password": "your_password_here",
    "database": "pinecrest_library",
    "charset": "utf8mb4",
    "autocommit": False,
}

SEED = 42
BATCH_SIZE = 10_000
TODAY = date(2026, 11, 29)

# Target volumes
NUM_PUBLISHERS = 500
NUM_CREATORS = 15_000
NUM_PATRONS = 20_000
NUM_STAFF = 50
NUM_MATERIALS = 50_000 # 20k Book, 10k CD, 10k DVD, 5k EBook, 5k Streaming
NUM_LOANS = 500_000
NUM_RESERVATIONS = 50_000
NUM_DIGITAL_ACCESS = 100_000

FIRST_NAMES = [
    "James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda",
    "David", "Elizabeth", "William", "Barbara", "Richard", "Susan", "Joseph", "Jessica",
    "Thomas", "Sarah", "Charles", "Karen", "Ana", "Ben", "Chen", "Priya", "Mateo", "Sofia"
]
LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis",
    "Rodriguez", "Martinez", "Hernandez", "Lopez", "Gonzalez", "Wilson", "Anderson",
    "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Ruiz", "Okafor", "Li", "Patel"
]
ADJECTIVES = [
    "Silent", "Hidden", "Lost", "Crimson", "Golden", "Eternal", "Broken", "Midnight",
    "Forgotten", "Distant", "Velvet", "Shattered", "Secret", "Bright", "Shadow", "Modern"
]
NOUNS = [
    "Echoes", "Horizon", "Empire", "Garden", "Labyrinth", "Chronicles", "Symphony",
    "Voyage", "Mirage", "Legacy", "Archive", "Frontier", "Algorithm", "Odyssey", "Storm"
]
GENRES = [
    "Fiction", "Science Fiction", "Fantasy", "Mystery", "Non-Fiction", "History",
    "Biography", "Science", "Technology", "Classic", "Jazz", "Rock", "Documentary", "Drama"
]
LANGUAGES = ["English", "Spanish", "French", "German", "Japanese", "Mandarin", "Italian"]
ROLES = ["Author", "Director", "Performer", "Narrator", "Editor", "Composer"]
CONDITIONS = ["New", "Good", "Fair", "Worn"]


def executemany_batched(cursor, sql, rows):
    for i in range(0, len(rows), BATCH_SIZE):
        cursor.executemany(sql, rows[i : i + BATCH_SIZE])


def pick_skewed_index(rng, total, hot_fraction=0.05, hot_prob=0.60):
    # 60% of picks come from the top 5% most popular items.
    hot_count = max(1, int(total * hot_fraction))
    if rng.random() < hot_prob:
        return rng.randint(0, hot_count - 1)
    return rng.randint(hot_count, total - 1)


def main():
    t0 = time.time()
    rng = random.Random(SEED)

    # Pre-compute one salted bcrypt hash for synthetic accounts (password: "password123")
    default_hash = bcrypt.hashpw(b"password123", bcrypt.gensalt(rounds=4)).decode("utf-8")

    conn = pymysql.connect(**DB_CONFIG)
    cur = conn.cursor()

    try:
        print("1. Loading ZIP_CODE, MEMBERSHIP_RULES, SECTION, SHELF_MAIN...")
        zips = [
            ("75023", "Plano", "TX"), ("75024", "Plano", "TX"), ("75025", "Plano", "TX"),
            ("75074", "Plano", "TX"), ("75075", "Plano", "TX"), ("75080", "Richardson", "TX"),
            ("75081", "Richardson", "TX"), ("75201", "Dallas", "TX"), ("75204", "Dallas", "TX"),
            ("75001", "Addison", "TX"), ("75013", "Allen", "TX"), ("75034", "Frisco", "TX"),
        ]
        cur.executemany("INSERT INTO ZIP_CODE (Zip, City, State) VALUES (%s, %s, %s)", zips)
        zip_codes = [z[0] for z in zips]

        memberships = [
            ("Standard", 5, 14, 0.25),
            ("Premium", 10, 21, 0.15),
            ("Student", 5, 14, 0.10),
        ]
        cur.executemany(
            "INSERT INTO MEMBERSHIP_RULES (Membership_Type, Max_Loans, Loan_Period, Fine_Rate) VALUES (%s, %s, %s, %s)",
            memberships,
        )
        mem_map = {m[0]: (m[1], m[2], m[3]) for m in memberships}
        mem_types = list(mem_map.keys())

        sections = [
            ("Fiction Wing", 1), ("Non-Fiction Wing", 2), ("Media Room", 1),
            ("Reference Hall", 3), ("Children & Teens", 1), ("Archives", 3),
        ]
        cur.executemany("INSERT INTO SECTION (Section, Floor) VALUES (%s, %s)", sections)
        section_names = [s[0] for s in sections]

        shelves = [
            (f"{section_names[i % len(section_names)]} Row {i // 10 + 1}-{i % 10 + 1}", section_names[i % len(section_names)])
            for i in range(1, 201)
        ]
        cur.executemany("INSERT INTO SHELF_MAIN (Location, Section) VALUES (%s, %s)", shelves)
        conn.commit()

        print(f"2. Loading {NUM_PUBLISHERS} PUBLISHER_MAIN and {NUM_CREATORS} CREATOR rows...")
        publishers = [
            (
                f"Publisher House {i}",
                f"{rng.randint(100, 9999)} Main St",
                rng.choice(zip_codes),
                f"555-{rng.randint(100,999)}-{rng.randint(1000,9999)}",
                f"https://www.publisher{i}.example.com",
            )
            for i in range(1, NUM_PUBLISHERS + 1)
        ]
        executemany_batched(
            cur,
            "INSERT INTO PUBLISHER_MAIN (Name, Street, Zip, Phone_Number, Website) VALUES (%s, %s, %s, %s, %s)",
            publishers,
        )

        creators = [
            (
                f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)} {i}",
                f"Biography for creator {i}.",
            )
            for i in range(1, NUM_CREATORS + 1)
        ]
        executemany_batched(cur, "INSERT INTO CREATOR (Name, Biography) VALUES (%s, %s)", creators)
        conn.commit()

        print(f"3. Loading {NUM_STAFF} STAFF, {NUM_PATRONS} PATRON_MAIN, and PATRON_PHONE rows...")
        staff_rows = [
            (
                rng.choice(FIRST_NAMES),
                rng.choice(LAST_NAMES),
                f"staff{i}@pinecrest.org",
                default_hash,
                f"469-555-{1000 + i:04d}",
                rng.choice(["Librarian", "Circulation Clerk", "Archivist", "Branch Manager"]),
                TODAY - timedelta(days=rng.randint(30, 3000)),
            )
            for i in range(1, NUM_STAFF + 1)
        ]
        executemany_batched(
            cur,
            "INSERT INTO STAFF (First_Name, Last_Name, Email_Address, Password_Hash, Phone_Number, Job_Title, Hire_Date) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            staff_rows,
        )

        patron_rows = []
        patron_phones = []
        patron_mem = {}
        for i in range(1, NUM_PATRONS + 1):
            mtype = rng.choices(mem_types, weights=[0.6, 0.2, 0.2])[0]
            patron_mem[i] = mtype
            patron_rows.append((
                rng.choice(FIRST_NAMES),
                rng.choice(LAST_NAMES),
                f"patron{i}@example.com",
                default_hash,
                f"{rng.randint(100, 9999)} Oak Ave",
                rng.choice(zip_codes),
                mtype,
                TODAY - timedelta(days=rng.randint(1, 2000)),
            ))
            patron_phones.append((i, f"214-555-{rng.randint(1000, 9999)}"))
            if i % 4 == 0:
                patron_phones.append((i, f"972-555-{rng.randint(1000, 9999)}"))

        executemany_batched(
            cur,
            "INSERT INTO PATRON_MAIN (First_Name, Last_Name, Email_Address, Password_Hash, Street, Zip, Membership_Type, Join_Date) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            patron_rows,
        )
        executemany_batched(
            cur,
            "INSERT IGNORE INTO PATRON_PHONE (Library_Card_Number, Phone_Number) VALUES (%s, %s)",
            patron_phones,
        )
        conn.commit()

        print(f"4. Loading {NUM_MATERIALS} MATERIAL rows, subclasses, and CREATES...")
        # 1..20000 BOOK, 20001..30000 MUSIC_CD, 30001..40000 DVD, 40001..45000 EBOOK, 45001..50000 STREAMING_TITLE
        material_rows = []
        book_rows, cd_rows, dvd_rows, ebook_rows, stream_rows = [], [], [], [], []
        creates_rows = []
        physical_materials = []   # (catalog_id, material_type)
        digital_materials = []    # (catalog_id, material_type)

        for cid in range(1, NUM_MATERIALS + 1):
            if cid <= 20_000:
                mtype = "BOOK"
                book_rows.append((cid, f"978-0-{cid:07d}-{cid % 10}", rng.randint(80, 900), rng.choice(["Hardcover", "Paperback"])))
                physical_materials.append((cid, mtype))
            elif cid <= 30_000:
                mtype = "MUSIC_CD"
                cd_rows.append((cid, rng.randint(8, 22), rng.randint(30, 80)))
                physical_materials.append((cid, mtype))
            elif cid <= 40_000:
                mtype = "DVD"
                dvd_rows.append((cid, rng.randint(75, 185), rng.choice(["G", "PG", "PG-13", "R"]), rng.randint(1, 6)))
                physical_materials.append((cid, mtype))
            elif cid <= 45_000:
                mtype = "EBOOK"
                ebook_rows.append((cid, rng.choice(["EPUB", "PDF", "AZW3"]), round(rng.uniform(1.5, 45.0), 2), rng.randint(3, 25)))
                digital_materials.append((cid, mtype))
            else:
                mtype = "STREAMING_TITLE"
                stream_rows.append((cid, f"https://stream.pinecrest.org/watch/{cid}", TODAY + timedelta(days=rng.randint(60, 900)), rng.randint(5, 50)))
                digital_materials.append((cid, mtype))

            title = f"The {rng.choice(ADJECTIVES)} {rng.choice(NOUNS)} {cid}"
            material_rows.append((
                title,
                rng.randint(1950, 2026),
                rng.choice(GENRES),
                rng.choice(LANGUAGES),
                mtype,
                rng.randint(1, NUM_PUBLISHERS),
            ))
            creates_rows.append((rng.randint(1, NUM_CREATORS), cid, rng.choice(ROLES)))
            if cid % 3 == 0:
                creates_rows.append((rng.randint(1, NUM_CREATORS), cid, rng.choice(ROLES)))

        executemany_batched(
            cur,
            "INSERT INTO MATERIAL (Title, Release_Year, Genre, Language, Material_Type, Publisher_ID) VALUES (%s, %s, %s, %s, %s, %s)",
            material_rows,
        )
        executemany_batched(cur, "INSERT INTO BOOK (Catalog_ID, ISBN, Page_Count, Format) VALUES (%s, %s, %s, %s)", book_rows)
        executemany_batched(cur, "INSERT INTO MUSIC_CD (Catalog_ID, Track_Count, Total_Duration) VALUES (%s, %s, %s)", cd_rows)
        executemany_batched(cur, "INSERT INTO DVD (Catalog_ID, Runtime, MPAA_Rating, Region_Code) VALUES (%s, %s, %s, %s)", dvd_rows)
        executemany_batched(cur, "INSERT INTO EBOOK (Catalog_ID, File_Format, File_Size, Simultaneous_Licenses) VALUES (%s, %s, %s, %s)", ebook_rows)
        executemany_batched(cur, "INSERT INTO STREAMING_TITLE (Catalog_ID, Access_URL, License_Expiration, Max_Concurrent_Streams) VALUES (%s, %s, %s, %s)", stream_rows)
        executemany_batched(cur, "INSERT IGNORE INTO CREATES (Creator_ID, Catalog_ID, Role) VALUES (%s, %s, %s)", creates_rows)
        conn.commit()

        print("5. Loading 100,000+ physical COPY rows...")
        copy_rows = []
        all_copies = []  # (catalog_id, copy_no)
        for idx, (cid, mtype) in enumerate(physical_materials):
            # 3 copies for popular titles (top 10%), 2-3 for others -> ~104,000 copies
            n_copies = 4 if idx < 2_000 else (3 if idx % 2 == 0 else 2)
            for cno in range(1, n_copies + 1):
                status = "Available"
                if rng.random() < 0.02:
                    status = rng.choice(["Lost", "Damaged"])
                copy_rows.append((
                    cid,
                    cno,
                    status,
                    TODAY - timedelta(days=rng.randint(30, 2500)),
                    rng.choice(CONDITIONS),
                    rng.randint(1, 200),
                    mtype,
                ))
                all_copies.append((cid, cno))

        executemany_batched(
            cur,
            "INSERT INTO COPY (Catalog_ID, Copy_Number, Status, Acquired_Date, `Condition`, Shelf_ID, Material_Type) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            copy_rows,
        )
        conn.commit()

        print(f"6. Loading {NUM_LOANS} LOAN rows (~90% returned, ~5% active, ~5% overdue)...")
        num_overdue = int(NUM_LOANS * 0.05)   # 25,000 overdue (Return_Date IS NULL, Due_Date < TODAY)
        num_active = int(NUM_LOANS * 0.05)    # 25,000 active  (Return_Date IS NULL, Due_Date >= TODAY)
        num_returned = NUM_LOANS - num_overdue - num_active  # 450,000 returned

        # Reserve 50,000 distinct copies for the open loans so at most 1 open loan per copy exists
        open_copy_pool = rng.sample(all_copies, num_overdue + num_active)
        checked_out_copies = []
        loan_rows = []

        # Returned loans (skewed toward popular copies)
        total_copies = len(all_copies)
        for _ in range(num_returned):
            cid, cno = all_copies[pick_skewed_index(rng, total_copies)]
            card_no = rng.randint(1, NUM_PATRONS)
            _, loan_period, fine_rate = mem_map[patron_mem[card_no]]
            checkout = TODAY - timedelta(days=rng.randint(25, 1000))
            due = checkout + timedelta(days=loan_period)
            late_days = rng.randint(1, 15) if rng.random() < 0.12 else 0
            ret = due + timedelta(days=late_days) if late_days > 0 else checkout + timedelta(days=rng.randint(1, loan_period))
            fine = round(late_days * fine_rate, 2)
            loan_rows.append((checkout, due, ret, fine, card_no, rng.randint(1, NUM_STAFF), cid, cno))

        # Active (not yet due) loans
        for i in range(num_active):
            cid, cno = open_copy_pool[i]
            card_no = rng.randint(1, NUM_PATRONS)
            _, loan_period, _ = mem_map[patron_mem[card_no]]
            checkout = TODAY - timedelta(days=rng.randint(0, loan_period - 1))
            due = checkout + timedelta(days=loan_period)
            loan_rows.append((checkout, due, None, 0.00, card_no, rng.randint(1, NUM_STAFF), cid, cno))
            checked_out_copies.append((cid, cno))

        # Overdue loans (Return_Date IS NULL and Due_Date < TODAY)
        for i in range(num_active, num_active + num_overdue):
            cid, cno = open_copy_pool[i]
            card_no = rng.randint(1, NUM_PATRONS)
            _, loan_period, fine_rate = mem_map[patron_mem[card_no]]
            overdue_days = rng.randint(1, 45)
            due = TODAY - timedelta(days=overdue_days)
            checkout = due - timedelta(days=loan_period)
            fine = round(overdue_days * fine_rate, 2)
            loan_rows.append((checkout, due, None, fine, card_no, rng.randint(1, NUM_STAFF), cid, cno))
            checked_out_copies.append((cid, cno))

        executemany_batched(
            cur,
            "INSERT INTO LOAN (Checkout_Date, Due_Date, Return_Date, Fine, Library_Card_Number, Employee_ID, Catalog_ID, Copy_Number) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            loan_rows,
        )
        executemany_batched(
            cur,
            "UPDATE COPY SET Status = 'Checked Out' WHERE Catalog_ID = %s AND Copy_Number = %s",
            checked_out_copies,
        )
        conn.commit()

        print(f"7. Loading {NUM_RESERVATIONS} RESERVATION rows (skewed)...")
        res_rows = []
        base_dt = datetime(2025, 1, 1, 8, 0, 0)
        for i in range(NUM_RESERVATIONS):
            cid = pick_skewed_index(rng, NUM_MATERIALS) + 1
            card_no = rng.randint(1, NUM_PATRONS)
            # Adding unique seconds offset prevents PK collisions on (Library_Card_Number, Catalog_ID, Reservation_Date)
            res_dt = base_dt + timedelta(seconds=i * 1100 + rng.randint(0, 999))
            status = rng.choices(["Pending", "Fulfilled", "Cancelled"], weights=[0.20, 0.65, 0.15])[0]
            res_rows.append((card_no, cid, res_dt, status))

        executemany_batched(
            cur,
            "INSERT INTO RESERVATION (Library_Card_Number, Catalog_ID, Reservation_Date, Status) VALUES (%s, %s, %s, %s)",
            res_rows,
        )
        conn.commit()

        print(f"8. Loading {NUM_DIGITAL_ACCESS} DIGITAL_ACCESS rows (skewed)...")
        da_rows = []
        total_digital = len(digital_materials)
        for i in range(NUM_DIGITAL_ACCESS):
            cid, mtype = digital_materials[pick_skewed_index(rng, total_digital)]
            card_no = rng.randint(1, NUM_PATRONS)
            begin_dt = base_dt + timedelta(seconds=i * 550 + rng.randint(0, 499))
            # ~5% currently active (Access_End IS NULL)
            end_dt = None if rng.random() < 0.05 else begin_dt + timedelta(hours=rng.randint(1, 336))
            atype = "Download" if mtype == "EBOOK" else "Stream"
            da_rows.append((card_no, cid, begin_dt, end_dt, atype, mtype))

        executemany_batched(
            cur,
            "INSERT INTO DIGITAL_ACCESS (Library_Card_Number, Catalog_ID, Access_Begin, Access_End, Access_Type, Material_Type) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            da_rows,
        )
        conn.commit()

        print("\n=== Final Table Row Counts ===")
        tables = [
            "ZIP_CODE", "MEMBERSHIP_RULES", "SECTION", "SHELF_MAIN",
            "PUBLISHER_MAIN", "CREATOR", "STAFF", "PATRON_MAIN", "PATRON_PHONE",
            "MATERIAL", "BOOK", "MUSIC_CD", "DVD", "EBOOK", "STREAMING_TITLE",
            "CREATES", "COPY", "LOAN", "RESERVATION", "DIGITAL_ACCESS",
        ]
        for tbl in tables:
            cur.execute(f"SELECT COUNT(*) FROM {tbl}")
            cnt = cur.fetchone()[0]
            print(f"{tbl:<20} {cnt:>10,}")

        cur.execute("SELECT COUNT(*) FROM LOAN WHERE Return_Date IS NULL AND Due_Date < %s", (TODAY,))
        overdue_cnt = cur.fetchone()[0]
        print(f"\nOverdue loans: {overdue_cnt:,} ({overdue_cnt / NUM_LOANS * 100:.2f}%)")
        print(f"Completed in {time.time() - t0:.1f}s")

    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
