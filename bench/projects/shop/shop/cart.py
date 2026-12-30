from dataclasses import dataclass

from . import discounts
from .money import show
from .shipping import shipping_for
from .tax import tax_for


@dataclass
class Line:
    product: object
    quantity: int

    @property
    def total(self):
        gross = self.product.price * self.quantity
        return gross - discounts.bulk(self.product, self.quantity)


class Cart:
    def __init__(self, catalog, province="ON"):
        self.catalog = catalog
        self.province = province
        self.lines = {}
        self.code = None

    def add(self, sku, quantity=1):
        if quantity < 1:
            raise ValueError("quantity must be at least 1")
        product = self.catalog.get(sku)
        if product.sku in self.lines:
            self.lines[product.sku].quantity += quantity
        else:
            self.lines[product.sku] = Line(product, quantity)

    def apply(self, code):
        self.code = code

    def summary(self):
        lines = list(self.lines.values())
        subtotal = sum(line.total for line in lines)
        discount = discounts.coupon(self.code, subtotal) if self.code else 0
        weight = sum(line.product.weight_g * line.quantity for line in lines)
        tax = tax_for(lines, self.province, discount)
        shipping = shipping_for(weight, subtotal - discount)
        return {
            "subtotal": subtotal,
            "discount": discount,
            "tax": tax,
            "shipping": shipping,
            "total": subtotal - discount + tax + shipping,
        }

    def receipt(self):
        rows = [
            f"{line.quantity} x {line.product.name}: {show(line.total)}"
            for line in self.lines.values()
        ]
        return "\n".join([*rows, f"Total: {show(self.summary()['total'])}"])
