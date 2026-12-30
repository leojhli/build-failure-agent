from .errors import BadRequest


def check(data, rules):
    """Return the fields named in `rules`, or raise BadRequest listing every problem."""
    problems = {}
    clean = {}
    for name, (kind, required, limit) in rules.items():
        value = data.get(name)
        if value is None:
            if required:
                problems[name] = "required"
            continue
        if not isinstance(value, kind) or isinstance(value, bool) and kind is int:
            problems[name] = f"must be {kind.__name__}"
        elif limit is not None and (len(value) if kind is str else value) > limit:
            problems[name] = f"must be at most {limit}"
        else:
            clean[name] = value.strip() if kind is str else value
    if problems:
        raise BadRequest("invalid input", fields=problems)
    return clean
