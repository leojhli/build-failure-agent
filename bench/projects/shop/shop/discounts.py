"""Discounts are tried in order. Each returns the cents to take off a line or a cart."""

from .money import scale

BULK_MINIMUM = 10
BULK_FACTOR = "0.10"
COUPONS = {
    "WELCOME5": {"cents": 500, "minimum": 2000},
    "SPRING15": {"factor": "0.15", "minimum": 5000},
}


def bulk(product, quantity):
    if quantity >= BULK_MINIMUM:
        return scale(product.price * quantity, BULK_FACTOR)
    return 0


def coupon(code, subtotal):
    rule = COUPONS.get(code.upper())
    if rule is None:
        raise ValueError(f"unknown coupon {code}")
    if subtotal < rule["minimum"]:
        return 0
    if "cents" in rule:
        return min(rule["cents"], subtotal)
    return scale(subtotal, rule["factor"])
