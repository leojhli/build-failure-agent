import csv
from dataclasses import dataclass
from pathlib import Path

from .money import to_cents

DATA = Path(__file__).parent.parent / "data" / "catalog.csv"


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    price: int
    category: str
    weight_g: int


class Catalog:
    def __init__(self, products):
        self._by_sku = {p.sku: p for p in products}

    @classmethod
    def load(cls, path=DATA):
        with open(path, newline="", encoding="utf-8") as file:
            return cls(
                Product(
                    sku=row["sku"],
                    name=row["name"],
                    price=to_cents(row["price"]),
                    category=row["category"],
                    weight_g=int(row["weight_g"]),
                )
                for row in csv.DictReader(file)
            )

    def get(self, sku):
        return self._by_sku[sku.strip().upper()]

    def __len__(self):
        return len(self._by_sku)
