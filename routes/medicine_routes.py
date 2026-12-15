from datetime import datetime, timezone
import sqlite3
from flask import Blueprint, jsonify, render_template, request

from config import get_connection

medicine_bp = Blueprint("medicines", __name__)


def _today_str():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _now_str():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def get_available_quantity(medicine_id, conn=None):
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection()

    try:
        try:
            row = conn.execute(
                """
                SELECT COALESCE(available_quantity, 0) AS qty
                FROM v_medicine_stock
                WHERE medicine_id = ?
                """,
                (medicine_id,),
            ).fetchone()
            if row is not None:
                return int(row["qty"])
        except sqlite3.OperationalError:
            pass

        row = conn.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) AS qty
            FROM Medicine_Batches
            WHERE medicine_id = ?
              AND quantity > 0
              AND expiry_date >= date('now')
            """,
            (medicine_id,),
        ).fetchone()
        return int(row["qty"]) if row else 0
    finally:
        if owns_conn:
            conn.close()


def create_supplier(name, phone="", email="", address=""):
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Supplier name is required.")

    conn = get_connection()
    try:
        cursor = conn.execute(
            """
            INSERT INTO Suppliers (name, phone, email, address, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                clean_name,
                (phone or "").strip(),
                (email or "").strip(),
                (address or "").strip(),
                _now_str(),
            ),
        )
        conn.commit()
        return get_supplier_by_id(cursor.lastrowid, conn=conn)
    finally:
        conn.close()


def update_supplier(supplier_id, name=None, phone=None, email=None, address=None):
    conn = get_connection()
    try:
        existing = conn.execute(
            "SELECT * FROM Suppliers WHERE supplier_id = ?",
            (supplier_id,),
        ).fetchone()
        if not existing:
            return None

        new_name = existing["name"] if name is None else name.strip()
        if not new_name:
            raise ValueError("Supplier name cannot be empty.")

        conn.execute(
            """
            UPDATE Suppliers
            SET name = ?,
                phone = ?,
                email = ?,
                address = ?
            WHERE supplier_id = ?
            """,
            (
                new_name,
                existing["phone"] if phone is None else phone.strip(),
                existing["email"] if email is None else email.strip(),
                existing["address"] if address is None else address.strip(),
                supplier_id,
            ),
        )
        conn.commit()
        return get_supplier_by_id(supplier_id, conn=conn)
    finally:
        conn.close()


def get_supplier_by_id(supplier_id, conn=None):
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM Suppliers WHERE supplier_id = ?",
            (supplier_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        if owns_conn:
            conn.close()


def search_suppliers(query=""):
    q = f"%{(query or '').strip()}%"
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT *
            FROM Suppliers
            WHERE name LIKE ?
               OR COALESCE(phone, '') LIKE ?
               OR COALESCE(email, '') LIKE ?
               OR COALESCE(address, '') LIKE ?
            ORDER BY name
            """,
            (q, q, q, q),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def create_medicine(
    name,
    generic_name="",
    category="",
    unit_price=0.0,
    stock_minimum=5,
    stock_target=10,
    supplier_id=None,
    is_active=1,
):
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Medicine name is required.")

    price = float(unit_price)
    min_stock = int(stock_minimum)
    target = int(stock_target)

    if price < 0 or min_stock < 0 or target < 0:
        raise ValueError("Price, minimum stock, and target stock cannot be negative.")

    conn = get_connection()
    try:
        cursor = conn.execute(
            """
            INSERT INTO Medicines (
                name, generic_name, category, unit_price,
                stock_minimum, stock_target, supplier_id, is_active, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_name,
                (generic_name or "").strip(),
                (category or "").strip(),
                price,
                min_stock,
                target,
                supplier_id,
                1 if is_active else 0,
                _now_str(),
            ),
        )
        conn.commit()
        return get_medicine_by_id(cursor.lastrowid, conn=conn)
    finally:
        conn.close()


def update_medicine(
    medicine_id,
    name=None,
    generic_name=None,
    category=None,
    unit_price=None,
    stock_minimum=None,
    stock_target=None,
    supplier_id=None,
    is_active=None,
):
    conn = get_connection()
    try:
        existing = conn.execute(
            "SELECT * FROM Medicines WHERE medicine_id = ?",
            (medicine_id,),
        ).fetchone()
        if not existing:
            return None

        new_name = existing["name"] if name is None else name.strip()
        if not new_name:
            raise ValueError("Medicine name cannot be empty.")

        new_price = (
            float(existing["unit_price"]) if unit_price is None else float(unit_price)
        )
        new_min = (
            int(existing["stock_minimum"])
            if stock_minimum is None
            else int(stock_minimum)
        )
        new_target = (
            int(existing["stock_target"])
            if stock_target is None
            else int(stock_target)
        )

        if new_price < 0 or new_min < 0 or new_target < 0:
            raise ValueError("Price, minimum stock, and target stock cannot be negative.")

        conn.execute(
            """
            UPDATE Medicines
            SET name = ?,
                generic_name = ?,
                category = ?,
                unit_price = ?,
                stock_minimum = ?,
                stock_target = ?,
                supplier_id = ?,
                is_active = ?
            WHERE medicine_id = ?
            """,
            (
                new_name,
                existing["generic_name"] if generic_name is None else generic_name.strip(),
                existing["category"] if category is None else category.strip(),
                new_price,
                new_min,
                new_target,
                existing["supplier_id"] if supplier_id is None else supplier_id,
                existing["is_active"] if is_active is None else (1 if is_active else 0),
                medicine_id,
            ),
        )
        conn.commit()
        return get_medicine_by_id(medicine_id, conn=conn)
    finally:
        conn.close()


def get_medicine_by_id(medicine_id, conn=None):
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT m.*, s.name AS supplier_name
            FROM Medicines m
            LEFT JOIN Suppliers s ON m.supplier_id = s.supplier_id
            WHERE m.medicine_id = ?
            """,
            (medicine_id,),
        ).fetchone()
        if not row:
            return None

        med = dict(row)
        med["available_quantity"] = get_available_quantity(medicine_id, conn=conn)
        return med
    finally:
        if owns_conn:
            conn.close()


def search_medicines(query="", category="", supplier_id=None, active_only=True):
    q = f"%{(query or '').strip()}%"
    cat = (category or '').strip()

    sql = """
        SELECT m.*, s.name AS supplier_name
        FROM Medicines m
        LEFT JOIN Suppliers s ON m.supplier_id = s.supplier_id
        WHERE (m.name LIKE ? OR COALESCE(m.generic_name, '') LIKE ? OR COALESCE(m.category, '') LIKE ?)
    """
    params = [q, q, q]

    if active_only:
        sql += " AND COALESCE(m.is_active, 1) = 1"

    if cat:
        sql += " AND m.category = ?"
        params.append(cat)

    if supplier_id is not None and str(supplier_id).strip() != "":
        sql += " AND m.supplier_id = ?"
        params.append(int(supplier_id))

    sql += " ORDER BY m.name"

    conn = get_connection()
    try:
        rows = conn.execute(sql, params).fetchall()
        results = []
        for r in rows:
            item = dict(r)
            item["available_quantity"] = get_available_quantity(r["medicine_id"], conn=conn)
            results.append(item)
        return results
    finally:
        conn.close()


def receive_supply(
    medicine_id,
    quantity,
    expiry_date,
    batch_number="",
    purchase_price=0.0,
    received_date=None,
    order_id=None,
):
    qty = int(quantity)
    if qty <= 0:
        raise ValueError("Supply quantity must be greater than zero.")

    exp = (expiry_date or "").strip()
    try:
        datetime.strptime(exp, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Expiry date must be in YYYY-MM-DD format.") from exc

    rec_date = (received_date or _today_str()).strip()
    try:
        datetime.strptime(rec_date, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Received date must be in YYYY-MM-DD format.") from exc

    conn = get_connection()
    try:
        med = conn.execute(
            "SELECT medicine_id, name FROM Medicines WHERE medicine_id = ?",
            (medicine_id,),
        ).fetchone()
        if not med:
            raise ValueError("Medicine not found.")

        clean_batch = (batch_number or "").strip()
        if not clean_batch:
            clean_batch = f"BATCH-{medicine_id}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"

        cursor = conn.execute(
            """
            INSERT INTO Medicine_Batches (
                medicine_id, batch_number, quantity, expiry_date,
                received_date, purchase_price, order_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                medicine_id,
                clean_batch,
                qty,
                exp,
                rec_date,
                float(purchase_price),
                order_id,
            ),
        )
        conn.commit()

        new_available = get_available_quantity(medicine_id, conn=conn)
        batch_row = conn.execute(
            "SELECT * FROM Medicine_Batches WHERE batch_id = ?",
            (cursor.lastrowid,),
        ).fetchone()

        return {
            "batch": dict(batch_row),
            "medicine_id": medicine_id,
            "medicine_name": med["name"],
            "available_quantity": new_available,
        }
    finally:
        conn.close()


def _wants_json():
    return (
        request.args.get("format") == "json"
        or request.is_json
        or "application/json" in request.headers.get("Accept", "")
    )


@medicine_bp.route("/medicines", methods=["GET"])
def list_or_search_medicines():
    query = request.args.get("q", "")
    category = request.args.get("category", "")
    supplier_id = request.args.get("supplier_id")
    medicines = search_medicines(
        query=query,
        category=category,
        supplier_id=supplier_id,
    )
    suppliers = search_suppliers("")
    if _wants_json():
        return jsonify({"medicines": medicines, "suppliers": suppliers}), 200
    try:
        return render_template(
            "medicines.html",
            medicines=medicines,
            suppliers=suppliers,
            query=query,
            category=category,
        )
    except Exception:
        return jsonify({"medicines": medicines, "suppliers": suppliers}), 200


@medicine_bp.route("/medicines", methods=["POST"])
def add_medicine_route():
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        med = create_medicine(
            name=data.get("name", ""),
            generic_name=data.get("generic_name", ""),
            category=data.get("category", ""),
            unit_price=data.get("unit_price", 0.0),
            stock_minimum=data.get("stock_minimum", 5),
            stock_target=data.get("stock_target", 10),
            supplier_id=data.get("supplier_id") or None,
        )
        return jsonify({"message": "Medicine added successfully", "medicine": med}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@medicine_bp.route("/medicines/<int:medicine_id>", methods=["PUT", "PATCH", "POST"])
def edit_medicine_route(medicine_id):
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        med = update_medicine(
            medicine_id=medicine_id,
            name=data.get("name"),
            generic_name=data.get("generic_name"),
            category=data.get("category"),
            unit_price=data.get("unit_price"),
            stock_minimum=data.get("stock_minimum"),
            stock_target=data.get("stock_target"),
            supplier_id=data.get("supplier_id") if "supplier_id" in data else None,
            is_active=data.get("is_active") if "is_active" in data else None,
        )
        if not med:
            return jsonify({"error": "Medicine not found"}), 404
        return jsonify({"message": "Medicine updated successfully", "medicine": med}), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@medicine_bp.route("/medicines/<int:medicine_id>/receive", methods=["POST"])
def receive_medicine_supply_route(medicine_id):
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        result = receive_supply(
            medicine_id=medicine_id,
            quantity=data.get("quantity"),
            expiry_date=data.get("expiry_date"),
            batch_number=data.get("batch_number", ""),
            purchase_price=data.get("purchase_price", 0.0),
            received_date=data.get("received_date"),
            order_id=data.get("order_id") or None,
        )
        return jsonify({"message": "Supply received successfully", **result}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@medicine_bp.route("/suppliers", methods=["GET"])
def list_or_search_suppliers():
    query = request.args.get("q", "")
    suppliers = search_suppliers(query=query)
    if _wants_json():
        return jsonify({"suppliers": suppliers}), 200
    try:
        return render_template("suppliers.html", suppliers=suppliers, query=query)
    except Exception:
        return jsonify({"suppliers": suppliers}), 200


@medicine_bp.route("/suppliers", methods=["POST"])
def add_supplier_route():
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        supplier = create_supplier(
            name=data.get("name", ""),
            phone=data.get("phone", ""),
            email=data.get("email", ""),
            address=data.get("address", ""),
        )
        return jsonify({"message": "Supplier added successfully", "supplier": supplier}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@medicine_bp.route("/suppliers/<int:supplier_id>", methods=["PUT", "PATCH", "POST"])
def edit_supplier_route(supplier_id):
    data = request.get_json(silent=True) or request.form.to_dict()
    try:
        supplier = update_supplier(
            supplier_id=supplier_id,
            name=data.get("name"),
            phone=data.get("phone"),
            email=data.get("email"),
            address=data.get("address"),
        )
        if not supplier:
            return jsonify({"error": "Supplier not found"}), 404
        return jsonify({"message": "Supplier updated successfully", "supplier": supplier}), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
