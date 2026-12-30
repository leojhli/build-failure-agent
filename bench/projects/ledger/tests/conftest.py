import pytest

from ledger import Store


@pytest.fixture
def store():
    store = Store()
    store.add_account("Salary", "income")
    store.add_account("Food", "expense")
    return store
