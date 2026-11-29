"""
The bar along the top of the published pages: the site's name, linking back
to the homepage (index.html, which publish.sh writes with homepage.py), and
a link to each page with the current one marked. missing_cards.py,
price_search.py and spares_page.py each put nav_html() at the top of their
page and NAV_CSS in its style, so the three pages start the same way.

HEADER_CSS is the title block they share (big title, a muted line under it,
number tiles beside it), for a page whose own style doesn't already have it.
"""
import html

SITE_TITLE = "Paul's Pokémon Cards"
HOME = "index.html"
# (file, name in the bar), in the homepage's order.
PAGES = (("missing_cards.html", "Missing cards"),
         ("price_table.html", "Prices"),
         ("spares.html", "Spares"))

# Its own colours, so it looks the same whatever the page's style calls them.
NAV_CSS = """
.site-nav { --nav-fg: #1c1c1e; --nav-muted: #6e6e73; --nav-line: #e4e2dc; --nav-on: #1c1c1e;
            --nav-on-fg: #fff;
            display: flex; flex-wrap: wrap; align-items: center; gap: 8px 18px; margin: 0 0 22px;
            padding: 0 0 12px; border-bottom: 1px solid var(--nav-line);
            font: 14px/1.4 system-ui, -apple-system, "Segoe UI", "Hiragino Sans", sans-serif; }
@media (prefers-color-scheme: dark) {
  .site-nav { --nav-fg: #f2f2f4; --nav-muted: #9d9da6; --nav-line: #2c2c31; --nav-on: #f2f2f4;
              --nav-on-fg: #111113; }
}
.site-nav a { color: var(--nav-muted); text-decoration: none; border-radius: 999px; }
.site-nav a:hover { color: var(--nav-fg); text-decoration: none; }
.site-nav .home { color: var(--nav-fg); font-weight: 650; margin-right: auto;
                  display: inline-flex; align-items: center; gap: 8px; }
.site-nav .home::before { content: "←"; color: var(--nav-muted); font-weight: 400; }
.site-nav .pages { display: flex; flex-wrap: wrap; gap: 4px; }
.site-nav .pages a { padding: 4px 12px; }
.site-nav .pages a[aria-current] { background: var(--nav-on); color: var(--nav-on-fg); font-weight: 600; }
"""

HEADER_CSS = """
header.top { display: flex; flex-wrap: wrap; gap: 24px; align-items: center; margin-bottom: 20px; }
header.top .intro { flex: 1 1 300px; }
header.top h1 { font-size: 32px; letter-spacing: -0.02em; margin: 0 0 4px; }
header.top .sub { color: var(--muted); margin: 0; font-size: 15px; }
header.top .stats { display: flex; flex-wrap: wrap; gap: 10px; }
header.top .stat { border: 1px solid var(--line); border-radius: 14px; padding: 10px 16px; min-width: 120px; }
header.top .stat b { display: block; font-size: 24px; letter-spacing: -0.01em;
                     font-variant-numeric: tabular-nums; }
header.top .stat span { color: var(--muted); font-size: 13px; }
"""


def nav_html(current):
    """The bar for the page `current` (e.g. "spares.html")."""
    e = html.escape
    on = ' aria-current="page"'
    links = "".join(f'<a href="{e(page)}"{on if page == current else ""}>{e(name)}</a>'
                    for page, name in PAGES)
    return (f'<nav class="site-nav" aria-label="Site"><a class="home" href="{HOME}">{e(SITE_TITLE)}</a>'
            f'<div class="pages">{links}</div></nav>')


def page_title(name):
    """The browser tab's title for a page: "Spares · Paul's Pokémon Cards"."""
    return f"{name} · {SITE_TITLE}"
