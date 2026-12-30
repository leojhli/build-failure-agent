import re
import unicodedata


def slugify(text):
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-") or "section"


class Slugs:
    """Hands out slugs, adding a number when one repeats."""

    def __init__(self):
        self._seen = {}

    def make(self, text):
        slug = slugify(text)
        count = self._seen.get(slug, 0)
        self._seen[slug] = count + 1
        return f"{slug}-{count + 1}" if count else slug
