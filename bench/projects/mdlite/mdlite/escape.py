_REPLACEMENTS = [("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ('"', "&quot;")]


def escape(text):
    for old, new in _REPLACEMENTS:
        text = text.replace(old, new)
    return text


def safe_url(url):
    """Only let links that start with a known scheme or stay on the site through."""
    head = url.strip().lower()
    if head.startswith(("http://", "https://", "mailto:", "/", "#")):
        return escape(url.strip())
    return "#"
