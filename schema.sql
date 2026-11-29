-- Pinecrest Public Library Schema
DROP DATABASE IF EXISTS pinecrest_library;
CREATE DATABASE pinecrest_library CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE pinecrest_library;

-- Normalized Lookup Tables
CREATE TABLE ZIP_CODE (
    Zip   CHAR(10) PRIMARY KEY,
    City  VARCHAR(100) NOT NULL,
    State CHAR(2) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE MEMBERSHIP_RULES (
    Membership_Type VARCHAR(30) PRIMARY KEY,
    Max_Loans       INT NOT NULL CHECK (Max_Loans > 0),
    Loan_Period     INT NOT NULL CHECK (Loan_Period > 0),
    Fine_Rate       DECIMAL(5,2) NOT NULL CHECK (Fine_Rate >= 0)
) ENGINE=InnoDB;

CREATE TABLE SECTION (
    Section VARCHAR(60) PRIMARY KEY,
    Floor   INT NOT NULL
) ENGINE=InnoDB;

-- People & Organizations
CREATE TABLE PATRON_MAIN (
    Library_Card_Number INT AUTO_INCREMENT PRIMARY KEY,
    First_Name          VARCHAR(60) NOT NULL,
    Last_Name           VARCHAR(60) NOT NULL,
    Email_Address       VARCHAR(120) NOT NULL UNIQUE,
    Password_Hash       VARCHAR(255) NOT NULL,
    Street              VARCHAR(150) NOT NULL,
    Zip                 CHAR(10) NOT NULL,
    Membership_Type     VARCHAR(30) NOT NULL,
    Join_Date           DATE NOT NULL,
    CONSTRAINT fk_patron_zip FOREIGN KEY (Zip)
        REFERENCES ZIP_CODE(Zip)
        ON DELETE RESTRICT, -- Prevent deleting a zip code still used by patrons.
    CONSTRAINT fk_patron_membership FOREIGN KEY (Membership_Type)
        REFERENCES MEMBERSHIP_RULES(Membership_Type)
        ON DELETE RESTRICT  -- Prevent deleting a membership tier while patrons hold it.
) ENGINE=InnoDB;

CREATE TABLE PATRON_PHONE (
    Library_Card_Number INT NOT NULL,
    Phone_Number        VARCHAR(20) NOT NULL,
    PRIMARY KEY (Library_Card_Number, Phone_Number),
    CONSTRAINT fk_phone_patron FOREIGN KEY (Library_Card_Number)
        REFERENCES PATRON_MAIN(Library_Card_Number)
        ON DELETE CASCADE   -- Phone numbers belong solely to the patron and should be removed if the patron is deleted.
) ENGINE=InnoDB;

CREATE TABLE STAFF (
    Employee_ID   INT AUTO_INCREMENT PRIMARY KEY,
    First_Name    VARCHAR(60) NOT NULL,
    Last_Name     VARCHAR(60) NOT NULL,
    Email_Address VARCHAR(120) NOT NULL UNIQUE,
    Password_Hash VARCHAR(255) NOT NULL,
    Phone_Number  VARCHAR(20) NOT NULL,
    Job_Title     VARCHAR(80) NOT NULL,
    Hire_Date     DATE NOT NULL
) ENGINE=InnoDB;

CREATE TABLE PUBLISHER_MAIN (
    Publisher_ID INT AUTO_INCREMENT PRIMARY KEY,
    Name         VARCHAR(150) NOT NULL,
    Street       VARCHAR(150) NOT NULL,
    Zip          CHAR(10) NOT NULL,
    Phone_Number VARCHAR(20),
    Website      VARCHAR(255),
    CONSTRAINT fk_publisher_zip FOREIGN KEY (Zip)
        REFERENCES ZIP_CODE(Zip)
        ON DELETE RESTRICT  -- Prevent deleting a zip code still referenced by a publisher.
) ENGINE=InnoDB;


-- Catalog: MATERIAL & Subclasses
CREATE TABLE MATERIAL (
    Catalog_ID    INT AUTO_INCREMENT PRIMARY KEY,
    Title         VARCHAR(255) NOT NULL,
    Release_Year  SMALLINT NOT NULL CHECK (Release_Year BETWEEN 1450 AND 2100),
    Genre         VARCHAR(60) NOT NULL,
    Language      VARCHAR(40) NOT NULL,
    Material_Type ENUM('BOOK', 'MUSIC_CD', 'DVD', 'EBOOK', 'STREAMING_TITLE') NOT NULL,
    Publisher_ID  INT NOT NULL,
    UNIQUE KEY uq_material_catalog_type (Catalog_ID, Material_Type),
    CONSTRAINT fk_material_publisher FOREIGN KEY (Publisher_ID)
        REFERENCES PUBLISHER_MAIN(Publisher_ID)
        ON DELETE RESTRICT  -- Prevent deleting a publisher that still has cataloged materials.
) ENGINE=InnoDB;

CREATE TABLE BOOK (
    Catalog_ID INT PRIMARY KEY,
    ISBN       VARCHAR(20) NOT NULL UNIQUE,
    Page_Count INT NOT NULL CHECK (Page_Count > 0),
    Format     ENUM('Hardcover', 'Paperback') NOT NULL,
    CONSTRAINT fk_book_material FOREIGN KEY (Catalog_ID)
        REFERENCES MATERIAL(Catalog_ID)
        ON DELETE CASCADE   -- Subclass row cannot exist without its parent material.
) ENGINE=InnoDB;

CREATE TABLE MUSIC_CD (
    Catalog_ID     INT PRIMARY KEY,
    Track_Count    INT NOT NULL CHECK (Track_Count > 0),
    Total_Duration INT NOT NULL CHECK (Total_Duration > 0),
    CONSTRAINT fk_cd_material FOREIGN KEY (Catalog_ID)
        REFERENCES MATERIAL(Catalog_ID)
        ON DELETE CASCADE   -- Subclass row cannot exist without its parent material.
) ENGINE=InnoDB;

CREATE TABLE DVD (
    Catalog_ID  INT PRIMARY KEY,
    Runtime     INT NOT NULL CHECK (Runtime > 0),
    MPAA_Rating VARCHAR(10) NOT NULL,
    Region_Code TINYINT NOT NULL CHECK (Region_Code BETWEEN 0 AND 8),
    CONSTRAINT fk_dvd_material FOREIGN KEY (Catalog_ID)
        REFERENCES MATERIAL(Catalog_ID)
        ON DELETE CASCADE   -- Subclass row cannot exist without its parent material.
) ENGINE=InnoDB;

CREATE TABLE EBOOK (
    Catalog_ID            INT PRIMARY KEY,
    File_Format           VARCHAR(20) NOT NULL,
    File_Size             DECIMAL(8,2) NOT NULL CHECK (File_Size > 0),
    Simultaneous_Licenses INT NOT NULL CHECK (Simultaneous_Licenses >= 0),
    CONSTRAINT fk_ebook_material FOREIGN KEY (Catalog_ID)
        REFERENCES MATERIAL(Catalog_ID)
        ON DELETE CASCADE   -- Subclass row cannot exist without its parent material.
) ENGINE=InnoDB;

CREATE TABLE STREAMING_TITLE (
    Catalog_ID             INT PRIMARY KEY,
    Access_URL             VARCHAR(255) NOT NULL,
    License_Expiration     DATE NOT NULL,
    Max_Concurrent_Streams INT NOT NULL CHECK (Max_Concurrent_Streams >= 0),
    CONSTRAINT fk_streaming_material FOREIGN KEY (Catalog_ID)
        REFERENCES MATERIAL(Catalog_ID)
        ON DELETE CASCADE   -- Subclass row cannot exist without its parent material.
) ENGINE=InnoDB;

CREATE TABLE CREATOR (
    Creator_ID INT AUTO_INCREMENT PRIMARY KEY,
    Name       VARCHAR(150) NOT NULL,
    Biography  TEXT
) ENGINE=InnoDB;

CREATE TABLE CREATES (
    Creator_ID INT NOT NULL,
    Catalog_ID INT NOT NULL,
    Role       VARCHAR(50) NOT NULL,
    PRIMARY KEY (Creator_ID, Catalog_ID, Role),
    CONSTRAINT fk_creates_creator FOREIGN KEY (Creator_ID)
        REFERENCES CREATOR(Creator_ID)
        ON DELETE RESTRICT, -- Prevent deleting a creator still credited on cataloged materials.
    CONSTRAINT fk_creates_material FOREIGN KEY (Catalog_ID)
        REFERENCES MATERIAL(Catalog_ID)
        ON DELETE CASCADE   -- Remove creator associations if the material is deleted.
) ENGINE=InnoDB;

-- Shelves, Copies, Loans, Reservations, Digital Access
CREATE TABLE SHELF_MAIN (
    Shelf_ID INT AUTO_INCREMENT PRIMARY KEY,
    Location VARCHAR(100) NOT NULL,
    Section  VARCHAR(60) NOT NULL,
    CONSTRAINT fk_shelf_section FOREIGN KEY (Section)
        REFERENCES SECTION(Section)
        ON DELETE RESTRICT  -- Prevent deleting a section that still contains shelves.
) ENGINE=InnoDB;

CREATE TABLE COPY (
    Catalog_ID    INT NOT NULL,
    Copy_Number   INT NOT NULL CHECK (Copy_Number > 0),
    Status        ENUM('Available', 'Checked Out', 'Lost', 'Damaged') NOT NULL DEFAULT 'Available',
    Acquired_Date DATE NOT NULL,
    `Condition`   VARCHAR(40) NOT NULL,
    Shelf_ID      INT NOT NULL,
    Material_Type ENUM('BOOK', 'MUSIC_CD', 'DVD', 'EBOOK', 'STREAMING_TITLE') NOT NULL,
    PRIMARY KEY (Catalog_ID, Copy_Number),
    CONSTRAINT chk_copy_physical_only CHECK (Material_Type IN ('BOOK', 'MUSIC_CD', 'DVD')),
    CONSTRAINT fk_copy_material FOREIGN KEY (Catalog_ID, Material_Type)
        REFERENCES MATERIAL(Catalog_ID, Material_Type)
        ON DELETE RESTRICT, -- Prevent deleting a material while physical copies exist.
    CONSTRAINT fk_copy_shelf FOREIGN KEY (Shelf_ID)
        REFERENCES SHELF_MAIN(Shelf_ID)
        ON DELETE RESTRICT  -- Prevent deleting a shelf that still holds copies.
) ENGINE=InnoDB;

CREATE TABLE LOAN (
    Loan_ID             INT AUTO_INCREMENT PRIMARY KEY,
    Checkout_Date       DATE NOT NULL,
    Due_Date            DATE NOT NULL,
    Return_Date         DATE NULL,
    Fine                DECIMAL(7,2) NOT NULL DEFAULT 0.00 CHECK (Fine >= 0),
    Library_Card_Number INT NOT NULL,
    Employee_ID         INT NOT NULL,
    Catalog_ID          INT NOT NULL,
    Copy_Number         INT NOT NULL,
    CONSTRAINT chk_loan_dates CHECK (
        Due_Date > Checkout_Date AND (Return_Date IS NULL OR Return_Date >= Checkout_Date)
    ),
    CONSTRAINT fk_loan_patron FOREIGN KEY (Library_Card_Number)
        REFERENCES PATRON_MAIN(Library_Card_Number)
        ON DELETE RESTRICT, -- Preserve loan and fine history for patrons.
    CONSTRAINT fk_loan_staff FOREIGN KEY (Employee_ID)
        REFERENCES STAFF(Employee_ID)
        ON DELETE RESTRICT, -- Preserve audit trail of which staff member processed the checkout.
    CONSTRAINT fk_loan_copy FOREIGN KEY (Catalog_ID, Copy_Number)
        REFERENCES COPY(Catalog_ID, Copy_Number)
        ON DELETE RESTRICT  -- Preserve circulation history; do not delete copies with loan records.
) ENGINE=InnoDB;

CREATE TABLE RESERVATION (
    Library_Card_Number INT NOT NULL,
    Catalog_ID          INT NOT NULL,
    Reservation_Date    DATETIME NOT NULL,
    Status              ENUM('Pending', 'Fulfilled', 'Cancelled') NOT NULL DEFAULT 'Pending',
    PRIMARY KEY (Library_Card_Number, Catalog_ID, Reservation_Date),
    CONSTRAINT fk_res_patron FOREIGN KEY (Library_Card_Number)
        REFERENCES PATRON_MAIN(Library_Card_Number)
        ON DELETE CASCADE,  -- Remove holds if a patron account is deleted.
    CONSTRAINT fk_res_material FOREIGN KEY (Catalog_ID)
        REFERENCES MATERIAL(Catalog_ID)
        ON DELETE RESTRICT  -- Prevent deleting a material that has reservations.
) ENGINE=InnoDB;

CREATE TABLE DIGITAL_ACCESS (
    Library_Card_Number INT NOT NULL,
    Catalog_ID          INT NOT NULL,
    Access_Begin        DATETIME NOT NULL,
    Access_End          DATETIME NULL,
    Access_Type         ENUM('Download', 'Stream') NOT NULL,
    Material_Type       ENUM('BOOK', 'MUSIC_CD', 'DVD', 'EBOOK', 'STREAMING_TITLE') NOT NULL,
    PRIMARY KEY (Library_Card_Number, Catalog_ID, Access_Begin),
    CONSTRAINT chk_digital_only CHECK (Material_Type IN ('EBOOK', 'STREAMING_TITLE')),
    CONSTRAINT chk_digital_dates CHECK (Access_End IS NULL OR Access_End >= Access_Begin),
    CONSTRAINT fk_da_patron FOREIGN KEY (Library_Card_Number)
        REFERENCES PATRON_MAIN(Library_Card_Number)
        ON DELETE RESTRICT, -- Preserve digital borrowing history.
    CONSTRAINT fk_da_material FOREIGN KEY (Catalog_ID, Material_Type)
        REFERENCES MATERIAL(Catalog_ID, Material_Type)
        ON DELETE RESTRICT  -- Preserve digital access records for cataloged titles.
) ENGINE=InnoDB;
