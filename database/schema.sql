-- =====================================================
-- Smart Pharmacy - schema.sql
-- المسؤول: العضو 1 (قاعدة البيانات والتنسيق)
-- ممنوع تغيير أسماء الجداول أو الحقول من غير إبلاغ الفريق
-- =====================================================

PRAGMA foreign_keys = ON;

-- ترتيب الحذف عكس الاعتماد، عشان الملف يتعاد تشغيله من الصفر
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
-- 1) الموردين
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
-- 2) الأدوية
-- ملحوظة: مفيش عمود كمية هنا. الكمية المتاحة بتتحسب من التشغيلات.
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
-- 3) طلبات الشراء (قبل التشغيلات لأن التشغيلة ممكن تشاور عليها)
-- status: Draft = مبدئي | Approved = اعتمده الصيدلي
--         Received = اتستلم | Cancelled = ملغي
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
-- 4) تشغيلات الأدوية (هنا بتتخزن الكمية الفعلية وتاريخ الانتهاء)
-- quantity = الكمية المتبقية في التشغيلة دي
-- التواريخ بصيغة YYYY-MM-DD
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

-- مهم لـ FEFO: أقرب انتهاء الأول
CREATE INDEX idx_batches_medicine_expiry
    ON Medicine_Batches (medicine_id, expiry_date);

-- -----------------------------------------------------
-- 5) المبيعات
-- -----------------------------------------------------
CREATE TABLE Sales (
    sale_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_date     TEXT NOT NULL DEFAULT (datetime('now')),
    total_amount  REAL NOT NULL DEFAULT 0 CHECK (total_amount >= 0)
);

CREATE INDEX idx_sales_date ON Sales (sale_date);

-- كل سطر مربوط بالتشغيلة اللي اتخصم منها (batch_id)
-- لو البيع اتقسم على أكتر من تشغيلة (FEFO) يتسجل سطر لكل تشغيلة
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
-- 6) التنبيهات
-- alert_type: Low_Stock | Out_of_Stock | Expiry_Near | Expired | Reorder
-- level:      Warning (تحذير) | Danger (خطر)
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

-- منع التكرار: تنبيه مفتوح واحد بس لنفس (الدواء + التشغيلة + النوع)
CREATE UNIQUE INDEX uq_alerts_open
    ON Alerts (medicine_id, IFNULL(batch_id, 0), alert_type)
    WHERE status = 'Open';

CREATE INDEX idx_alerts_status ON Alerts (status);

-- -----------------------------------------------------
-- View مساعد: الكمية المتاحة لكل دواء (محسوبة، مش مخزنة)
-- = مجموع كميات التشغيلات اللي لسه ما انتهتش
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
