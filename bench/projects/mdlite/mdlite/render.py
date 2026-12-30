from .blocks import parse
from .escape import escape
from .inline import inline
from .slugs import Slugs


def to_html(source):
    slugs = Slugs()
    return "\n".join(_block(block, slugs) for block in parse(source))


def _block(block, slugs):
    if block.kind == "heading":
        slug = slugs.make(block.text)
        return f'<h{block.level} id="{slug}">{inline(block.text)}</h{block.level}>'
    if block.kind == "code":
        name = f' class="language-{escape(block.info)}"' if block.info else ""
        return f"<pre><code{name}>{escape(block.text)}</code></pre>"
    if block.kind == "quote":
        return f"<blockquote>{to_html(block.text)}</blockquote>"
    if block.kind in ("bullets", "ordered"):
        return _list(block.items, "ol" if block.kind == "ordered" else "ul")
    return f"<p>{inline(block.text)}</p>"


def _list(items, tag):
    out = []
    depth = -1
    for level, text in items:
        level = min(level, depth + 1)
        if level > depth:
            out.append(f"<{tag}>")
        else:
            out.append("</li>" + f"</{tag}></li>" * (depth - level))
        out.append(f"<li>{inline(text)}")
        depth = level
    out.append("</li>" + f"</{tag}></li>" * depth + f"</{tag}>")
    return "".join(out)
