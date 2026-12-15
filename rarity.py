"""Rarity badges for the card pages: a small pill naming a card's rarity,
coloured by how rare it is, used by missing_cards.py's set overview (on
each card picture) and spares_page.py (next to each card's name).

The rarities themselves are TCGdex's names for them ("Common",
"Special illustration rare", ...); missing_cards.add_rarities looks them up.
"""
import html

try:
    from vendor_binder import binder_cover
    _abbreviate = binder_cover._abbreviate_rarity
except ImportError:  # no submodule: initials, as binder_cover falls back to
    def _abbreviate(name):
        return "".join(w[0].upper() for w in name.replace("-", " ").split()) or "?"


# The symbol printed on the card for the rarities that have a well-known
# one; any other rarity shows binder_cover's short code for it (SR, ACE,
# PR, ...).
RARITY_SYMBOLS = {
    "common": "●", "uncommon": "◆", "rare": "★", "rare holo": "★", "holo rare": "★",
    "double rare": "★★", "ultra rare": "★★", "illustration rare": "★",
    "special illustration rare": "★★", "hyper rare": "★★★",
    "one diamond": "◆", "two diamond": "◆◆", "three diamond": "◆◆◆", "four diamond": "◆◆◆◆",
    "one star": "★", "two star": "★★", "three star": "★★★", "crown": "♛",
}
# Japanese cards print a letter code instead, but TCGdex gives them the
# English rarity names, so they're mapped back to what's on the card. A
# rarity not here shows binder_cover's short code, as above.
JA_RARITY_CODES = {
    "common": "C", "uncommon": "U", "rare": "R", "rare holo": "R", "holo rare": "R",
    "double rare": "RR", "triple rare": "RRR", "illustration rare": "AR",
    "ultra rare": "SR", "special illustration rare": "SAR", "hyper rare": "UR",
    "shiny rare": "S", "shiny ultra rare": "SSR", "character rare": "CHR",
    "character super rare": "CSR", "radiant rare": "K", "futuristic rare": "FUR",
    # TCGdex calls some Japanese SRs "Secret Rare" (M1S-078), the rest "Ultra Rare".
    "secret rare": "SR",
}
# What each Japanese code stands for, shown when a badge is hovered: TCGdex's
# English names don't match (its "Illustration rare" is an Art Rare, AR).
JA_RARITY_NAMES = {
    "C": "Common", "U": "Uncommon", "R": "Rare", "RR": "Double Rare", "RRR": "Triple Rare",
    "AR": "Art Rare", "SR": "Super Rare", "SAR": "Special Art Rare", "UR": "Ultra Rare",
    "MUR": "Mega Ultra Rare", "S": "Shiny Rare", "SSR": "Shiny Super Rare",
    "CHR": "Character Rare", "CSR": "Character Super Rare", "K": "Radiant Rare",
    "FUR": "Futuristic Rare", "CC": "Classic Collection", "ACE": "ACE SPEC Rare",
    "BWR": "Black White Rare",
}
# Each rarity's badge colour (the CSS class r-<colour>), climbing from grey
# through silver, bronze and gold to the deep gold of the rarest (UR/MUR),
# with a rainbow for M6a's RGB rares, rarer still. Rarities that sit
# outside that ladder (ACE, shiny, character, ...) get colours of their own.
# Any other rarity gets the plain dark badge.
RARITY_COLOURS = {
    "common": "c", "one diamond": "c",
    "uncommon": "u", "two diamond": "u",
    "rare": "r", "rare holo": "r", "holo rare": "r", "three diamond": "r",
    "double rare": "rr", "four diamond": "rr", "holo rare v": "rr", "holo rare vmax": "rr",
    "holo rare vstar": "rr",
    "triple rare": "rrr",
    "illustration rare": "ar", "art rare": "ar", "one star": "ar",
    "ultra rare": "sr", "super rare": "sr",
    "special illustration rare": "sar", "special art rare": "sar", "two star": "sar",
    "hyper rare": "ur", "mega hyper rare": "ur", "secret rare": "ur", "three star": "ur",
    "crown": "ur",
    "rgb rare": "rgb",
    "classic collection": "cc", "futuristic rare": "fur",
    "shiny rare": "s", "shiny rare v": "s", "shiny rare vmax": "s", "shiny ultra rare": "ssr",
    "character rare": "chr", "character super rare": "csr",
    "ace spec rare": "ace", "radiant rare": "k", "black white rare": "bwr", "promo": "pr",
}


def rarity_badge(rarity, lang="en", set_id="", number=""):
    """The small rarity icon drawn on a missing card's picture (its full name
    shown when hovered), or "" if the rarity isn't known. For a card from
    TCGdex's `lang` dataset, numbered `number` in set `set_id`: Japanese
    cards get the letter code they print (see JA_RARITY_CODES), the rest
    the symbol."""
    if not rarity:
        return ""
    key = rarity.strip().lower()
    if lang == "ja" and key == "mega hyper rare":
        # TCGdex calls both 151's UR and the MEGA sets' MUR (M1L, M2a, ...) this.
        label = "MUR" if set_id.upper().startswith("M") else "UR"
    elif lang == "ja" and key == "rgb rare" and number:
        # Numbered R, G and B, and printed "R/RGB" etc. (M6a).
        label = f"{number}/RGB"
    elif lang == "ja":
        label = JA_RARITY_CODES.get(key)
    else:
        label = RARITY_SYMBOLS.get(key)
    label = label or _abbreviate(rarity)
    # A Japanese "Secret Rare" is an SR (see JA_RARITY_CODES), so coloured like one.
    colour = "sr" if lang == "ja" and key == "secret rare" else RARITY_COLOURS.get(key)
    e = html.escape
    cls = f"rarity r-{colour}" if colour else "rarity"
    title = rarity
    if lang == "ja":
        title = "RGB Rare" if label.endswith("/RGB") else JA_RARITY_NAMES.get(label, rarity)
    return f'<span class="{cls}" title="{e(title)}">{e(label)}</span>'


# The distribution page's columns, commonest first, each a Japanese rarity
# and its English equivalent: (Japanese code, English code, name, badge
# colour, other codes that count in it as "ja:..." or "en:..."). The same
# letters can differ: an English UR is a Japanese SR, and a Japanese UR (a
# gold card) an English HR.
RARITY_COLUMNS = (
    ("C", "C", "Common", "c", ()), ("U", "U", "Uncommon", "u", ()),
    ("R", "R", "Rare, holo or not", "r", ("en:RH",)),
    ("RR", "RR", "Double Rare, and English Rare Holo V", "rr", ("en:V",)),
    ("RRR", "VMAX", "Triple Rare; English Rare Holo VMAX and VSTAR", "rrr", ()),
    ("K", "K", "Radiant Rare", "k", ()), ("ACE", "ACE", "ACE SPEC Rare", "ace", ()),
    ("AR", "IR", "Art Rare; English Illustration Rare", "ar", ()),
    ("CHR", "TG", "Character Rare; English Trainer Gallery", "chr", ()),
    ("S", "S", "Shiny Rare", "s", ()),
    ("SR", "UR", "Super Rare; English Ultra Rare", "sr", ()),
    ("CSR", "CSR", "Character Super Rare", "csr", ()),
    ("SSR", "SSR", "Shiny Super Rare; English Shiny Ultra Rare", "ssr", ()),
    ("MAR", "MAR", "Mega Attack Rare", "", ()), ("PR", "PR", "Pikachu Rare", "", ()),
    ("CC", "CC", "Classic Collection", "cc", ()),
    ("SAR", "SIR", "Special Art Rare; English Special Illustration Rare", "sar", ()),
    ("UR", "HR", "Japanese Ultra Rare (gold) and Hyper Rare (rainbow); English Hyper, Rainbow "
                 "and Secret Rare", "ur", ("ja:HR", "en:SEC")),
    ("BWR", "BWR", "Black White Rare", "bwr", ()), ("FUR", "FUR", "Futuristic Rare", "fur", ()),
    ("MUR", "MHR", "Mega Ultra Rare; English Mega Hyper Rare", "ur", ()),
    ("RGB", "RGB", "RGB Rare", "rgb", ()), ("P", "P", "Promo", "pr", ()),
)
_MATCHED = {key: c[0] for c in RARITY_COLUMNS for key in (f"ja:{c[0]}", f"en:{c[1]}", *c[4])}


def matched_rarity(code, language):
    """The Japanese code of the RARITY_COLUMNS column that a `language`
    card's rarity_column `code` counts in, or `code` itself if none does."""
    return _MATCHED.get(f"{'en' if language.lower() == 'english' else 'ja'}:{code}", code)


NO_RARITY = "C"  # cards with none printed or known are taken to be commons
# RareCandy's codes that aren't the column's own. Its RR is a Rare Rainbow
# and RU a Rare Ultra, on English cards.
_EXPORT_COLUMNS = {
    "ja": {"DR": "RR", "TR": "RRR", "CR": "CHR", "FR": "FUR", "IR": "AR", "SIR": "SAR"},
    "en": {"DR": "RR", "RR": "HR", "RU": "UR", "RHV": "V", "TGRH": "TG", "FR": "FUR", "SAR": "SIR"},
}
# TCGdex's names; a Japanese card's are looked up in JA_RARITY_CODES too.
_NAME_COLUMNS = {
    "common": "C", "uncommon": "U", "rare": "R", "rare holo": "RH", "holo rare": "RH",
    "double rare": "RR", "holo rare v": "V", "holo rare vmax": "VMAX", "holo rare vstar": "VMAX",
    "radiant rare": "K", "ace spec rare": "ACE", "illustration rare": "IR", "shiny rare": "S",
    "ultra rare": "UR", "shiny ultra rare": "SSR", "mega attack rare": "MAR", "pikachu rare": "PR",
    "classic collection": "CC", "special illustration rare": "SIR", "secret rare": "SEC",
    "hyper rare": "HR", "black white rare": "BWR", "futuristic rare": "FUR",
    "mega hyper rare": "MHR", "rgb rare": "RGB", "promo": "P",
    "rare holo v": "V", "rare holo vmax": "VMAX", "rare holo vstar": "VMAX",
    "rare ultra": "UR", "rare rainbow": "HR", "rare secret": "SEC",
    "trainer gallery rare holo": "TG", "full art trainer": "UR",
}
_JA_NAME_CODES = {name.lower(): code for code, name in JA_RARITY_NAMES.items()}


def rarity_column(code, name, japanese, set_id=""):
    """The code for a card's rarity as its language prints it, from RareCandy's `code` for its
    rarity or, if that's blank, TCGdex's `name` for it; NO_RARITY with
    neither."""
    if code:
        code = code.strip().upper()
        if code == "TGRH" and set_id.lower() == "swsh12.5gg":
            return "IR"  # the Galarian Gallery's are VSTAR Universe's ARs, not CHRs
        return _EXPORT_COLUMNS["ja" if japanese else "en"].get(code, code)
    key = (name or "").strip().lower()
    if not key or key == "none":
        return NO_RARITY
    if japanese and key == "mega hyper rare":
        return "MUR" if set_id.upper().startswith("M") else "UR"  # as rarity_badge
    if japanese and key in JA_RARITY_CODES:
        return JA_RARITY_CODES[key]
    code = _NAME_COLUMNS.get(key) or _abbreviate(name)
    # Initials can clash: a Prism Rare isn't a PR (Pikachu Rare).
    return name if key not in _NAME_COLUMNS and code in _NAME_COLUMNS.values() else code


def pulse_rarity_column(name, japanese, set_id=""):
    """rarity_column for PulseAPI's `name` for a rarity: it has the Japanese
    names for Japanese cards, where TCGdex has the English ones."""
    code = _JA_NAME_CODES.get((name or "").strip().lower()) if japanese else None
    return code or rarity_column("", name, japanese, set_id)


# The look of every badge, and each rarity's colours (see RARITY_COLOURS).
# Pages position it themselves.
BADGE_CSS = """
.rarity { display: inline-block; font-size: 11px; font-weight: 700; line-height: 1;
          padding: 3px 6px; border-radius: 999px; cursor: help; letter-spacing: .02em;
          white-space: nowrap; color: #fff; background: rgba(20, 20, 24, .82); }
.rarity.r-c { color: #2c2c30; background: #e4e4e8; }
.rarity.r-u { color: #fff; background: #8a8f99; }
.rarity.r-r { color: #fff; background: #2f3542; }
.rarity.r-rr { color: #1c1c1e; background: linear-gradient(135deg, #f4f5f7, #b9bec7); }
.rarity.r-rrr { color: #10243f; background: linear-gradient(135deg, #e3ecf7, #86a0c4); }
.rarity.r-ar { color: #fff; background: linear-gradient(135deg, #e0a36a, #8c4f1d); }
.rarity.r-sr { color: #2a1f4a; background: linear-gradient(135deg, #f3f0ff, #ada1d8); }
.rarity.r-sar { color: #3b2a00; background: linear-gradient(135deg, #ffe9a0, #e0b023); }
.rarity.r-ur { color: #fff6dc; background: linear-gradient(135deg, #e3ad1c, #7d5200); }
.rarity.r-rgb { color: #fff; text-shadow: 0 1px 2px rgba(0, 0, 0, .7);
                background: linear-gradient(90deg, #ff4d5e, #ff9f1c, #ffd93d, #3ccf6e, #2f9bff,
                                            #8a5cff); }
.rarity.r-cc { color: #4a3a0c; background: linear-gradient(135deg, #fffaeb, #e6cf8f); }
.rarity.r-fur { color: #3d1c0c; background: linear-gradient(135deg, #ffd8c2, #c9825a); }
.rarity.r-s { color: #06302b; background: linear-gradient(135deg, #d4f7f2, #5fc4b6); }
.rarity.r-ssr { color: #fff; background: linear-gradient(135deg, #3fb7a6, #1b6159); }
.rarity.r-chr { color: #4a0f28; background: linear-gradient(135deg, #ffe0ec, #e98fb3); }
.rarity.r-csr { color: #fff; background: linear-gradient(135deg, #e0569a, #8e1d55); }
.rarity.r-ace { color: #fff; background: linear-gradient(135deg, #ff6b6b, #b71c1c); }
.rarity.r-k { color: #3d2200; background: linear-gradient(135deg, #ffd59a, #e08a1e); }
.rarity.r-bwr { color: #fff; background: linear-gradient(135deg, #6b6b70 0 50%, #0d0d0f 50%); }
.rarity.r-pr { color: #fff; background: linear-gradient(135deg, #6fa8ff, #2459b8); }
"""
