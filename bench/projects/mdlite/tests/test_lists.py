from html.parser import HTMLParser

from mdlite import to_html


class Balance(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []

    def handle_starttag(self, tag, attrs):
        self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack.pop() == tag


def check(source):
    html = to_html(source)
    parser = Balance()
    parser.feed(html)
    assert parser.stack == []
    return html


def test_flat():
    assert check("- a\n- b") == "<ul><li>a</li><li>b</li></ul>"


def test_numbered():
    assert check("1. a\n2. b") == "<ol><li>a</li><li>b</li></ol>"


def test_nested():
    html = check("- a\n  - b\n    - c\n- d")
    assert html == (
        "<ul><li>a<ul><li>b<ul><li>c</li></ul></li></ul></li><li>d</li></ul>"
    )


def test_list_ends_a_paragraph():
    assert check("intro\n- a") == "<p>intro</p>\n<ul><li>a</li></ul>"
