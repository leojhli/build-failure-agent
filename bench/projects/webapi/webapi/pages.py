from .errors import BadRequest


def paginate(items, page, size):
    if page < 1:
        raise BadRequest("page must be at least 1")
    pages = max(1, -(-len(items) // size))
    start = (page - 1) * size
    return {
        "items": items[start : start + size],
        "page": page,
        "pages": pages,
        "next": page + 1 if page < pages else None,
    }
