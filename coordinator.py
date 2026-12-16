
"""Event-driven coordinator for the five pharmacy agents."""

import threading
import time
import uuid

from agents.inventory_agent import get_all_inventory
from agents.expiry_agent import get_expiry_alerts
from agents.orders_agent import get_order_suggestions
from agents.sales_agent import record_sale

from agents.message_bus import (
    publish_message,
    mark_processed,
    get_messages,
    get_pending_messages,
    ensure_message_table,
)

from agents.alert_agent import (
    get_alerts,
    handle_agent_message,
)


activity_log = []

AGENTS = [
    "Inventory Agent",
    "Expiry Agent",
    "Orders Agent",
    "Alert Agent",
    "Sales Agent",
]

_monitor_started = False
_monitor_lock = threading.Lock()
_dispatch_lock = threading.Lock()


def log_event(agent, action, message):
    """Save events internally without printing them to the terminal."""

    event = {
        "agent": agent,
        "action": action,
        "message": message
    }

    activity_log.append(event)

    if len(activity_log) > 500:
        del activity_log[:-500]


def _send(sender, recipient, event_type, payload, message):

    message_id = publish_message(
        sender,
        recipient,
        event_type,
        payload
    )

    log_event(
        sender,
        f"Sent {event_type}",
        f"To {recipient}: {message}"
    )

    return message_id


def _handle_message(message):

    recipient = message["recipient"]
    event_type = message["event_type"]
    payload = message["payload"] or {}

    # Inventory Agent
    if recipient == "Inventory Agent" and event_type == "SALE_COMPLETED":

        inventory = get_all_inventory()

        log_event(
            "Inventory Agent",
            "Recheck Stock",
            f"Rechecked {len(inventory)} medicines after sale"
        )

        for med in inventory:

            if med["status"] in ("Low", "Out of Stock"):

                kind = (
                    "OUT_OF_STOCK"
                    if med["status"] == "Out of Stock"
                    else "LOW_STOCK"
                )

                data = {
                    "medicine_id": med["medicine_id"],
                    "name": med["name"],
                    "available_quantity": med["available_quantity"],
                    "stock_minimum": med["stock_minimum"]
                }

                _send(
                    "Inventory Agent",
                    "Orders Agent",
                    kind,
                    data,
                    f"{med['name']} needs replenishment"
                )

                _send(
                    "Inventory Agent",
                    "Alert Agent",
                    kind,
                    data,
                    f"{med['name']} stock is {med['status']}"
                )

    # Orders Agent
    elif recipient == "Orders Agent" and event_type in (
        "LOW_STOCK",
        "OUT_OF_STOCK",
        "INVENTORY_SNAPSHOT"
    ):

        result = get_order_suggestions()

        suggestions = result.get("suggestions", [])

        target_id = payload.get("medicine_id")

        selected = (
            suggestions
            if event_type == "INVENTORY_SNAPSHOT"
            else [
                item for item in suggestions
                if item.get("medicine_id") == target_id
            ]
        )

        if (
            event_type in ("LOW_STOCK", "OUT_OF_STOCK")
            and payload.get("scan_id")
        ):
            selected = []

        for suggestion in selected:

            suggestion_payload = dict(suggestion)

            if payload.get("scan_id"):
                suggestion_payload["scan_id"] = payload["scan_id"]

            _send(
                "Orders Agent",
                "Alert Agent",
                "ORDER_SUGGESTED",
                suggestion_payload,
                f"Reorder suggestion for {suggestion.get('name', 'medicine')}"
            )

            log_event(
                "Orders Agent",
                "Calculate Reorder",
                f"{suggestion.get('name')}: "
                f"{suggestion.get('suggested_quantity')} units suggested"
            )

        if event_type == "INVENTORY_SNAPSHOT":

            _send(
                "Orders Agent",
                "Alert Agent",
                "ORDER_SCAN_COMPLETED",
                {
                    "suggestions_count": len(suggestions),
                    "scan_id": payload.get("scan_id")
                },
                f"Inventory reviewed; {len(suggestions)} reorder suggestions"
            )

    # Alert Agent
    elif recipient == "Alert Agent":

        result = handle_agent_message(event_type, payload)

        if event_type in (
            "EXPIRY_SCAN_COMPLETED",
            "ORDER_SCAN_COMPLETED"
        ):

            log_event(
                "Alert Agent",
                "Review Completed",
                f"{event_type}: {result.get('reviewed', 0)} item(s) reviewed"
            )

        elif result.get("created"):

            log_event(
                "Alert Agent",
                "Create Alert",
                f"{result.get('alert_type')} alert for "
                f"medicine #{result.get('medicine_id')}"
            )

        else:

            log_event(
                "Alert Agent",
                "Alert Already Open",
                f"{result.get('alert_type')} alert already exists "
                f"for medicine #{result.get('medicine_id')}"
            )

    else:

        raise ValueError(
            f"No handler for {recipient} / {event_type}"
        )


def process_pending_messages(max_messages=1000):

    """Deliver pending messages until the queue is drained."""

    processed = 0

    with _dispatch_lock:

        while processed < max_messages:

            batch = get_pending_messages(
                min(100, max_messages - processed)
            )

            if not batch:
                break

            for message in batch:

                try:

                    _handle_message(message)

                    mark_processed(message["message_id"])

                    log_event(
                        message["recipient"],
                        f"Processed {message['event_type']}",
                        f"Message #{message['message_id']} "
                        f"from {message['sender']}"
                    )

                    processed += 1

                except Exception as exc:

                    mark_processed(
                        message["message_id"],
                        str(exc)
                    )

                    log_event(
                        message["recipient"],
                        "Message Failed",
                        f"Message #{message['message_id']}: {exc}"
                    )

    return processed


def run_system_check():

    """Run one coordinated scan and let agents exchange messages."""

    ensure_message_table()

    scan_id = uuid.uuid4().hex[:10]

    # Inventory Agent
    inventory = get_all_inventory()

    log_event(
        "Inventory Agent",
        "Check Stock",
        f"Checked {len(inventory)} medicines"
    )

    _send(
        "Inventory Agent",
        "Orders Agent",
        "INVENTORY_SNAPSHOT",
        {
            "scan_id": scan_id,
            "medicines_checked": len(inventory)
        },
        f"Shared inventory snapshot ({len(inventory)} medicines)"
    )

    for med in inventory:

        if med["status"] in ("Low", "Out of Stock"):

            kind = (
                "OUT_OF_STOCK"
                if med["status"] == "Out of Stock"
                else "LOW_STOCK"
            )

            payload = {
                "medicine_id": med["medicine_id"],
                "name": med["name"],
                "available_quantity": med["available_quantity"],
                "stock_minimum": med["stock_minimum"],
                "scan_id": scan_id
            }

            _send(
                "Inventory Agent",
                "Orders Agent",
                kind,
                payload,
                f"{med['name']} needs replenishment"
            )

            _send(
                "Inventory Agent",
                "Alert Agent",
                kind,
                payload,
                f"{med['name']} stock is {med['status']}"
            )

    # Expiry Agent
    expiry = get_expiry_alerts()

    log_event(
        "Expiry Agent",
        "Check Expiry",
        f"Found {len(expiry)} expiry warnings"
    )

    for batch in expiry:

        kind = (
            "EXPIRED"
            if batch.get("status") == "Expired"
            else "EXPIRY_NEAR"
        )

        payload = {
            "medicine_id": batch.get("medicine_id"),
            "name": batch.get("name"),
            "batch_id": batch.get("batch_id"),
            "expiry_date": batch.get("expiry_date"),
            "days_left": batch.get("days_left"),
            "scan_id": scan_id
        }

        _send(
            "Expiry Agent",
            "Alert Agent",
            kind,
            payload,
            f"{batch.get('name')} — {batch.get('status')}"
        )

    _send(
        "Expiry Agent",
        "Alert Agent",
        "EXPIRY_SCAN_COMPLETED",
        {
            "scan_id": scan_id,
            "warnings_count": len(expiry)
        },
        f"Expiry scan completed; {len(expiry)} warning(s)"
    )

    # Process communication between agents
    delivered = process_pending_messages()

    suggestions_result = get_order_suggestions()

    suggestions = suggestions_result.get("suggestions", [])

    messages = get_messages(200)

    alerts = get_alerts("Open")

    return {
        "success": True,
        "scan_id": scan_id,
        "inventory": inventory,
        "expiry": expiry,
        "orders": suggestions,
        "new_alerts": len(alerts),
        "alerts": alerts,
        "open_alerts": len(alerts),
        "processed_messages": delivered,
        "activity": activity_log.copy(),
        "messages": messages,
        "message_count": len(messages)
    }


def process_sale(items):

    """Process a sale and notify the other agents."""

    log_event(
        "Sales Agent",
        "New Sale",
        "Processing customer order"
    )

    sale = record_sale(items)

    if not sale.get("success"):

        log_event(
            "Sales Agent",
            "Sale Failed",
            sale.get("message", "Sale failed")
        )

        return {
            "success": False,
            "sale": sale,
            "activity": activity_log.copy(),
            "messages": get_messages(200)
        }

    _send(
        "Sales Agent",
        "Inventory Agent",
        "SALE_COMPLETED",
        {
            "sale_id": sale.get("sale_id"),
            "items": items
        },
        "Sale completed; inventory agent will recheck stock"
    )

    process_pending_messages()

    log_event(
        "Sales Agent",
        "Sale Completed",
        f"Sale ID: {sale.get('sale_id')}"
    )

    system_result = run_system_check()

    return {
        "success": True,
        "sale": sale,
        "system": system_result,
        "activity": activity_log.copy(),
        "messages": get_messages(200)
    }


def start_background_monitor(interval_seconds=3600):

    """Run an initial scan, then repeat hourly."""

    global _monitor_started

    with _monitor_lock:

        if _monitor_started:
            return

        _monitor_started = True

    def monitor():

        try:
            run_system_check()

        except Exception as exc:

            log_event(
                "System",
                "Automatic Check Failed",
                str(exc)
            )

        while True:

            time.sleep(interval_seconds)

            try:
                run_system_check()

            except Exception as exc:

                log_event(
                    "System",
                    "Automatic Check Failed",
                    str(exc)
                )

    thread = threading.Thread(
        target=monitor,
        name="pharmacy-agent-monitor",
        daemon=True
    )

    thread.start()


if __name__ == "__main__":
    result = run_system_check()
    print("System result:", {
        "success": result["success"],
        "messages": result["message_count"]
    })
