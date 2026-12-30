import pytest

from shop import Cart, Catalog


@pytest.fixture
def cart():
    return Cart(Catalog.load())


def test_totals_for_a_small_order(cart):
    cart.add("MUG-01", 2)
    assert cart.summary() == {
        "subtotal": 2500, "discount": 0, "tax": 325, "shipping": 1299, "total": 4124,
    }


def test_adding_twice_merges_lines(cart):
    cart.add("soap-1")
    cart.add("SOAP-1", 2)
    assert len(cart.lines) == 1
    assert cart.summary()["subtotal"] == 1275


def test_exempt_goods_are_not_taxed(cart):
    cart.add("BOOK-1")
    cart.add("TEE-02")
    assert cart.summary()["tax"] == 0


def test_receipt(cart):
    cart.add("TEE-01", 10)
    cart.apply("SPRING15")
    assert cart.receipt() == "10 x Cotton tee: $216.00\nTotal: $207.47"


def test_quantity_must_be_positive(cart):
    with pytest.raises(ValueError):
        cart.add("MUG-01", 0)
