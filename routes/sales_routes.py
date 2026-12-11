"""
Sales routes - العضو 5

Blueprint بيعرض Sales Agent كـ JSON API. العضو 7 يسجله في app.py:

    from routes.sales_routes import sales_bp
    app.register_blueprint(sales_bp)

Endpoints:
    GET  /sales                       صفحة المبيعات (templates/sales.html)
    GET  /sales/medicines             الأدوية المتاحة للبيع مع السعر والكمية
    POST /sales                       body: {"items": [{"medicine_id": 1, "quantity": 2}]}
    GET  /sales/report?period=day     (day | week | month)
    GET  /sales/top?period=month&limit=5
    GET  /sales/least?period=month&limit=5
"""
from flask import Blueprint, jsonify, render_template, request

from agents.sales_agent import (
    get_least_selling,
    get_sales_report,
    get_sellable_medicines,
    get_top_selling,
    record_sale,
)

sales_bp = Blueprint("sales", __name__, url_prefix="/sales")

# كود الخطأ -> HTTP status
ERROR_STATUS = {
    "medicine_not_found": 404,
    "insufficient_stock": 409,
    "expired_stock": 409,
    "stock_changed": 409,
    "db_error": 500,
}


def _respond(result, success_status=200):
    if result.get("success"):
        return jsonify(result), success_status
    return jsonify(result), ERROR_STATUS.get(result.get("error"), 400)


@sales_bp.get("")
def sales_page():
    return render_template("sales.html")


@sales_bp.get("/medicines")
def list_medicines():
    return _respond(get_sellable_medicines())


@sales_bp.post("")
def create_sale():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "error": "invalid_body",
            "message": "الطلب لازم يكون JSON فيه items",
        }), 400
    return _respond(record_sale(data.get("items")), success_status=201)


@sales_bp.get("/report")
def sales_report():
    period = request.args.get("period", "day")
    return _respond(get_sales_report(period))


@sales_bp.get("/top")
def top_selling():
    period = request.args.get("period", "month")
    limit = request.args.get("limit", 5)
    return _respond(get_top_selling(period, limit))


@sales_bp.get("/least")
def least_selling():
    period = request.args.get("period", "month")
    limit = request.args.get("limit", 5)
    return _respond(get_least_selling(period, limit))
