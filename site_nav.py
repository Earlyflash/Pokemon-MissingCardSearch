"""
The header bar across the top of the published pages: a Poké Ball and the
site's name, linking back to the homepage (index.html, which publish.sh
writes with homepage.py), and an icon for each page with the current one
marked. missing_cards.py, price_search.py, spares_page.py and the rest each put
nav_html() first in <body>, outside their own layout, and NAV_CSS in their
style, so the bar is the same on every page: full width, its contents in a
centred column as wide as the overview's, so the icons never move between
pages. On a narrow screen the page names drop away and the icons stay.

HEADER_CSS is the title block they share (big title, a muted line under it,
number tiles beside it), for a page whose own style doesn't already have it.
"""
import html

SITE_TITLE = "Paul's Pokémon Cards"
SHORT_TITLE = "Pokémon Cards"  # in the bar on a phone, where the full name won't fit
HOME = "index.html"
WIDTH = "1180px"  # the overview's and spares page's column

_SVG = ('<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{}</svg>')
ICONS = {
    # Two cards, one behind the other: the collection.
    "cards": '<rect x="4" y="6" width="11" height="15" rx="2"/><path d="M9 3h9a2 2 0 0 1 2 2v12"/>',
    # A price tag.
    "tag": '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/>'
           '<circle cx="7.5" cy="7.5" r="1.5"/>',
    # An open binder: two pages either side of the rings.
    "binder": '<path d="M2 5h8a2 2 0 0 1 2 2v13a2 2 0 0 0-2-2H2z"/>'
              '<path d="M22 5h-8a2 2 0 0 0-2 2v13a2 2 0 0 1 2-2h8z"/>',
    # Bars of different heights: how many of each rarity.
    "chart": '<path d="M4 20h16"/><path d="M7 16v-4"/><path d="M12 16V5"/><path d="M17 16V9"/>',
    # Two arrows passing each other: trading.
    "swap": '<path d="M4 8h15l-4-4"/><path d="M20 16H5l4 4"/>',
}
BALL = ('<svg class="ball" viewBox="0 0 24 24" aria-hidden="true">'
        '<circle cx="12" cy="12" r="10.5" fill="#fff" stroke="currentColor" stroke-width="1.6"/>'
        '<path d="M1.5 12a10.5 10.5 0 0 1 21 0z" fill="#e3350d" stroke="currentColor" stroke-width="1.6"/>'
        '<path d="M1.5 12h21" stroke="currentColor" stroke-width="1.6"/>'
        '<circle cx="12" cy="12" r="3.2" fill="#fff" stroke="currentColor" stroke-width="1.6"/></svg>')

# (file, name, icon), in the homepage's order.
PAGES = (("missing_cards.html", "Missing cards", "cards"),
         ("price_table.html", "Prices", "tag"),
         ("binder.html", "Binders", "binder"),
         ("spares.html", "Spares", "swap"),
         ("distribution.html", "Distribution", "chart"))

# Its own colours and type, so it looks the same whatever the page's style
# calls them or however big its text is.
NAV_CSS = """
.site-nav { --nav-bg: #ffffff; --nav-fg: #1c1c1e; --nav-muted: #6e6e73; --nav-line: #e4e2dc;
            --nav-hover: #f1f0ec; --nav-on: #1c1c1e; --nav-on-fg: #ffffff;
            background: var(--nav-bg); border-bottom: 1px solid var(--nav-line);
            box-shadow: 0 1px 2px rgba(20, 20, 30, .04);
            font: 500 14px/1 system-ui, -apple-system, "Segoe UI", "Hiragino Sans", sans-serif;
            -webkit-font-smoothing: antialiased; }
@media (prefers-color-scheme: dark) {
  .site-nav { --nav-bg: #1b1b1e; --nav-fg: #f2f2f4; --nav-muted: #9d9da6; --nav-line: #2c2c31;
              --nav-hover: #26262a; --nav-on: #f2f2f4; --nav-on-fg: #111113;
              box-shadow: 0 1px 2px rgba(0, 0, 0, .4); }
}
.site-nav .bar { box-sizing: border-box; max-width: """ + WIDTH + """; margin: 0 auto; padding: 0 16px;
                 height: 60px; display: flex; align-items: center; gap: 12px; }
.site-nav a { color: var(--nav-muted); text-decoration: none; }
.site-nav .home { display: inline-flex; align-items: center; gap: 10px; margin-right: auto; min-width: 0;
                  color: var(--nav-fg); font-weight: 700; font-size: 16px; letter-spacing: -0.01em; }
.site-nav .home span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.site-nav .ball { width: 28px; height: 28px; flex: none; color: var(--nav-fg); }
.site-nav .pages { display: flex; gap: 4px; flex: none; }
.site-nav .pages a { display: inline-flex; align-items: center; gap: 8px; height: 40px; padding: 0 14px;
                     border-radius: 999px; transition: background .15s, color .15s; }
.site-nav .pages a:hover { background: var(--nav-hover); color: var(--nav-fg); }
.site-nav .pages a[aria-current] { background: var(--nav-on); color: var(--nav-on-fg); }
.site-nav .pages a:focus-visible, .site-nav .home:focus-visible { outline: 2px solid #1a7fd4; outline-offset: 2px; }
.site-nav .pages svg { width: 20px; height: 20px; flex: none; }
.site-nav + main { padding-top: 28px; }
@media (max-width: 640px) {
  .site-nav .bar { height: 56px; }
  .site-nav + main { padding-top: 20px; }
}
@media (max-width: 900px) {
  .site-nav .pages a { width: 44px; height: 44px; padding: 0; justify-content: center; }
  .site-nav .pages a span { position: absolute; width: 1px; height: 1px; overflow: hidden;
                            clip: rect(0 0 0 0); white-space: nowrap; }
}
.site-nav .home .short { display: none; }
@media (max-width: 500px) {
  .site-nav .home .long { display: none; }
  .site-nav .home .short { display: inline; }
}
@media (max-width: 440px) {
  .site-nav .home .short { display: none; }
}
"""

HEADER_CSS = """
header.top { display: flex; flex-wrap: wrap; gap: 20px 24px; align-items: center; margin-bottom: 20px; }
header.top .intro { flex: 1 1 300px; }
header.top h1 { font-size: 32px; letter-spacing: -0.02em; margin: 0 0 4px; }
header.top .sub { color: var(--muted); margin: 0; font-size: 15px; }
header.top .stats { display: flex; flex-wrap: wrap; gap: 10px; }
header.top .stat { border: 1px solid var(--line); border-radius: 14px; padding: 10px 16px; min-width: 120px; }
header.top .stat b { display: block; font-size: 24px; letter-spacing: -0.01em;
                     font-variant-numeric: tabular-nums; }
header.top .stat span { color: var(--muted); font-size: 13px; }
@media (max-width: 640px) {
  header.top h1 { font-size: 26px; }
  header.top .stat { min-width: 0; flex: 1 1 130px; padding: 8px 12px; }
  header.top .stat b { font-size: 20px; }
}
"""


def nav_html(current):
    """The bar for the page `current` (e.g. "spares.html")."""
    e = html.escape
    links = []
    for page, name, icon in PAGES:
        on = ' aria-current="page"' if page == current else ""
        links.append(f'<a href="{e(page)}" title="{e(name)}"{on}>{_SVG.format(ICONS[icon])}'
                     f'<span>{e(name)}</span></a>')
    return (f'<nav class="site-nav" aria-label="Site"><div class="bar">'
            f'<a class="home" href="{HOME}" title="Home">{BALL}<span class="long">{e(SITE_TITLE)}</span>'
            f'<span class="short">{e(SHORT_TITLE)}</span></a>'
            f'<div class="pages">{"".join(links)}</div></div></nav>')


def page_title(name):
    """The browser tab's title for a page: "Spares · Paul's Pokémon Cards"."""
    return f"{name} · {SITE_TITLE}"
