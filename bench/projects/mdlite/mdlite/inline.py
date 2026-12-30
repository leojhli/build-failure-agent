import re

from .escape import escape, safe_url

_TOKEN = re.compile(
    r"`(?P<code>[^`]+)`"
    r"|\*\*(?P<strong>.+?)\*\*"
    r"|\*(?P<em>[^*]+)\*"
    r"|\[(?P<label>[^\]]+)\]\((?P<url>[^)\s]+)\)"
)


def inline(text):
    out = []
    position = 0
    for match in _TOKEN.finditer(text):
        out.append(escape(text[position : match.start()]))
        out.append(_token(match))
        position = match.end()
    out.append(escape(text[position:]))
    return "".join(out)


def _token(match):
    if match["code"]:
        return f"<code>{escape(match['code'])}</code>"
    if match["strong"]:
        return f"<strong>{inline(match['strong'])}</strong>"
    if match["em"]:
        return f"<em>{inline(match['em'])}</em>"
    return f'<a href="{safe_url(match["url"])}">{inline(match["label"])}</a>'
