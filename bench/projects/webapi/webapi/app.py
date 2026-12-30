from . import auth
from .errors import ApiError, BadRequest, Conflict, NotFound, Unauthorized
from .pages import paginate
from .routes import Router
from .settings import Settings
from .validate import check

NOTE = {"title": (str, True, 80), "stars": (int, False, 5)}


class App:
    def __init__(self, settings=None, now=lambda: 0):
        self.settings = settings or Settings.from_env()
        self.now = now
        self.notes = {}
        self.next_id = 1
        self.router = Router()
        self.router.add("GET", "/notes", self.list_notes)
        self.router.add("POST", "/notes", self.create_note)
        self.router.add("GET", "/notes/<int:note_id>", self.get_note)
        self.router.add("DELETE", "/notes/<int:note_id>", self.delete_note)
        self.router.add("GET", "/users/<name>/notes", self.user_notes)

    def handle(self, method, path, query=None, json=None, headers=None):
        """Returns (status, body)."""
        headers = {k.lower(): v for k, v in (headers or {}).items()}
        try:
            view, params = self.router.match(method, path)
            return view(query=query or {}, json=json or {}, headers=headers, **params)
        except ApiError as error:
            return error.status, {"error": error.message, **error.details}

    def _user(self, headers):
        scheme, _, token = headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer":
            raise Unauthorized("missing token")
        return auth.check_token(self.settings, token, self.now())

    def _page(self, notes, query):
        try:
            page = int(query.get("page", 1))
        except ValueError:
            raise BadRequest("page must be a number") from None
        return 200, paginate(notes, page, self.settings.page_size)

    def list_notes(self, query, **_):
        notes = sorted(self.notes.values(), key=lambda n: (-n["stars"], n["id"]))
        return self._page(notes, query)

    def user_notes(self, name, query, **_):
        return self._page([n for n in self.notes.values() if n["owner"] == name], query)

    def create_note(self, json, headers, **_):
        owner = self._user(headers)
        data = {"stars": 0, **check(json, NOTE)}
        if any(n["title"] == data["title"] and n["owner"] == owner for n in self.notes.values()):
            raise Conflict("you already have a note with that title")
        note = {"id": self.next_id, "owner": owner, **data}
        self.notes[self.next_id] = note
        self.next_id += 1
        return 201, note

    def get_note(self, note_id, **_):
        if note_id not in self.notes:
            raise NotFound(f"no note {note_id}")
        return 200, self.notes[note_id]

    def delete_note(self, note_id, headers, **_):
        user = self._user(headers)
        _, note = self.get_note(note_id)
        if note["owner"] != user:
            raise Unauthorized("not your note")
        del self.notes[note_id]
        return 204, {}
