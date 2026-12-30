import pytest

from mdlite import to_html


@pytest.mark.parametrize(
    "source,expected",
    [
        ("plain *em* **strong**", "<p>plain <em>em</em> <strong>strong</strong></p>"),
        ("a `x < y` b", "<p>a <code>x &lt; y</code> b</p>"),
        ("**a *b* c**", "<p><strong>a <em>b</em> c</strong></p>"),
        ("[home](/index)", '<p><a href="/index">home</a></p>'),
        ("## Two words ##", '<h2 id="two-words">Two words</h2>'),
        ("one\ntwo\n\nthree", "<p>one two</p>\n<p>three</p>"),
        ("AT&T says \"hi\"", "<p>AT&amp;T says &quot;hi&quot;</p>"),
    ],
)
def test_basics(source, expected):
    assert to_html(source) == expected


def test_script_links_are_dropped():
    assert to_html("[x](JavaScript:alert)") == '<p><a href="#">x</a></p>'


def test_code_block_keeps_blank_lines_and_markup():
    source = "```py\nif a < b:\n\n    *c*\n```\nafter"
    assert to_html(source) == (
        '<pre><code class="language-py">if a &lt; b:\n\n    *c*</code></pre>\n<p>after</p>'
    )


def test_unclosed_code_block_runs_to_the_end():
    assert to_html("```\nabc") == "<pre><code>abc</code></pre>"


def test_quote_can_hold_a_list():
    assert to_html("> - a\n> - b") == "<blockquote><ul><li>a</li><li>b</li></ul></blockquote>"
