USE pinecrest_library;

-- FULLTEXT index for title keyword search (Q1)
CREATE FULLTEXT INDEX ft_material_title
    ON MATERIAL (Title);

-- Composite index for filtered catalog search + sort avoidance (Q2, Q8)
CREATE INDEX idx_material_genre_year
    ON MATERIAL (Genre, Release_Year DESC, Catalog_ID, Title);

-- Composite covering index for patron dashboard & checkout active-loan count (Q3, Q4)
CREATE INDEX idx_loan_patron_ret_checkout
    ON LOAN (Library_Card_Number, Return_Date, Checkout_Date DESC);

-- Composite index for overdue report (Q6)
CREATE INDEX idx_loan_return_due
    ON LOAN (Return_Date, Due_Date, Library_Card_Number);

-- Composite covering index for monthly top-10 report (Q7)
CREATE INDEX idx_loan_checkout_catalog
    ON LOAN (Checkout_Date, Catalog_ID);

-- Composite covering index for active digital access count (Q9)
CREATE INDEX idx_da_catalog_end
    ON DIGITAL_ACCESS (Catalog_ID, Access_End);