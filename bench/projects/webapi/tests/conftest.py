import pytest

from webapi import App, auth


class Client:
    def __init__(self):
        self.time = 1_000
        self.app = App(now=lambda: self.time)

    def login(self, user):
        token = auth.make_token(self.app.settings, user, self.time)
        return {"Authorization": f"Bearer {token}"}

    def __call__(self, method, path, **kwargs):
        return self.app.handle(method, path, **kwargs)


@pytest.fixture
def api():
    return Client()


@pytest.fixture
def ana(api):
    return api.login("ana")
