-- =====================================================
-- Smart Pharmacy - seed_data.sql  (sample data)
-- Dates are relative to today's date, so the scenarios stay valid on any day.
-- This file can be run more than once (it empties the tables first).
-- =====================================================

PRAGMA foreign_keys = ON;

DELETE FROM Alerts;
DELETE FROM Sale_Items;
DELETE FROM Sales;
DELETE FROM Medicine_Batches;
DELETE FROM Purchase_Order_Items;
DELETE FROM Purchase_Orders;
DELETE FROM Medicines;
DELETE FROM Suppliers;
DELETE FROM sqlite_sequence;

-- Suppliers
INSERT INTO Suppliers (supplier_id, name, phone, email, address) VALUES
(1, 'Nile Pharma Company',      '0100000001', 'nile@example.com',   'Cairo'),
(2, 'United Distribution',       '0100000002', 'united@example.com', 'Assiut'),
(3, 'Al Amal Medical Supplies',  '0100000003', 'amal@example.com',   'Minya');

-- Medicines
-- Active ingredient and selling price (pack price) are from the Egyptian Drug Authority website,
-- reviewed on 2026-12-10 (eservices.edaegypt.gov.eg).
-- Pack sizes: Panadol Extra 24 tablets | Brufen 15 tablets | Augmentin 14 tablets | Voltaren 10 tablets
--             Ventolin inhaler 200 doses | Congestal 10 tablets | Nexium 7 tablets
-- Quantities, dates, sales, purchase prices and suppliers are simulated data.
INSERT INTO Medicines
(medicine_id, name, generic_name, category, unit_price, stock_minimum, stock_target, supplier_id) VALUES
(1, 'Panadol Extra',    'Paracetamol 500 mg + Caffeine 65 mg', 'Painkiller', 54, 10, 100, 1),
(2, 'Brufen 400',       'Ibuprofen 400 mg', 'Painkiller', 38,  5,  20, 1),
(3, 'Augmentin 1g',     'Amoxicillin 875 mg + Clavulanic Acid 125 mg', 'Antibiotic', 210,  5,  10, 2),
(4, 'Voltaren 50',      'Diclofenac Sodium 50 mg', 'Painkiller', 24,  5,  30, 2),
(5, 'Ventolin Inhaler', 'Salbutamol', 'Respiratory', 109,  5,  25, 3),
(6, 'Congestal',        'Chlorpheniramine Maleate 4 mg + Paracetamol 650 mg + Pseudoephedrine HCl 60 mg', 'Cold & Flu', 25, 10, 60, 3),
(7, 'Nexium 40',        'Esomeprazole 40 mg', 'Gastrointestinal', 122,  5,  20, 3);

-- Purchase orders in different statuses
INSERT INTO Purchase_Orders (order_id, supplier_id, status, notes, created_at, approved_at, received_at) VALUES
(1, 1, 'Received',  'Supply of Panadol Extra',          datetime('now', '-14 day'), datetime('now', '-13 day'), datetime('now', '-10 day')),
(2, 3, 'Received',  'Supply of Nexium 40',              datetime('now', '-19 day'), datetime('now', '-18 day'), datetime('now', '-15 day')),
(3, 1, 'Approved',  'Brufen order (below minimum stock)', datetime('now', '-2 day'),  datetime('now', '-1 day'),  NULL),
(4, 2, 'Draft',     'Suggested: Augmentin and Voltaren', datetime('now', '-1 hour'), NULL, NULL),
(5, 3, 'Cancelled', 'Cancelled: supplier does not have the quantity', datetime('now', '-8 day'), NULL, NULL);

INSERT INTO Purchase_Order_Items (order_id, medicine_id, quantity) VALUES
(1, 1, 30),
(2, 7, 25),
(3, 2, 30),
(4, 3, 10),
(4, 4, 20),
(5, 6, 40);

-- Batches (quantity = remaining)
INSERT INTO Medicine_Batches
(batch_id, medicine_id, batch_number, quantity, expiry_date, received_date, purchase_price, order_id) VALUES
(1, 1, 'P101',  50, date('now', '+20 day'),  date('now', '-60 day'),   43, NULL),
(2, 1, 'P102',  30, date('now', '+200 day'), date('now', '-10 day'),   43, 1),
(3, 2, 'BR201',  4, date('now', '+365 day'), date('now', '-30 day'),   30, NULL),
(4, 3, 'AU301',  3, date('now', '+300 day'), date('now', '-30 day'),   168, NULL),
(5, 4, 'VO401', 10, date('now', '-10 day'),  date('now', '-200 day'),  19, NULL),
(6, 5, 'VE501', 40, date('now', '+400 day'), date('now', '-20 day'),   87, NULL),
(7, 6, 'CO601', 60, date('now', '+25 day'),  date('now', '-90 day'),   20, NULL),
(8, 7, 'NE701', 25, date('now', '+500 day'), date('now', '-15 day'),   98, 2);

-- Previous sales (for today / week / month reports)
INSERT INTO Sales (sale_id, sale_date, total_amount) VALUES
(1, datetime('now', '-1 day'),  217),
(2, datetime('now', '-3 day'),  239),
(3, datetime('now', '-10 day'), 662),
(4, datetime('now', '-20 day'), 420);

INSERT INTO Sale_Items (sale_id, medicine_id, batch_id, quantity, unit_price) VALUES
(1, 1, 1,  2,  54),
(1, 5, 6,  1, 109),
(2, 2, 3,  3,  38),
(2, 6, 7,  5,  25),
(3, 1, 1, 10,  54),
(3, 7, 8,  1, 122),
(4, 3, 4,  2, 210);

-- Additional sales (36 invoices spread over the last 30 days) for today / week / month reports
-- Every sale is from a batch that was received and not expired at the invoice time.
INSERT INTO Sales (sale_id, sale_date, total_amount) VALUES
(5, datetime(date('now', '-30 day') || ' 15:05:00'), 63),
(6, datetime(date('now', '-30 day') || ' 08:41:00'), 235),
(7, datetime(date('now', '-29 day') || ' 17:55:00'), 92),
(8, datetime(date('now', '-28 day') || ' 07:12:00'), 210),
(9, datetime(date('now', '-27 day') || ' 11:41:00'), 210),
(10, datetime(date('now', '-26 day') || ' 15:12:00'), 210),
(11, datetime(date('now', '-25 day') || ' 12:05:00'), 210),
(12, datetime(date('now', '-24 day') || ' 14:55:00'), 358),
(13, datetime(date('now', '-23 day') || ' 08:55:00'), 146),
(14, datetime(date('now', '-22 day') || ' 11:55:00'), 214),
(15, datetime(date('now', '-21 day') || ' 09:27:00'), 216),
(16, datetime(date('now', '-19 day') || ' 07:05:00'), 100),
(17, datetime(date('now', '-18 day') || ' 14:55:00'), 261),
(18, datetime(date('now', '-17 day') || ' 18:27:00'), 92),
(19, datetime(date('now', '-16 day') || ' 09:55:00'), 319),
(20, datetime(date('now', '-15 day') || ' 11:12:00'), 24),
(21, datetime(date('now', '-14 day') || ' 08:12:00'), 76),
(22, datetime(date('now', '-14 day') || ' 18:41:00'), 238),
(23, datetime(date('now', '-13 day') || ' 08:12:00'), 147),
(24, datetime(date('now', '-12 day') || ' 07:41:00'), 38),
(25, datetime(date('now', '-12 day') || ' 15:55:00'), 272),
(26, datetime(date('now', '-11 day') || ' 15:41:00'), 72),
(27, datetime(date('now', '-9 day') || ' 07:12:00'), 330),
(28, datetime(date('now', '-8 day') || ' 09:05:00'), 244),
(29, datetime(date('now', '-7 day') || ' 12:55:00'), 163),
(30, datetime(date('now', '-7 day') || ' 16:41:00'), 108),
(31, datetime(date('now', '-6 day') || ' 16:27:00'), 218),
(32, datetime(date('now', '-6 day') || ' 14:27:00'), 316),
(33, datetime(date('now', '-5 day') || ' 18:27:00'), 162),
(34, datetime(date('now', '-5 day') || ' 15:27:00'), 133),
(35, datetime(date('now', '-4 day') || ' 15:27:00'), 25),
(36, datetime(date('now', '-2 day') || ' 15:27:00'), 75),
(37, datetime(date('now', '-2 day') || ' 15:55:00'), 38),
(38, datetime(date('now', '-1 day') || ' 18:12:00'), 246),
(39, datetime('now', '-20 minute'), 210),
(40, datetime('now', '-90 minute'), 244);

INSERT INTO Sale_Items (sale_id, medicine_id, batch_id, quantity, unit_price) VALUES
(5, 6, 7, 1, 25),
(5, 2, 3, 1, 38),
(6, 3, 4, 1, 210),
(6, 6, 7, 1, 25),
(7, 1, 1, 1, 54),
(7, 2, 3, 1, 38),
(8, 3, 4, 1, 210),
(9, 3, 4, 1, 210),
(10, 3, 4, 1, 210),
(11, 3, 4, 1, 210),
(12, 4, 5, 3, 24),
(12, 3, 4, 1, 210),
(12, 2, 3, 2, 38),
(13, 2, 3, 1, 38),
(13, 1, 1, 2, 54),
(14, 2, 3, 3, 38),
(14, 6, 7, 4, 25),
(15, 1, 1, 4, 54),
(16, 6, 7, 4, 25),
(17, 4, 5, 3, 24),
(17, 6, 7, 3, 25),
(17, 2, 3, 3, 38),
(18, 1, 1, 1, 54),
(18, 2, 3, 1, 38),
(19, 6, 7, 1, 25),
(19, 2, 3, 2, 38),
(19, 5, 6, 2, 109),
(20, 4, 5, 1, 24),
(21, 2, 3, 2, 38),
(22, 2, 3, 2, 38),
(22, 1, 1, 3, 54),
(23, 5, 6, 1, 109),
(23, 2, 3, 1, 38),
(24, 2, 3, 1, 38),
(25, 1, 1, 3, 54),
(25, 2, 3, 1, 38),
(25, 4, 5, 3, 24),
(26, 4, 5, 3, 24),
(27, 2, 3, 3, 38),
(27, 1, 1, 4, 54),
(28, 7, 8, 2, 122),
(29, 5, 6, 1, 109),
(29, 1, 1, 1, 54),
(30, 1, 1, 2, 54),
(31, 5, 6, 2, 109),
(32, 1, 1, 4, 54),
(32, 6, 7, 4, 25),
(33, 1, 1, 3, 54),
(34, 6, 7, 1, 25),
(34, 1, 1, 2, 54),
(35, 6, 7, 1, 25),
(36, 6, 7, 3, 25),
(37, 2, 3, 1, 38),
(38, 2, 3, 1, 38),
(38, 1, 1, 2, 54),
(38, 6, 7, 4, 25),
(39, 3, 4, 1, 210),
(40, 7, 8, 2, 122);
