import pytest

from shop import Cart, Catalog


def order(*items, province="ON", code=None):
    cart = Cart(Catalog.load(), province)
    for sku, quantity in items:
        cart.add(sku, quantity)
    if code:
        cart.apply(code)
    return cart.summary()


def test_fixed_coupon():
    assert order(("TEE-01", 1), code="welcome5")["discount"] == 500


def test_coupon_below_minimum_is_ignored():
    assert order(("SOAP-1", 2), code="WELCOME5")["discount"] == 0


def test_bulk_starts_at_ten():
    assert order(("SOAP-1", 9))["subtotal"] == 3825
    assert order(("SOAP-1", 10))["subtotal"] == 3825


def test_discount_is_shared_before_tax():
    summary = order(("TEE-01", 2), ("BOOK-1", 1), code="SPRING15")
    assert summary["discount"] == 1170
    assert summary["tax"] == 530


def test_free_shipping_uses_the_discounted_price():
    assert order(("BOOK-1", 2), ("TEE-01", 1), code="SPRING15")["shipping"] == 1299
    assert order(("BOOK-1", 3))["shipping"] == 0


@pytest.mark.parametrize("province,tax", [("BC", 288), ("AB", 120), ("QC", 359)])
def test_provinces(province, tax):
    assert order(("TEE-01", 1), province=province)["tax"] == tax


def test_large_amounts_are_grouped():
    from shop.money import show

    assert show(123456789) == "$1,234,567.89"
    assert show(-5) == "-$0.05"
