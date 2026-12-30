"""Checks the data files. Run in CI before the tests."""

from .catalog import Catalog
from .tax import load_rates


def main():
    catalog = Catalog.load()
    categories = {p.category for p in catalog._by_sku.values()}
    for province, rule in load_rates().items():
        unknown = set(rule["exempt"]) - categories
        if unknown:
            raise SystemExit(f"{province}: exempt categories not in the catalog: {unknown}")
    print(f"{len(catalog)} products checked")


if __name__ == "__main__":
    main()
