import json
from pathlib import Path

from .money import scale

RATES = Path(__file__).parent.parent / "data" / "tax_rates.json"


def load_rates(path=RATES):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def tax_for(lines, province, discount=0, rates=None):
    """Tax on the taxable lines, after sharing the discount out by value."""
    rule = (rates or load_rates())[province]
    subtotal = sum(line.total for line in lines)
    taxable = sum(line.total for line in lines if line.product.category not in rule["exempt"])
    if subtotal == 0:
        return 0
    share = discount * taxable // subtotal
    return scale(taxable - share, rule["rate"])
