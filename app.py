
from flask import Flask, jsonify, render_template, request

from coordinator import run_system_check, process_sale, start_background_monitor
from agents.message_bus import get_messages, ensure_message_table
from agents.alert_agent import close_alert, get_alerts

# Safe, non-destructive migration
ensure_message_table()

from routes.medicine_routes import medicine_bp
from routes.orders_routes import orders_bp
from routes.sales_routes import sales_bp


app = Flask(__name__)

# Register existing project routes
app.register_blueprint(medicine_bp)
app.register_blueprint(orders_bp)
app.register_blueprint(sales_bp)


# Get all pharmacy alerts
@app.route("/api/alerts", methods=["GET"])
def alerts_list():
    try:
        return jsonify({
            "success": True,
            "alerts": get_alerts(None)
        })
    except Exception as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 500


# Close an open alert
@app.route("/api/alerts/<int:alert_id>/close", methods=["POST"])
def alerts_close(alert_id):
    try:
        closed = close_alert(alert_id)

        if not closed:
            return jsonify({
                "success": False,
                "message": "Alert not found or already closed."
            }), 404

        return jsonify({
            "success": True,
            "message": "Alert closed successfully."
        })

    except Exception as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 500


# Main website page
@app.route("/")
def home():
    return render_template("index.html")


# Run all agents
@app.route("/api/agents/check", methods=["GET"])
def agents_check():
    try:
        result = run_system_check()
        return jsonify(result)
    except Exception as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 500


# Get agent messages
@app.route("/api/agents/messages", methods=["GET"])
def agents_messages():
    try:
        return jsonify({
            "success": True,
            "messages": get_messages(200)
        })
    except Exception as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 500


# Get agents health and pharmacy statistics
@app.route("/api/agents/health", methods=["GET"])
def agents_health():
    try:
        messages = get_messages(200)

        from config import get_connection

        conn = get_connection()

        try:
            open_alerts = conn.execute(
                "SELECT COUNT(*) FROM Alerts WHERE status='Open'"
            ).fetchone()[0]

            medicine_count = conn.execute(
                "SELECT COUNT(*) FROM Medicines WHERE is_active=1"
            ).fetchone()[0]

            available_units = conn.execute(
                "SELECT COALESCE(SUM(available_quantity), 0) "
                "FROM v_medicine_stock"
            ).fetchone()[0]

        finally:
            conn.close()

        from agents.expiry_agent import get_expiry_alerts

        expiry_warnings = len(get_expiry_alerts())

        # An agent is considered recently active when it actually handled
        # and sent an event. Merely receiving a message does not mean that
        # the recipient has already processed it.
        latest = {}

        for message in messages:
            latest.setdefault(message["sender"], message["created_at"])

        agent_names = [
            "Inventory Agent",
            "Expiry Agent",
            "Orders Agent",
            "Alert Agent",
            "Sales Agent"
        ]

        return jsonify({
            "success": True,
            "agents": [
                {
                    "name": name,
                    "state": (
                        "Active"
                        if name in latest
                        else "Waiting for event"
                    ),
                    "last_activity": latest.get(name)
                }
                for name in agent_names
            ],
            "open_alerts": open_alerts,
            "total_medicines": medicine_count,
            "available_units": available_units,
            "expiry_warnings": expiry_warnings,
            "message_count": len(messages)
        })

    except Exception as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 500


# Get agents names
@app.route("/api/agents/status", methods=["GET"])
def agents_status():
    return jsonify({
        "success": True,
        "agents": [
            "Inventory Agent",
            "Expiry Agent",
            "Alert Agent",
            "Orders Agent",
            "Sales Agent"
        ]
    })


# Process a sale through the Coordinator
@app.route("/api/agents/sale", methods=["POST"])
def agents_sale():
    data = request.get_json(silent=True) or {}

    try:
        result = process_sale(data.get("items", []))

        status = 200 if result["success"] else 400

        return jsonify(result), status

    except Exception as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 500


if __name__ == "__main__":
    start_background_monitor(interval_seconds=3600)
    app.run(debug=True, use_reloader=False)
