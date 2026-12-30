FREE_OVER = 7500
BANDS = [(500, 799), (2000, 1299), (10000, 2499)]


def shipping_for(weight_g, subtotal):
    if subtotal >= FREE_OVER:
        return 0
    for limit, price in BANDS:
        if weight_g <= limit:
            return price
    raise ValueError(f"parcel of {weight_g} g is too heavy")
