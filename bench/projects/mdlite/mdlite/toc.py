from .blocks import parse
from .slugs import Slugs


def contents(source, max_level=3):
    """[(level, title, slug)] for each heading down to max_level."""
    slugs = Slugs()
    entries = []
    for block in parse(source):
        if block.kind != "heading":
            continue
        slug = slugs.make(block.text)
        if block.level <= max_level:
            entries.append((block.level, block.text, slug))
    return entries
