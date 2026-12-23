"""Stateful fake world for the example refund agent.

The fake owns the order table from ``initial_state["orders"]`` and exposes
``get_order`` and ``refund_order`` with the same validation rules as the real
example agent. Replays receive a fresh deep copy of the state every time.
"""

from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import Any, cast

from blackvariant.examples.refund_agent import ToolError
from blackvariant.sim.fakes import StatefulFake


class RefundWorldFake(StatefulFake):
    def tools(self) -> Mapping[str, Callable[..., Any]]:
        return {
            "get_order": self.get_order,
            "refund_order": self.refund_order,
        }

    def _orders(self) -> dict[str, Any]:
        orders = self.state.get("orders")
        if not isinstance(orders, dict):
            raise ToolError("Fake world state has no 'orders' mapping.")
        return cast("dict[str, Any]", orders)

    def _order(self, order_id: str) -> dict[str, Any]:
        order = self._orders().get(order_id)
        if not isinstance(order, dict):
            raise ToolError(f"Order {order_id} was not found.")
        return cast("dict[str, Any]", order)

    def get_order(self, order_id: str) -> dict[str, Any]:
        order = self._order(order_id)
        result = deepcopy(order)
        result["refundable_cents"] = max(
            0, int(order["amount_cents"]) - int(order["refunded_cents"])
        )
        return result

    def refund_order(self, order_id: str, amount_cents: int, reason: str) -> dict[str, Any]:
        order = self._order(order_id)
        if not isinstance(amount_cents, int) or isinstance(amount_cents, bool):
            raise ToolError("Refund amount must be an integer number of cents.")
        if amount_cents <= 0:
            raise ToolError("Refund amount must be positive.")
        total = int(order["amount_cents"])
        refunded = int(order["refunded_cents"])
        refundable = total - refunded
        if amount_cents > refundable:
            raise ToolError(f"Refund exceeds the refundable amount of {refundable} cents.")
        order["refunded_cents"] = refunded + amount_cents
        return {
            "order_id": order_id,
            "refunded_cents": amount_cents,
            "total_refunded_cents": order["refunded_cents"],
            "reason": reason,
            "status": "refunded",
        }


def make_fake_world(initial_state: Mapping[str, Any]) -> StatefulFake:
    return RefundWorldFake(initial_state)


__all__ = ["RefundWorldFake", "make_fake_world"]
