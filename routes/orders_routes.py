"""Orders routes (Member 4). Member 7 connects them to the UI."""
from flask import Blueprint, jsonify, request

from agents import orders_agent as oa

orders_bp = Blueprint("orders", __name__, url_prefix="/orders")


def _respond(result, ok_code=200):
    return jsonify(result), (ok_code if result.get("success") else 400)


@orders_bp.get("/suggestions")
def suggestions():
    return _respond(oa.get_order_suggestions())


@orders_bp.get("/")
def list_orders():
    return _respond(oa.get_orders(request.args.get("status")))


@orders_bp.get("/<int:order_id>")
def details(order_id):
    result = oa.get_order_details(order_id)
    return jsonify(result), (200 if result["success"] else 404)


@orders_bp.post("/from-suggestions")
def from_suggestions():
    return _respond(oa.create_orders_from_suggestions(), 201)


@orders_bp.post("/")
def create():
    data = request.get_json(silent=True) or {}
    return _respond(
        oa.create_order(data.get("supplier_id"), data.get("items"), data.get("notes")), 201
    )


@orders_bp.post("/<int:order_id>/approve")
def approve(order_id):
    data = request.get_json(silent=True) or {}
    return _respond(
        oa.approve_order(order_id, pharmacist_confirmed=data.get("pharmacist_confirmed") is True)
    )


@orders_bp.post("/<int:order_id>/cancel")
def cancel(order_id):
    return _respond(oa.cancel_order(order_id))
