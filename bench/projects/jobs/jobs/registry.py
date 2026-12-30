_handlers = {}


def handler(name):
    def register(function):
        if name in _handlers:
            raise ValueError(f"two handlers are named {name}")
        _handlers[name] = function
        return function

    return register


def find(name):
    try:
        return _handlers[name]
    except KeyError:
        raise LookupError(f"no handler for {name}") from None
