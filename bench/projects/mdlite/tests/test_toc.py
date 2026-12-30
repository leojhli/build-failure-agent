from mdlite import contents, to_html

SOURCE = "# Guide\n## Setup\n#### Detail\n## Setup\n### Café & bar\n## ???"


def test_contents():
    assert contents(SOURCE) == [
        (1, "Guide", "guide"),
        (2, "Setup", "setup"),
        (2, "Setup", "setup-2"),
        (3, "Café & bar", "cafe-bar"),
        (2, "???", "section"),
    ]


def test_links_match_the_page():
    source = "## A\n#### B\n## B"
    html = to_html(source)
    for _, _, slug in contents(source):
        assert f'id="{slug}"' in html
    assert contents(source)[-1][2] == "b-2"
