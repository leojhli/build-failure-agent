import re

from .errors import NotFound


class Router:
    def __init__(self):
        self._routes = []

    def add(self, method, pattern, view):
        regex = re.sub(r"<(int:)?(\w+)>", _group, pattern)
        self._routes.append((method, re.compile(f"^{regex}$"), view))

    def match(self, method, path):
        for route_method, regex, view in self._routes:
            found = regex.match(path)
            if found and route_method == method:
                return view, _convert(found.groupdict())
        raise NotFound(f"no route for {method} {path}")


def _group(match):
    if match[1]:
        return rf"(?P<{match[2]}__int>\d+)"
    return f"(?P<{match[2]}>[^/]+)"


def _convert(params):
    return {
        name.removesuffix("__int"): int(value) if name.endswith("__int") else value
        for name, value in params.items()
    }
