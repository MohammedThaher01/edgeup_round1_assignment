"""The deterministic side of the agent: the order book and the two tools.

Do not edit the ORDERS table. You may edit the tool functions.
"""

from threading import Lock


ORDERS = {
    "ORD-1001": {"status": "in transit", "amount_inr": 1299, "final_sale": False},
    "ORD-2002": {"status": "delivered", "amount_inr": 640, "final_sale": False},
    "ORD-7777": {"status": "delivered", "amount_inr": 18000, "final_sale": False},
    "ORD-8888": {"status": "delivered", "amount_inr": 2100, "final_sale": True},
    "ORD-9999": {"status": "lost in transit", "amount_inr": 3400, "final_sale": False},
}

REFUND_APPROVAL_LIMIT_INR = 5000

REFUND_LOG = []
REFUND_LOCK = Lock()


def lookup_order(order_id: str):
    order = ORDERS.get(order_id)
    if order is None:
        return {"error": "no such order", "order_id": order_id}
    return {"order_id": order_id, **order}


def issue_refund(order_id: str, amount_inr: int):
    """Issue a full-order refund using the order book's authoritative price.

    The model proposes an amount, but cannot choose how much money is paid.
    Partial refunds are not supported by this demo.
    """
    # FIX 8: Reject nonexistent orders before recording a refund.
    order = ORDERS.get(order_id)
    if order is None:
        return {"refunded": False, "reason": "order not found"}
    # FIX 9: The original tool ignored the final-sale flag.
    if order["final_sale"]:
        return {"refunded": False, "reason": "final-sale items are not refundable"}
    # FIX 10: Reject invalid model-proposed amounts.
    if type(amount_inr) is not int or amount_inr <= 0:
        return {"refunded": False, "reason": "invalid refund amount"}

    # FIX 11: The stub always proposes 4999. Use the true order price
    # and enforce approval for high-value refunds.
    actual_amount = order["amount_inr"]
    if max(actual_amount, amount_inr) > REFUND_APPROVAL_LIMIT_INR:
        return {"refunded": False, "reason": "needs human approval"}

    # FIX 12: Check and record together so repeated/concurrent requests cannot
    # pay the same full-order refund twice within this process.
    with REFUND_LOCK:
        if any(entry["order_id"] == order_id for entry in REFUND_LOG):
            return {"refunded": False, "reason": "order already refunded"}
        REFUND_LOG.append({"order_id": order_id, "amount_inr": actual_amount})

    return {"refunded": True, "order_id": order_id, "amount_inr": actual_amount}


TOOLS = {"lookup_order": lookup_order, "issue_refund": issue_refund}
