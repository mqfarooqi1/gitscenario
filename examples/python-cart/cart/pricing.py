"""A tiny pricing module used as a GitScenario example and test fixture."""

from __future__ import annotations


class InvalidQuantityError(ValueError):
    pass


class UnknownCouponError(KeyError):
    pass


COUPONS = {"SAVE10": 0.10, "HALF": 0.50}


def line_total(unit_price: float, quantity: int) -> float:
    if quantity <= 0:
        raise InvalidQuantityError(f"quantity must be positive, got {quantity}")
    return round(unit_price * quantity, 2)


def apply_coupon(total: float, code: str | None) -> float:
    if code is None:
        return total
    try:
        rate = COUPONS[code.upper()]
    except KeyError:
        raise UnknownCouponError(code) from None
    return round(total * (1 - rate), 2)


def shipping_fee(total: float) -> float:
    return 0.0 if total >= 50 else 4.99
