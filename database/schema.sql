-- =====================================================
-- Smart Pharmacy - schema.sql
-- Owner: Member 1 (database and coordination)
-- Do NOT change table or column names without telling the team
-- =====================================================

PRAGMA foreign_keys = ON;

-- Drop in reverse dependency order, so the file can be re-run from scratch
DROP VIEW  IF EXISTS v_medicine_stock;
DROP TABLE IF EXISTS Alerts;
DROP TABLE IF EXISTS Sale_Items;
DROP TABLE IF EXISTS Sales;
DROP TABLE IF EXISTS Purchase_Order_Items;
DROP TABLE IF EXISTS Purchase_Orders;
DROP TABLE IF EXISTS Medicine_Batches;
DROP TABLE IF EXISTS Medicines;
DROP TABLE IF EXISTS Suppliers;

-- -----------------------------------------------------
-- 1) Suppliers
-- -----------------------------------------------------
CREATE TABLE Suppliers (
    supplier_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE,
    phone        TEXT,
    email        TEXT,
    address      TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- -----------------------------------------------------
-- 2) Medicines
-- Note: there is no quantity column here. Available quantity is calculated from the batches.
-- -----------------------------------------------------
CREATE TABLE Medicines (
    medicine_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL UNIQUE,
    generic_name   TEXT,
    category       TEXT,
    unit_price     REAL NOT NULL CHECK (unit_price >= 0),
    stock_minimum  INTEGER NOT NULL DEFAULT 5  CHECK (stock_minimum >= 0),
    stock_target   INTEGER NOT NULL DEFAULT 20 CHECK (stock_target >= 0),
    supplier_id    INTEGER,
    is_active      INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (stock_target >= stock_minimum),
    FOREIGN KEY (supplier_id) REFERENCES Suppliers(supplier_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

-- -----------------------------------------------------
-- 3) Purchase orders (before batches, because a batch can reference them)
-- status: Draft = preliminary | Approved = approved by the pharmacist
--         Received = received | Cancelled = cancelled
-- -----------------------------------------------------
CREATE TABLE Purchase_Orders (
    order_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    supplier_id  INTEGER,
    status       TEXT NOT NULL DEFAULT 'Draft'
                 CHECK (status IN ('Draft', 'Approved', 'Received', 'Cancelled')),
    notes        TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    approved_at  TEXT,
    received_at  TEXT,
    FOREIGN KEY (supplier_id) REFERENCES Suppliers(supplier_id)
        ON UPDATE CASCADE ON DELETE SET NULL
);

CREATE TABLE Purchase_Order_Items (
    item_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id       INTEGER NOT NULL,
    medicine_id    INTEGER NOT NULL,
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    UNIQUE (order_id, medicine_id),
    FOREIGN KEY (order_id)    REFERENCES Purchase_Orders(order_id) ON DELETE CASCADE,
    FOREIGN KEY (medicine_id) REFERENCES Medicines(medicine_id)
);

-- -----------------------------------------------------
-- 4) Medicine batches (the actual quantity and expiry date are stored here)
-- quantity = remaining quantity in this batch
-- Dates are in YYYY-MM-DD format
-- -----------------------------------------------------
CREATE TABLE Medicine_Batches (
    batch_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id     INTEGER NOT NULL,
    batch_number    TEXT,
    quantity        INTEGER NOT NULL CHECK (quantity >= 0),
    expiry_date     TEXT NOT NULL,
    received_date   TEXT NOT NULL DEFAULT (date('now')),
    purchase_price  REAL CHECK (purchase_price IS NULL OR purchase_price >= 0),
    order_id        INTEGER,
    FOREIGN KEY (medicine_id) REFERENCES Medicines(medicine_id) ON DELETE CASCADE,
    FOREIGN KEY (order_id)    REFERENCES Purchase_Orders(order_id) ON DELETE SET NULL
);

-- Important for FEFO: earliest expiry first
CREATE INDEX idx_batches_medicine_expiry
    ON Medicine_Batches (medicine_id, expiry_date);

-- -----------------------------------------------------
-- 5) Sales
-- -----------------------------------------------------
CREATE TABLE Sales (
    sale_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_date     TEXT NOT NULL DEFAULT (datetime('now')),
    total_amount  REAL NOT NULL DEFAULT 0 CHECK (total_amount >= 0)
);

CREATE INDEX idx_sales_date ON Sales (sale_date);

-- Each row is linked to the batch it was deducted from (batch_id)
-- If a sale is split across more than one batch (FEFO), one row is recorded per batch
CREATE TABLE Sale_Items (
    sale_item_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id       INTEGER NOT NULL,
    medicine_id   INTEGER NOT NULL,
    batch_id      INTEGER NOT NULL,
    quantity      INTEGER NOT NULL CHECK (quantity > 0),
    unit_price    REAL NOT NULL CHECK (unit_price >= 0),
    FOREIGN KEY (sale_id)     REFERENCES Sales(sale_id) ON DELETE CASCADE,
    FOREIGN KEY (medicine_id) REFERENCES Medicines(medicine_id),
    FOREIGN KEY (batch_id)    REFERENCES Medicine_Batches(batch_id)
);

CREATE INDEX idx_sale_items_medicine ON Sale_Items (medicine_id);

-- -----------------------------------------------------
-- 6) Alerts
-- alert_type: Low_Stock | Out_of_Stock | Expiry_Near | Expired | Reorder
-- level:      Warning | Danger
-- status:     Open | Closed
-- -----------------------------------------------------
CREATE TABLE Alerts (
    alert_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id  INTEGER NOT NULL,
    batch_id     INTEGER,
    alert_type   TEXT NOT NULL
                 CHECK (alert_type IN ('Low_Stock', 'Out_of_Stock',
                                       'Expiry_Near', 'Expired', 'Reorder')),
    level        TEXT NOT NULL CHECK (level IN ('Warning', 'Danger')),
    message      TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'Open' CHECK (status IN ('Open', 'Closed')),
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    closed_at    TEXT,
    FOREIGN KEY (medicine_id) REFERENCES Medicines(medicine_id) ON DELETE CASCADE,
    FOREIGN KEY (batch_id)    REFERENCES Medicine_Batches(batch_id) ON DELETE CASCADE
);

-- Prevent duplicates: only one open alert per (medicine + batch + type)
CREATE UNIQUE INDEX uq_alerts_open
    ON Alerts (medicine_id, IFNULL(batch_id, 0), alert_type)
    WHERE status = 'Open';

CREATE INDEX idx_alerts_status ON Alerts (status);

-- -----------------------------------------------------
-- Helper view: available quantity per medicine (calculated, not stored)
-- = sum of quantities of batches that have not expired yet
-- -----------------------------------------------------
CREATE VIEW v_medicine_stock AS
SELECT
    m.medicine_id,
    m.name,
    m.stock_minimum,
    m.stock_target,
    COALESCE(SUM(CASE WHEN b.expiry_date >= date('now') THEN b.quantity END), 0)
        AS available_quantity
FROM Medicines m
LEFT JOIN Medicine_Batches b ON b.medicine_id = m.medicine_id
WHERE m.is_active = 1
GROUP BY m.medicine_id;
