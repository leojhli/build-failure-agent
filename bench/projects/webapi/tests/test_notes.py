import pytest


def add(api, who, title, **extra):
    return api("POST", "/notes", json={"title": title, **extra}, headers=who)


def test_create_and_read(api, ana):
    status, note = add(api, ana, "  Shopping ", stars=3)
    assert (status, note) == (201, {"id": 1, "owner": "ana", "title": "Shopping", "stars": 3})
    assert api("GET", "/notes/1") == (200, note)


def test_same_title_twice_is_a_conflict(api, ana):
    add(api, ana, "a")
    assert add(api, ana, "a")[0] == 409
    assert add(api, api.login("bo"), "a")[0] == 201


@pytest.mark.parametrize(
    "body,fields",
    [
        ({}, {"title": "required"}),
        ({"title": 5, "stars": 9}, {"title": "must be str", "stars": "must be at most 5"}),
        ({"title": "x" * 81}, {"title": "must be at most 80"}),
        ({"title": "a", "stars": True}, {"stars": "must be int"}),
    ],
)
def test_every_problem_is_listed(api, ana, body, fields):
    status, answer = api("POST", "/notes", json=body, headers=ana)
    assert status == 400
    assert answer["fields"] == fields


def test_most_stars_first(api, ana):
    for title, stars in [("a", 1), ("b", 5), ("c", 1)]:
        add(api, ana, title, stars=stars)
    titles = [n["title"] for n in api("GET", "/notes")[1]["items"]]
    assert titles == ["b", "a", "c"]


def test_pages(api, ana):
    for n in range(45):
        add(api, ana, f"note {n}")
    first = api("GET", "/notes")[1]
    assert (len(first["items"]), first["pages"], first["next"]) == (20, 3, 2)
    last = api("GET", "/notes", query={"page": "3"})[1]
    assert (len(last["items"]), last["next"]) == (5, None)
    assert api("GET", "/notes", query={"page": "0"})[0] == 400
    assert api("GET", "/notes", query={"page": "x"})[0] == 400


def test_exactly_full_page_has_no_next(api, ana):
    for n in range(20):
        add(api, ana, f"note {n}")
    assert api("GET", "/users/ana/notes")[1]["next"] is None


def test_unknown_paths(api):
    assert api("GET", "/notes/99")[0] == 404
    assert api("GET", "/notes/abc")[0] == 404
    assert api("PATCH", "/notes")[0] == 404
