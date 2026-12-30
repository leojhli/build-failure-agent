from webapi import auth


def test_login_is_needed_to_write(api):
    assert api("POST", "/notes", json={"title": "a"}) == (401, {"error": "missing token"})


def test_token_expires(api, ana):
    api.time += 3599
    assert api("POST", "/notes", json={"title": "a"}, headers=ana)[0] == 201
    api.time += 1
    answer = api("POST", "/notes", json={"title": "b"}, headers=ana)
    assert answer == (401, {"error": "token expired"})


def test_changed_token_is_refused(api, ana):
    forged = {"Authorization": ana["Authorization"].replace("ana", "bob")}
    assert api("POST", "/notes", json={"title": "a"}, headers=forged)[1] == {
        "error": "bad signature"
    }


def test_user_names_may_contain_colons(api):
    token = auth.make_token(api.app.settings, "team:ana", api.time)
    assert auth.check_token(api.app.settings, token, api.time) == "team:ana"


def test_only_the_owner_can_delete(api, ana):
    api("POST", "/notes", json={"title": "a"}, headers=ana)
    assert api("DELETE", "/notes/1", headers=api.login("bo"))[0] == 401
    assert api("DELETE", "/notes/1", headers=ana) == (204, {})
    assert api("GET", "/notes/1")[0] == 404
