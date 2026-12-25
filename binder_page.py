#!/usr/bin/env python3
"""
Binder page (binder.html)
-------------------------
Each set you collect laid out as it sits in a binder, a card to a pocket in
set order, so a binder on the shelf can be checked against what you
actually own: owned cards in full, missing ones as a faint picture in an
empty sleeve (marked if they're on order), spares with how many copies.

It opens like a real binder: on a wide screen two pages side by side,
page 1 alone on the right as it is when the cover opens; on a phone one
page at a time. Pick the set, and behind the gear the pockets per page
(4, 9 or 12), whether the cards past the set's printed number (secret
rares) are in the binder and whether prices show; turn pages with the buttons, the arrow keys or a swipe; or type a
card number to go to its page. The choices are remembered, and the set is
in the address (binder.html#M7-Japanese), so a set can be linked to.

missing_cards.py writes it with the rest of the pages, for every set it
lists missing cards for: those at least --min-complete (70%) complete (see
missing_cards.binder_data for what each set and card holds).
The page turn is CardboardCastle's binder (components/Binder.tsx there):
the page going over is a copy on a flap that rotates, with the new page
already underneath.
"""
import datetime
import html
import json
import os

from card_prices import prices_block
from data_dir import ensure_parent
import site_nav

PAGE_NAME = "binder.html"
# How a card's picture base URL ends for each source: (small, large).
# Card dicts in binder_data give the base and an index into this.
# The last is for a picture that comes in one size, its whole URL given.
PICTURE_SUFFIXES = (("/low.webp", "/high.webp"), ("/medium", "/large"), ("", ""))
WHOLE_PICTURE = 2

STYLE = """
:root {
  --bg: #f4f3ef; --panel: #ffffff; --text: #1c1c1e; --muted: #6e6e73; --line: #e4e2dc;
  --shadow: 0 1px 2px rgba(20, 20, 30, .06), 0 4px 14px rgba(20, 20, 30, .06);
  --cover: #2d3038; --cover-edge: #1f2127; --sheet: #ebe8e1; --pocket: #f8f7f3;
  --pocket-line: #d6d2c8; --ghost: .2; --ord: #d9741a; --ok: #1f9d63; --hole: #15161a;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #111113; --panel: #1b1b1e; --text: #f2f2f4; --muted: #9d9da6; --line: #2c2c31;
    --shadow: 0 1px 2px rgba(0, 0, 0, .4), 0 4px 14px rgba(0, 0, 0, .25);
    --cover: #24262d; --cover-edge: #0b0b0d; --sheet: #1d1e22; --pocket: #26272c;
    --pocket-line: #34353b; --ghost: .16; --ord: #f5a050; --ok: #3fcf8e; --hole: #08080a;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--bg); color: var(--text);
       font: 15px/1.45 system-ui, -apple-system, "Segoe UI", "Hiragino Sans", sans-serif;
       -webkit-font-smoothing: antialiased; }
main { max-width: """ + site_nav.WIDTH + """; margin: 0 auto; padding: 0 16px 48px; }
.controls { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.controls select, .controls input[type=search], .controls button {
  font: inherit; color: var(--text); background: var(--panel); border: 1px solid var(--line);
  border-radius: 10px; height: 40px; padding: 0 12px; }
.vh { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
/* The sets in one line that scrolls sideways, an arrow at an end with more. */
.strip { position: relative; margin: 0 0 14px; }
.sets { display: flex; gap: 20px; overflow-x: auto; overscroll-behavior-x: contain; scrollbar-width: none;
        padding: 8px 3px 10px; margin: -8px -3px 0; }
.sets::-webkit-scrollbar { display: none; }
.sets .series { flex: none; }
.sets h2 { position: sticky; left: 3px; width: max-content; }
.strip > button { position: absolute; top: 50%; z-index: 2; width: 38px; height: 38px; border-radius: 50%;
                  border: 1px solid var(--line); background: var(--panel); color: var(--text); font-size: 22px;
                  line-height: 1; cursor: pointer; box-shadow: 0 2px 10px rgba(0, 0, 0, .25); }
.strip > button[hidden] { display: none; }
.strip > button:focus-visible { outline: 2px solid #1a7fd4; outline-offset: 2px; }
#setsleft { left: -12px; } #setsright { right: -12px; }
.sets h2 { font-size: 12px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
           color: var(--muted); margin: 0 0 6px; }
.sets .row { display: flex; gap: 8px; }
.sets .tile { position: relative; flex: none; width: 128px; display: flex; flex-direction: column; align-items: stretch;
              gap: 6px; padding: 10px 10px 9px; border-radius: 12px; border: 1px solid var(--line);
              background: var(--panel); color: var(--text); font: inherit; cursor: pointer; text-align: center;
              box-shadow: var(--shadow); transition: transform .12s, border-color .12s, box-shadow .12s; }
.sets .tile:hover { transform: translateY(-2px); }
.sets .tile[aria-pressed=true] { border-color: var(--text); box-shadow: 0 0 0 1px var(--text), var(--shadow); }
.sets .tile:focus-visible { outline: 2px solid #1a7fd4; outline-offset: 2px; }
.sets .logo { height: 44px; display: flex; align-items: center; justify-content: center; }
.sets .logo img { max-width: 100%; max-height: 44px; object-fit: contain; }
.sets .logo b { font-size: 18px; }
.sets .sname { font-size: 13px; font-weight: 600; line-height: 1.25; min-height: 2.5em;
               display: flex; align-items: center; justify-content: center; }
.sets .meta { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.sets .bar { height: 4px; border-radius: 2px; background: var(--line); overflow: hidden; }
.sets .bar i { display: block; height: 100%; background: var(--ok); }
.sets .var { position: absolute; top: -7px; right: 8px; padding: 1px 7px; border-radius: 999px; font-size: 10px;
             font-weight: 700; background: #7c5cff; color: #fff; }
.controls input[type=search] { width: 140px; }
#gear { width: 40px; padding: 0; display: flex; align-items: center; justify-content: center; cursor: pointer; }
#gear svg { width: 21px; height: 21px; }
#gear:hover { border-color: var(--muted); }
#gear:focus-visible { outline: 2px solid #1a7fd4; outline-offset: 2px; }
dialog#settings { border: 0; padding: 0; border-radius: 18px; background: var(--panel); color: var(--text);
                  width: min(340px, calc(100vw - 32px)); box-shadow: 0 20px 60px rgba(0, 0, 0, .45); }
dialog#settings::backdrop { background: rgba(10, 10, 14, .35); }
dialog#settings .box { padding: 14px 20px 12px; }
dialog#settings .top { display: flex; align-items: center; justify-content: space-between; }
dialog#settings h2 { margin: 0; font-size: 19px; }
dialog#settings .close { width: 36px; height: 36px; margin-right: -8px; border: 0; border-radius: 50%; font-size: 26px;
                         line-height: 1; background: transparent; color: var(--muted); cursor: pointer; }
dialog#settings .close:hover { background: var(--bg); color: var(--text); }
dialog#settings .opt { display: flex; align-items: center; justify-content: space-between; min-height: 54px;
                       color: var(--text); border-top: 1px solid var(--line); }
dialog#settings .top + .opt { margin-top: 8px; }
dialog#settings .opt[hidden] { display: none; }
.pockets { display: inline-flex; gap: 4px; }
.pockets label { display: flex; cursor: pointer; }
.pockets input { position: absolute; opacity: 0; pointer-events: none; }
.pockets span { display: flex; padding: 6px; border-radius: 8px; opacity: .45; transition: opacity .12s; }
.pockets svg { width: 20px; height: 24px; display: block; fill: currentColor; }
.pockets label:hover span { opacity: .8; }
.pockets input:checked + span { opacity: 1; color: var(--text); background: var(--line); }
.pockets input:focus-visible + span { outline: 2px solid #1a7fd4; outline-offset: 1px; }
.switch { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; color: var(--muted); }
.switch input { position: absolute; opacity: 0; }
.switch i { width: 36px; height: 22px; border-radius: 11px; background: var(--line); position: relative;
            transition: background .15s; flex: none; }
.switch i::after { content: ""; position: absolute; top: 3px; left: 3px; width: 16px; height: 16px;
                   border-radius: 50%; background: #fff; transition: transform .15s;
                   box-shadow: 0 1px 2px rgba(0, 0, 0, .3); }
.switch input:checked + i { background: var(--ok); }
.switch input:checked + i::after { transform: translateX(14px); }
.switch input:focus-visible + i { outline: 2px solid #1a7fd4; outline-offset: 2px; }
.binder { display: flex; align-items: center; gap: 12px; outline: none; }
.binder > button { flex: none; width: 44px; height: 44px; border-radius: 50%; border: 1px solid var(--line);
                   background: var(--panel); color: var(--text); font-size: 26px; line-height: 1;
                   cursor: pointer; box-shadow: var(--shadow); transition: transform .12s, opacity .15s; }
.binder > button:hover:not(:disabled) { transform: scale(1.06); }
.binder > button:disabled { opacity: .3; cursor: default; }
.binder > button:focus-visible { outline: 2px solid #1a7fd4; outline-offset: 2px; }
.book { position: relative; flex: 1; display: flex; justify-content: center; gap: 30px;
        padding: 16px 16px 28px; border-radius: 16px; background: var(--cover); perspective: 2400px;
        box-shadow: inset 0 0 0 2px var(--cover-edge), 0 10px 30px rgba(0, 0, 0, .25);
        touch-action: pan-y; user-select: none; -webkit-user-select: none; }
.book.single { gap: 0; padding-left: 34px; }
.rings { position: absolute; top: 16px; bottom: 16px; left: 50%; width: 30px; transform: translateX(-50%);
         display: flex; flex-direction: column; justify-content: space-evenly; align-items: center;
         pointer-events: none; }
.book.single .rings { left: 17px; }
.rings span { width: 14px; height: 14px; border-radius: 50%; background: var(--hole);
              box-shadow: inset 0 2px 3px rgba(0, 0, 0, .6), 0 1px 0 rgba(255, 255, 255, .08); }
.slot { flex: 0 1 auto; width: min(calc(50% - 15px),
                                   calc((100vh - 250px) * var(--cols) * 63 / (var(--rows) * 88)));
        min-width: 0; }
.book.single .slot { width: min(100%, calc((100vh - 230px) * var(--cols) * 63 / (var(--rows) * 88))); }
.page { position: relative; height: 100%; background: var(--sheet); border-radius: 8px; padding: 10px;
        display: grid; grid-template-columns: repeat(var(--cols), 1fr); gap: 8px; align-content: start;
        box-shadow: 0 1px 3px rgba(0, 0, 0, .25); }
.page.blank { display: flex; align-items: center; justify-content: center; background: transparent;
              box-shadow: none; color: rgba(255, 255, 255, .35); font-size: 13px; text-align: center; }
.page .num { position: absolute; bottom: -2px; left: 0; right: 0; transform: translateY(100%);
             text-align: center; color: rgba(255, 255, 255, .45); font-size: 11px;
             font-variant-numeric: tabular-nums; padding-top: 2px; }
.cell { position: relative; aspect-ratio: 63 / 88; border-radius: 5px; background: var(--pocket);
        box-shadow: inset 0 0 0 1px var(--pocket-line); overflow: hidden; display: block; color: inherit;
        text-decoration: none; }
.cell::after { content: ""; position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
               background: linear-gradient(160deg, rgba(255, 255, 255, .22), rgba(255, 255, 255, 0) 40%); }
.cell img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }
.cell img.broken { display: none; }
.cell.missing img { opacity: var(--ghost); filter: grayscale(1); }
.cell.missing { box-shadow: inset 0 0 0 1px var(--pocket-line); }
/* Holo cards: a slow rainbow sheen and a few glints over the picture. */
.cell.holo::before { content: ""; position: absolute; inset: 0; z-index: 1; pointer-events: none; border-radius: inherit;
  background:
    radial-gradient(circle at 30% 40%, rgba(255, 255, 255, .95) 0 .5px, transparent 1.6px),
    radial-gradient(circle at 70% 20%, rgba(255, 255, 255, .85) 0 .5px, transparent 1.4px),
    radial-gradient(circle at 55% 75%, rgba(255, 255, 255, .9) 0 .5px, transparent 1.5px),
    linear-gradient(115deg, transparent 25%, rgba(255, 70, 200, .5) 38%, rgba(80, 230, 255, .5) 50%,
                    rgba(255, 240, 90, .5) 62%, transparent 75%);
  background-size: 23px 29px, 31px 37px, 41px 33px, 300% 300%;
  mix-blend-mode: color-dodge; opacity: .32;
  animation: holo 7s ease-in-out var(--shine, 0s) infinite alternate; }
.cell.holo:hover::before { opacity: .5; }
@keyframes holo {
  0% { background-position: 0 0, 0 0, 0 0, 0% 50%; opacity: .26; }
  50% { opacity: .38; }
  100% { background-position: 6px 4px, -5px 7px, 4px -6px, 100% 50%; opacity: .28; }
}
/* A reverse holo is foil everywhere but the artwork, so its sheen goes round it. */
.cell.reverse::before, dialog#card .big.reverse::before {
  clip-path: polygon(evenodd, 0 0, 100% 0, 100% 100%, 0 100%, 0 0,
                     6% 9%, 94% 9%, 94% 47%, 6% 47%, 6% 9%); }
.cell .label { position: absolute; left: 0; right: 0; bottom: 0; padding: 4px 5px; font-size: 11px;
               line-height: 1.25; color: var(--muted); text-align: center; }
.cell .label b { display: block; color: var(--text); font-weight: 600; font-variant-numeric: tabular-nums; }
.cell .label span { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cell.ordered { box-shadow: inset 0 0 0 2px var(--ord); }
.cell .tag { position: absolute; top: 5px; left: 50%; transform: translateX(-50%); z-index: 1;
             padding: 1px 7px; border-radius: 999px; font-size: 10px; font-weight: 700; letter-spacing: .02em;
             background: var(--ord); color: #fff; white-space: nowrap; }
.cell .variant { position: absolute; left: 4px; bottom: 4px; z-index: 1; padding: 1px 6px;
                 border-radius: 999px; font-size: 10px; font-weight: 600; background: rgba(0, 0, 0, .72);
                 color: #fff; max-width: calc(100% - 44px); white-space: nowrap; overflow: hidden;
                 text-overflow: ellipsis; }
.cell .price { display: none; position: absolute; top: 4px; right: 4px; z-index: 2; padding: 1px 6px;
               border-radius: 999px; font-size: 11px; font-weight: 700; font-variant-numeric: tabular-nums;
               background: rgba(255, 255, 255, .92); color: #1c1c1e; box-shadow: 0 1px 3px rgba(0, 0, 0, .3); }
.book.prices .cell .price { display: block; }
.small .cell .price { font-size: 10px; padding: 0 5px; }
.cell .copies { position: absolute; right: 4px; bottom: 4px; z-index: 1; padding: 1px 6px; border-radius: 999px;
                font-size: 11px; font-weight: 700; background: rgba(0, 0, 0, .72); color: #fff; }
.cell.found { animation: found 1.6s ease-out 2; }
@keyframes found { 0%, 100% { box-shadow: inset 0 0 0 1px var(--pocket-line); }
                   30% { box-shadow: 0 0 0 4px #1a7fd4; } }
.cell.empty { background: transparent; box-shadow: inset 0 0 0 1px var(--pocket-line); opacity: .5; }
.cell.empty::after { display: none; }
/* Small pockets: the label's name goes, the number stays. */
.small .cell .label span { display: none; }

.flap { position: absolute; z-index: 5; pointer-events: none; }
.flap > .face { position: absolute; inset: 0; }
/* The page on the far side of the turn, unmirrored. */
.flap > .back { transform: scaleX(-1); }
.flap > .face > .page { box-shadow: 0 6px 18px rgba(0, 0, 0, .35); }
.flap > .face > .page.blank { background: var(--cover); box-shadow: inset 0 0 0 2px var(--cover-edge); }
.page.blank { background: transparent; }
/* Closed: just the front cover, where page 1 will be. */
.book.closed { background: transparent; box-shadow: none; }
.book.closed .rings, .book.closed .slot.left { visibility: hidden; }
.page.cover { background: var(--cover); box-shadow: inset 0 0 0 2px var(--cover-edge), 6px 8px 24px rgba(0, 0, 0, .35);
              border-radius: 4px 12px 12px 4px; cursor: pointer; }
.page.cover .cell { visibility: hidden; }
.page.cover .front { position: absolute; inset: 0; border-radius: inherit; overflow: hidden;
                     display: flex; flex-direction: column; align-items: center; justify-content: space-between;
                     padding: 7% 8% 6%; }
.page.cover .front::before { content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 6%;
                             background: linear-gradient(90deg, rgba(0, 0, 0, .35), rgba(255, 255, 255, .06) 70%, rgba(0, 0, 0, .2));
                             z-index: 2; }
.page.cover .art { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.page.cover .front::after { content: ""; position: absolute; inset: 0; z-index: 1;
                            background: linear-gradient(180deg, rgba(10, 10, 14, .55), rgba(10, 10, 14, 0) 35%,
                                                        rgba(10, 10, 14, 0) 65%, rgba(10, 10, 14, .7)); }
.page.cover .name { position: relative; z-index: 3; color: #fff; font-weight: 700; font-size: 22px; text-align: center;
                    text-shadow: 0 2px 8px rgba(0, 0, 0, .6); width: 100%; }
.page.cover .logo { display: block; max-width: 86%; max-height: 120px; margin: 0 auto; object-fit: contain;
                    filter: drop-shadow(0 4px 10px rgba(0, 0, 0, .55)); }
.page.cover .hint { position: relative; z-index: 3; color: #fff; font-size: 13px; font-weight: 600;
                    padding: 5px 14px; border-radius: 999px; background: rgba(0, 0, 0, .45);
                    border: 1px solid rgba(255, 255, 255, .25); }
.flap .page.cover .hint { visibility: hidden; }
.page.inside { background: var(--cover); box-shadow: inset 0 0 0 2px var(--cover-edge); border-radius: 12px 4px 4px 12px; }
.book.single .page.inside { border-radius: 4px 12px 12px 4px; }
.page.inside .cell { visibility: hidden; }
.page.inside .info { position: absolute; inset: 0; display: flex; flex-direction: column; justify-content: center;
                     gap: 6px; padding: 8% 10%; color: #e9e9ee; overflow: hidden; }
.page.inside .logo { max-width: 70%; max-height: 70px; object-fit: contain; align-self: flex-start; margin-bottom: 6px;
                     filter: drop-shadow(0 2px 6px rgba(0, 0, 0, .5)); }
.page.inside .title { font-size: 22px; font-weight: 700; letter-spacing: -0.01em; color: #fff; line-height: 1.2; }
.page.inside .sub { font-size: 13px; color: #a9aab3; }
.page.inside .head { display: flex; align-items: center; gap: 14px; margin-bottom: 8px; }
.page.inside .who { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.page.inside .ring { position: relative; flex: none; width: 92px; height: 92px; display: flex;
                     flex-direction: column; align-items: center; justify-content: center; }
.page.inside .ring svg { position: absolute; inset: 0; transform: rotate(-90deg); }
.page.inside .ring circle { fill: none; stroke-width: 9; }
.page.inside .ring .track { stroke: rgba(255, 255, 255, .12); }
.page.inside .ring .fill { stroke: var(--ok); stroke-linecap: round; }
.page.inside .ring.done .fill { stroke: #f2c14e; }
.page.inside .ring b { position: relative; font-size: 24px; line-height: 1; color: #fff; font-variant-numeric: tabular-nums; }
.page.inside .ring b small { font-size: 13px; margin-left: 1px; }
.page.inside .ring span { position: relative; font-size: 10px; color: #a9aab3; margin-top: 3px; }
.small .page.inside .ring, .book.single .page.inside .ring { width: 76px; height: 76px; }
.small .page.inside .ring b, .book.single .page.inside .ring b { font-size: 20px; }
.page.inside .facts { display: grid; grid-template-columns: auto 1fr; gap: 7px 16px; margin: 6px 0 0; font-size: 14px; }
.page.inside dt { color: #a9aab3; }
.page.inside dd { margin: 0; text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; color: #fff; }
.page.inside .small { font-size: 11px; color: #8d8e97; margin-top: 8px; }
.small .page.inside .facts, .book.single .page.inside .facts { font-size: 13px; gap: 5px 12px; }

/* The card's window. */
.cell:not(.empty) { cursor: pointer; }
.cell:focus-visible { outline: 3px solid #1a7fd4; outline-offset: 1px; }
dialog#card { border: 0; padding: 0; border-radius: 18px; background: var(--panel); color: var(--text);
              box-shadow: 0 24px 60px rgba(0, 0, 0, .45); max-width: calc(100vw - 24px);
              width: 900px; max-height: calc(100vh - 24px); overflow: auto; }
dialog#card::backdrop { background: rgba(10, 10, 14, .6); backdrop-filter: blur(3px); }
dialog#card .box { position: relative; display: flex; gap: 24px; padding: 24px; }
dialog#card .close { position: absolute; top: 10px; right: 12px; width: 36px; height: 36px; border-radius: 50%;
                     border: 0; background: transparent; color: var(--muted); font-size: 26px; line-height: 1; cursor: pointer; }
dialog#card .close:hover { background: var(--bg); color: var(--text); }
/* As big as fits the window's height, up to 420px across. */
dialog#card .big { position: relative; flex: none; width: min(420px, calc((100vh - 72px) * 63 / 88));
                   aspect-ratio: 63 / 88; border-radius: 14px;
                   overflow: hidden; background: var(--bg); box-shadow: 0 6px 20px rgba(0, 0, 0, .25); }
dialog#card .big img { width: 100%; height: 100%; object-fit: cover; display: block; }
dialog#card .big.missing img { filter: grayscale(1); opacity: .45; }
dialog#card .big.holo::before { content: ""; position: absolute; inset: 0; z-index: 1; pointer-events: none;
  background:
    radial-gradient(circle at 30% 40%, rgba(255, 255, 255, .95) 0 .6px, transparent 2px),
    radial-gradient(circle at 70% 20%, rgba(255, 255, 255, .85) 0 .6px, transparent 1.8px),
    linear-gradient(115deg, transparent 25%, rgba(255, 70, 200, .5) 38%, rgba(80, 230, 255, .5) 50%,
                    rgba(255, 240, 90, .5) 62%, transparent 75%);
  background-size: 37px 43px, 47px 53px, 300% 300%; mix-blend-mode: color-dodge; opacity: .3;
  animation: holo-big 7s ease-in-out infinite alternate; }
@keyframes holo-big {
  0% { background-position: 0 0, 0 0, 0% 50%; opacity: .26; }
  50% { opacity: .38; }
  100% { background-position: 6px 4px, -5px 7px, 100% 50%; opacity: .28; }
}
dialog#card .about { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; padding-top: 6px; }
dialog#card h2 { margin: 0; padding-right: 36px; font-size: 24px; letter-spacing: -0.01em; line-height: 1.2; }
dialog#card .alt { margin: 0; color: var(--muted); font-size: 15px; }
dialog#card .alt:empty { display: none; }
dialog#card .where { margin: 0; color: var(--muted); font-size: 14px; }
dialog#card .status { align-self: flex-start; margin: 8px 0 6px; padding: 4px 12px; border-radius: 999px;
                      font-weight: 700; font-size: 14px; }
dialog#card .status.own { background: color-mix(in srgb, var(--ok) 18%, transparent); color: var(--ok); }
dialog#card .status.miss { background: var(--bg); color: var(--muted); border: 1px solid var(--line); }
dialog#card .status.ord { background: color-mix(in srgb, var(--ord) 18%, transparent); color: var(--ord); }
dialog#card .prices { display: flex; flex-direction: column; border: 1px solid var(--line); border-radius: 12px;
                      overflow: hidden; }
dialog#card .prices a { display: flex; justify-content: space-between; gap: 12px; padding: 10px 14px; color: inherit;
                        text-decoration: none; border-top: 1px solid var(--line); }
dialog#card .prices a:first-child { border-top: 0; }
dialog#card .prices a:hover { background: var(--bg); }
dialog#card .prices a span { color: var(--muted); }
dialog#card .prices a b { font-variant-numeric: tabular-nums; }
dialog#card .prices a.worn b { color: #d0342c; }
dialog#card .prices a.worn b::before { content: attr(data-worn); margin-right: 6px; padding: 1px 6px;
                                       border-radius: 4px; background: #d0342c; color: #fff; font-size: 12px; }
dialog#card .prices .none { margin: 0; padding: 10px 14px; color: var(--muted); font-size: 14px; }
dialog#card .full { margin-top: 6px; font-size: 14px; color: #1a7fd4; }
dialog#card .step { display: flex; gap: 8px; margin-top: auto; padding-top: 16px; }
dialog#card .step button { flex: 1; height: 40px; border-radius: 10px; border: 1px solid var(--line);
                           background: var(--panel); color: var(--text); font: inherit; cursor: pointer; }
dialog#card .step button:disabled { opacity: .35; cursor: default; }
@media (max-width: 640px) {
  dialog#card .box { flex-direction: column; align-items: center; padding: 18px; gap: 14px; }
  dialog#card .big { width: min(340px, 82vw); }
  dialog#card .about { width: 100%; }
}
.below { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 6px 16px;
         margin: 26px 0 0; color: var(--muted); font-size: 14px; font-variant-numeric: tabular-nums; }
#here { text-align: right; }
.note { color: var(--muted); font-size: 13px; margin: 18px 0 0; max-width: 760px; }
.empty-page { color: var(--muted); padding: 40px 0; }
@media (max-width: 640px) {
  .binder { gap: 0; }
  .binder > button { display: none; }
  .book { padding: 10px 10px 24px 26px; border-radius: 12px; }
  .book.single .rings { left: 13px; }
  .rings span { width: 10px; height: 10px; }
  .page { padding: 6px; gap: 5px; }
  .controls input[type=search] { width: 110px; }
  .sets .tile { width: 112px; }
  .strip > button { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  .flap { transition: none; } .cell.found, .cell.holo::before, dialog#card .big.holo::before { animation: none; }
}
"""

SCRIPT = r"""
(() => {
  const data = JSON.parse(document.getElementById('binder-data').textContent);
  const SUFFIX = data.suffixes, SETS = data.sets;
  if (!SETS.length) return;
  const LAYOUTS = {4: [2, 2], 9: [3, 3], 12: [3, 4]};
  const $ = id => document.getElementById(id);
  const book = $('book'), find = $('find'), secret = $('secret');
  const tiles = Array.from(document.querySelectorAll('#sets .tile'));
  const prevBtn = $('prev'), nextBtn = $('next');
  const store = {
    get(k, d) { try { const v = localStorage.getItem('binder.' + k); return v === null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem('binder.' + k, v); } catch (e) {} },
  };
  const reduceMotion = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const narrow = window.matchMedia ? matchMedia('(max-width: 760px)') : {matches: false};

  // cards is the set's cards in the binder; slots is them a pocket each,
  // with the empty pockets left so a card marked b starts a new page.
  let set = null, cards = [], slots = [], pockets = +store.get('pockets', 9), view = 0, animating = false;
  if (!LAYOUTS[pockets]) pockets = 9;
  secret.checked = store.get('secret', '1') === '1';
  const showPrices = $('showprices');
  showPrices.checked = store.get('prices', '0') === '1';
  book.classList.toggle('prices', showPrices.checked);
  showPrices.addEventListener('change', () => {
    store.set('prices', showPrices.checked ? '1' : '0');
    book.classList.toggle('prices', showPrices.checked);
  });
  document.querySelectorAll('input[name=pockets]').forEach(r => { r.checked = +r.value === pockets; });

  const single = () => narrow.matches;
  const pageCount = () => Math.max(1, Math.ceil(slots.length / pockets));
  // A view is what's on screen: one page, or a spread of two. View -1 is
  // the binder closed, its front cover where page 1 will be. Spread 0 is
  // the inside of the cover (page 0, the set's numbers) and page 1; spread
  // s is pages 2s and 2s + 1. One page at a time, view v is page v.
  const CLOSED = -1;
  const viewCount = () => single() ? pageCount() + 1 : Math.floor(pageCount() / 2) + 1;
  const viewPages = v => v === CLOSED ? (single() ? ['cover'] : [0, 'cover'])
                                      : single() ? [v] : [2 * v, 2 * v + 1];
  const viewOf = page => single() ? page : Math.floor(page / 2);

  function paginate() {
    slots = [];
    for (const c of cards) {
      if (c.b) while (slots.length % pockets) slots.push(null);
      slots.push(c);
    }
  }
  // The first card on screen, to stay with when the layout changes.
  function firstShown() {
    for (const p of viewPages(view))
      for (let i = (p - 1) * pockets; p >= 1 && i < p * pockets; i++) if (slots[i]) return slots[i];
    return null;
  }
  const viewOfCard = c => {
    const i = c ? slots.indexOf(c) : -1;
    return i >= 0 ? viewOf(Math.floor(i / pockets) + 1) : 0;
  };

  function pictures(c) {
    if (!c.i) return [null, null];
    const [s, l] = SUFFIX[c.k || 0];
    return [c.i + s, c.i + l];
  }

  function cell(c) {
    if (!c) {
      const el = document.createElement('div');
      el.className = 'cell empty';
      el.setAttribute('aria-hidden', 'true');
      return el;
    }
    const [small] = pictures(c);
    // Clicked (or Enter), it opens the card's window: see openCard.
    const el = document.createElement('div');
    el.tabIndex = 0;
    el.setAttribute('role', 'button');
    el.card = c;
    const name = c.e && c.e !== c.a ? `${c.e} (${c.a})` : c.a;
    const what = c.v ? ` [${c.v}]` : '';
    const state = c.o ? (c.x ? `owned, ${c.x + 1} copies` : 'owned') : (c.r ? 'missing, on order' : 'missing');
    el.className = 'cell' + (c.o ? ' owned' : ' missing') + (!c.o && c.r ? ' ordered' : '') +
                   (c.o && c.h ? ' holo' : '') + (c.v ? ' reverse' : '');
    // Each holo shimmers out of step with the others.
    if (c.o && c.h) el.style.setProperty('--shine', (-Math.random() * 7).toFixed(2) + 's');
    el.title = `#${c.n} ${name}${what}: ${state}` + (!c.o && c.r && c.r.length ? ` from ${c.r.join(', ')}` : '');
    el.dataset.n = c.n;
    if (small) {
      const img = document.createElement('img');
      img.src = small; img.alt = ''; img.draggable = false;
      img.onerror = () => { img.className = 'broken'; };
      el.appendChild(img);
    }
    if (!c.o) {
      const label = document.createElement('div');
      label.className = 'label';
      label.innerHTML = '<b></b><span></span>';
      label.firstChild.textContent = '#' + c.n;
      label.lastChild.textContent = c.v || c.e || c.a;
      el.appendChild(label);
      if (c.r) {
        const tag = document.createElement('span');
        tag.className = 'tag'; tag.textContent = 'Ordered';
        el.appendChild(tag);
      }
    } else if (c.v) {
      const v = document.createElement('span');
      v.className = 'variant'; v.textContent = c.v;
      el.appendChild(v);
    }
    const price = !c.v && c.d && (PRICES.cards[c.d] || {}).pulse;
    if (price) {
      const p = document.createElement('span');
      p.className = 'price'; p.textContent = CUR + price[0];
      el.appendChild(p);
      el.title += ` · ${CUR}${price[0]} (PulseAPI${/last seen/.test(price[2] || '') ? ', ' + price[2] : ''})`;
    }
    if (c.o && c.x) {
      const n = document.createElement('span');
      n.className = 'copies'; n.textContent = '×' + (c.x + 1);
      el.appendChild(n);
    }
    return el;
  }

  // The front cover: the set's next-to-last card (by number, of those with
  // a picture), usually its special art rare -- the last is often a gold
  // card, and they all look alike -- and the set's logo. Empty pockets
  // underneath keep it the size of a page.
  // A page of hidden empty pockets, so a cover is the size of a page.
  function sheet(className) {
    const el = document.createElement('div');
    el.className = 'page ' + className;
    for (let i = 0; i < pockets; i++) el.appendChild(Object.assign(document.createElement('div'),
                                                                   {className: 'cell empty'}));
    return el;
  }

  function cover() {
    const el = sheet('cover');
    const front = document.createElement('div');
    front.className = 'front';
    // Numbered cards only: some sets end with lettered ones (M6a's energies).
    const numbered = set.cards.filter(c => c.i && /^\d+$/.test(c.n));
    const pictured = numbered.length ? numbered : set.cards.filter(c => c.i);
    const top = pictured[Math.max(0, pictured.length - 2)];
    if (top) {
      const art = document.createElement('img');
      art.className = 'art'; art.alt = ''; art.draggable = false; art.src = pictures(top)[1];
      art.onerror = () => { art.remove(); };
      front.appendChild(art);
    }
    const name = document.createElement('div');
    name.className = 'name';
    if (set.logo) {
      const logo = document.createElement('img');
      logo.className = 'logo'; logo.alt = set.name; logo.draggable = false; logo.src = set.logo;
      logo.onerror = () => { logo.replaceWith(document.createTextNode(set.name)); };
      name.appendChild(logo);
    } else name.textContent = set.name;
    const hint = document.createElement('div');
    hint.className = 'hint'; hint.textContent = 'Open ›';
    front.append(name, hint);
    el.appendChild(front);
    return el;
  }

  // The inside of the front cover: the set's numbers.
  const PRICES = JSON.parse(document.getElementById('card-prices').textContent);
  const CUR = {GBP: '£', EUR: '€', USD: '$'}[PRICES.currency] || (PRICES.currency ? PRICES.currency + ' ' : '£');
  const money = v => CUR + v.toLocaleString('en-GB', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const DATE = new Intl.DateTimeFormat('en-GB', {day: 'numeric', month: 'long', year: 'numeric'});

  function insideCover() {
    const el = sheet('inside');
    const info = document.createElement('div');
    info.className = 'info';
    const add = (tag, cls, text, parent = info) => {
      const x = document.createElement(tag);
      if (cls) x.className = cls;
      if (text !== undefined) x.textContent = text;
      parent.appendChild(x);
      return x;
    };
    if (set.logo) {
      const logo = add('img', 'logo');
      logo.src = set.logo; logo.alt = ''; logo.draggable = false;
      logo.onerror = () => logo.remove();
    }
    // The name and details, with the completion ring beside them.
    const head = add('div', 'head'), who = add('div', 'who', undefined, head);
    add('div', 'title', set.name, who);
    const when = set.released && !isNaN(new Date(set.released)) ? DATE.format(new Date(set.released)) : '';
    add('div', 'sub', [set.code, {JP: 'Japanese', EN: 'English', CN: 'Chinese', KR: 'Korean'}[set.lang] || set.lang,
                       set.series].filter(Boolean).join(' · '), who);
    if (when) add('div', 'sub', 'Released ' + when, who);

    const variants = cards.some(c => c.v);
    const owned = cards.filter(c => c.o).length, missing = cards.filter(c => !c.o);
    const ordered = missing.filter(c => c.r).length;
    const secretN = set.cards.filter(c => c.s).length, all = set.cards.length;
    const spares = cards.reduce((n, c) => n + (c.o && c.x ? c.x : 0), 0);
    // Cost to finish: PulseAPI's price for each missing card not on order,
    // once a card (reverse holos aren't priced: Pulse's price is the normal print's).
    const seen = new Set();
    let cost = 0, priced = 0, toBuy = 0;
    for (const c of missing) {
      if (c.r || c.v || !c.d || seen.has(c.d)) continue;
      seen.add(c.d); toBuy++;
      const p = (PRICES.cards[c.d] || {}).pulse;
      if (p) { cost += +p[0]; priced++; }
    }
    // What the owned cards are worth, once a card at its normal print's price.
    const ownedSeen = new Set();
    let worth = 0, worthN = 0;
    for (const c of cards) {
      if (!c.o || c.v || !c.d || ownedSeen.has(c.d)) continue;
      ownedSeen.add(c.d);
      const p = (PRICES.cards[c.d] || {}).pulse;
      if (p) { worth += +p[0]; worthN++; }
    }
    const ownedIds = ownedSeen.size;
    const pct = cards.length ? 100 * owned / cards.length : 0;
    // A ring filled as far as the set is complete, the percentage inside.
    const R = 40, LEN = 2 * Math.PI * R;
    const ring = add('div', 'ring', undefined, head);
    ring.setAttribute('role', 'img');
    ring.setAttribute('aria-label', `${Math.floor(pct)}% complete`);
    ring.innerHTML = `<svg viewBox="0 0 100 100" aria-hidden="true">
      <circle cx="50" cy="50" r="${R}" class="track"/>
      <circle cx="50" cy="50" r="${R}" class="fill" stroke-dasharray="${(LEN * pct / 100).toFixed(2)} ${LEN.toFixed(2)}"/>
      </svg><b>${Math.floor(pct)}<small>%</small></b><span>complete</span>`;
    ring.classList.toggle('done', owned === cards.length);
    const rows = [
      [variants ? 'Pockets' : 'Cards', variants ? `${cards.length} (every print)` :
        secretN && secret.checked ? `${all} (${all - secretN} + ${secretN} secret)` : String(cards.length)],
      ['Owned', `${owned} of ${cards.length}`],
      ['Missing', String(missing.length)],
      ...(ordered ? [['On order', String(ordered)]] : []),
      ...(spares ? [['Spare copies', String(spares)]] : []),
      ['Pages', `${pageCount()} (${pockets}-pocket)`],
      ...(worthN ? [['Owned worth', `~${money(worth)}` + (worthN < ownedIds ? ` (${worthN} of ${ownedIds} priced)` : '')]] : []),
      ...(toBuy ? [['To complete', priced ? `~${money(cost)}` + (priced < toBuy ? ` (${priced} of ${toBuy} priced)` : '')
                                         : 'not priced yet']] : []),
    ];
    const dl = add('dl', 'facts');
    for (const [k, v] of rows) {
      dl.appendChild(document.createElement('dt')).textContent = k;
      dl.appendChild(document.createElement('dd')).textContent = v;
    }
    if (toBuy && priced)
      add('div', 'small', 'PulseAPI UK market prices' + (PRICES.asof ? ', ' + PRICES.asof : '') +
          (ordered ? '; cards on order left out' : '') + (variants ? '; reverse holos not priced' : ''));
    el.appendChild(info);
    return el;
  }

  function page(p) {
    if (p === 'cover') return cover();
    if (p === 0) return insideCover();
    const el = document.createElement('div');
    if (p < 1 || p > pageCount()) {
      el.className = 'page blank';
      return el;
    }
    el.className = 'page';
    for (let i = (p - 1) * pockets; i < p * pockets; i++) el.appendChild(cell(slots[i]));
    const num = document.createElement('span');
    num.className = 'num'; num.textContent = 'Page ' + p;
    el.appendChild(num);
    return el;
  }

  function slotEls() { return Array.from(book.querySelectorAll('.slot')); }

  function layout() {
    const [cols, rows] = LAYOUTS[pockets];
    book.style.setProperty('--cols', cols);
    book.style.setProperty('--rows', rows);
    book.classList.toggle('single', single());
    book.classList.toggle('closed', view === CLOSED);
    book.classList.toggle('small', pockets > 4 && (single() || pockets > 9));
    book.querySelectorAll('.slot').forEach(s => s.remove());
    const pages = viewPages(view);
    for (const p of pages) {
      const s = document.createElement('div');
      s.className = pages.length > 1 && p === pages[0] ? 'slot left' : 'slot';
      s.appendChild(page(p));
      book.appendChild(s);
    }
  }

  function setSlot(s, p) { s.replaceChildren(page(p)); }

  function preload(v) {
    if (v < 0 || v >= viewCount()) return;
    for (const p of viewPages(v))
      for (let i = (p - 1) * pockets; i < p * pockets; i++) {
        const c = slots[i];
        if (c && c.i) (new Image()).src = pictures(c)[0];
      }
  }

  function update() {
    const pages = viewPages(view).filter(p => p >= 1 && p <= pageCount());
    const onScreen = pages.flatMap(p => slots.slice((p - 1) * pockets, p * pockets)).filter(Boolean);
    prevBtn.disabled = view <= CLOSED;
    nextBtn.disabled = view >= viewCount() - 1;
    prevBtn.setAttribute('aria-label', view === 0 ? 'Close the binder' : 'Previous page');
    nextBtn.setAttribute('aria-label', view === CLOSED ? 'Open the binder' : 'Next page');
    $('where').textContent = view === CLOSED ? `Closed · ${pageCount()} pages` : pages.length
      ? `Page${pages.length > 1 ? 's' : ''} ${pages.join('–')} of ${pageCount()}` : '';
    const got = onScreen.filter(c => c.o).length;
    $('here').textContent = onScreen.length ? `${got} of ${onScreen.length} here owned` : '';
    if (location.hash.slice(1) !== encodeURIComponent(set.key))
      history.replaceState(null, '', '#' + encodeURIComponent(set.key));
    preload(view + 1); preload(view - 1);
  }



  // The line of sets: its arrows, and bringing the chosen set into view.
  const strip = $('sets'), setsLeft = $('setsleft'), setsRight = $('setsright');
  const scrollSets = (left, smooth) => strip.scrollTo({left, behavior: smooth && !reduceMotion ? 'smooth' : 'auto'});
  function stripArrows() {
    setsLeft.hidden = strip.scrollLeft < 4;
    setsRight.hidden = strip.scrollLeft + strip.clientWidth > strip.scrollWidth - 4;
  }
  function showTile(tile, smooth) {
    if (!tile) return;
    const box = strip.getBoundingClientRect(), t = tile.getBoundingClientRect();
    if (t.left < box.left + 30 || t.right > box.right - 30)
      scrollSets(strip.scrollLeft + t.left - box.left - (box.width - t.width) / 2, smooth);
  }
  strip.addEventListener('scroll', stripArrows, {passive: true});
  window.addEventListener('resize', stripArrows);
  setsLeft.addEventListener('click', () => scrollSets(strip.scrollLeft - strip.clientWidth * .8, true));
  setsRight.addEventListener('click', () => scrollSets(strip.scrollLeft + strip.clientWidth * .8, true));
  stripArrows();

  function choose(key, keepPage) {
    const was = set && firstShown();
    set = SETS.find(s => s.key === key) || SETS[0];
    tiles.forEach(t => t.setAttribute('aria-pressed', t.dataset.key === set.key));
    showTile(tiles.find(t => t.dataset.key === set.key), !!was);
    store.set('set', set.key);
    cards = secret.checked ? set.cards : set.cards.filter(c => !c.s);
    secret.closest('label').hidden = !set.cards.some(c => c.s);
    paginate();
    view = keepPage && view !== CLOSED ? Math.min(viewOfCard(was), viewCount() - 1) : CLOSED;
    layout(); update();
  }

  function flip(dir) {
    const to = view + dir;
    if (animating || to < CLOSED || to >= viewCount()) return;
    const from = viewPages(view), dest = viewPages(to);
    if (reduceMotion) { view = to; layout(); update(); return; }
    animating = true;
    const ss = slotEls(), bookBox = book.getBoundingClientRect();
    // Spread, forward: the right page turns over onto the left. Back: the
    // left page turns onto the right. One page: it turns away to the left
    // about the rings, and back is that in reverse: the page before swings in
    // from the left, over the one showing.
    const turning = single() ? ss[0] : dir > 0 ? ss[1] : ss[0];
    const box = turning.getBoundingClientRect();
    const flap = document.createElement('div');
    flap.className = 'flap';
    Object.assign(flap.style, {left: (box.left - bookBox.left) + 'px', top: (box.top - bookBox.top) + 'px',
                               width: box.width + 'px', height: box.height + 'px'});
    // Spreads turn about the middle of the spine between the pages, so the
    // page lands exactly on the one it covers, not the width of the spine short.
    const spine = single() ? 0 : ss[1].getBoundingClientRect().left - ss[0].getBoundingClientRect().right;
    // The turning page shows `front` until it's edge on, then `back`
    // which lands in `slot`.
    let front, back, slot = null, angle, start = 0;
    if (single() && dir < 0) {
      flap.style.transformOrigin = 'left center';
      front = page(-1);
      back = page(dest[0]);
      slot = ss[0];
      start = -180; angle = 0;
    } else if (single()) {
      flap.style.transformOrigin = 'left center';
      front = page(from[0]);
      back = page(-1);
      setSlot(ss[0], dest[0]);
      angle = -180;
    } else if (dir > 0) {
      flap.style.transformOrigin = `${-spine / 2}px 50%`;
      front = page(from[1]);
      back = page(dest[0]);
      setSlot(ss[1], dest[1]);
      slot = ss[0];
      angle = -180;
    } else {
      flap.style.transformOrigin = `${box.width + spine / 2}px 50%`;
      front = page(from[0]);
      back = page(dest[1]);
      setSlot(ss[0], dest[0]);
      slot = ss[1];
      angle = 180;
    }
    const face = document.createElement('div');
    // Past edge on, the flap is mirrored, so what it shows is mirrored back.
    face.className = start ? 'face back' : 'face';
    if (start) flap.style.transform = `rotateY(${start}deg)`;
    face.appendChild(front);
    flap.appendChild(face);
    book.appendChild(flap);
    view = to;

    // Two halves, so no browser has to hide a back face: to edge on, swap
    // the page over, then the rest of the way.
    let stage = 0, timer = null;
    const half = (deg, ease) => {
      flap.style.transition = `transform .3s ${ease}`;
      flap.style.transform = `rotateY(${deg}deg)`;
      clearTimeout(timer);
      timer = setTimeout(next, 450);  // in case transitionend never comes (tab hidden)
    };
    const next = () => {
      stage++;
      if (stage === 1) {
        face.className = start ? 'face' : 'face back';
        face.replaceChildren(back);
        half(angle, 'ease-out');
      } else if (stage === 2) {
        clearTimeout(timer);
        // The page that turned over stays: its pictures are already drawn.
        if (slot) slot.replaceChildren(back);
        flap.remove(); animating = false;
        book.classList.toggle('closed', view === CLOSED);
        update();
      }
    };
    flap.addEventListener('transitionend', e => { if (e.target === flap && e.propertyName === 'transform') next(); });
    requestAnimationFrame(() => requestAnimationFrame(() => half((start + angle) / 2, 'ease-in')));
  }


  // A card's window: its big picture, names, where it is, whether it's
  // owned, missing or on order, and its prices.
  const dialog = $('card');
  let shown = null;
  const STATUS_LANG = {JP: 'Japanese', EN: 'English', CN: 'Chinese', KR: 'Korean'};

  function openCard(c) {
    shown = c;
    const [small, large] = pictures(c);
    const pic = dialog.querySelector('.big');
    pic.className = 'big' + (c.o && c.h ? ' holo' : '') + (c.v ? ' reverse' : '') + (c.o ? '' : ' missing');
    const img = pic.querySelector('img');
    img.onerror = () => { img.hidden = true; };
    img.hidden = !large;
    if (large) { img.src = small; const full = new Image(); full.onload = () => { if (shown === c) img.src = large; }; full.src = large; }
    dialog.querySelector('.full').hidden = !large;
    if (large) dialog.querySelector('.full').href = large;
    const en = c.e && c.e !== c.a ? c.e : null;
    dialog.querySelector('h2').textContent = en || c.a;
    dialog.querySelector('.alt').textContent = en ? c.a : '';
    dialog.querySelector('.where').textContent = [`#${c.n}`, c.v, `${set.name.replace(' (with variants)', '')} (${set.code})`,
                                                  STATUS_LANG[set.lang] || set.lang].filter(Boolean).join(' · ');
    const status = dialog.querySelector('.status');
    status.className = 'status ' + (c.o ? 'own' : c.r ? 'ord' : 'miss');
    status.textContent = c.o ? (c.x ? `Owned · ${c.x + 1} copies (${c.x} spare)` : 'Owned')
      : c.r ? 'On order' + (c.r.length ? ' from ' + c.r.join(', ') : '') : 'Missing';
    const list = dialog.querySelector('.prices');
    list.replaceChildren();
    const p = (!c.v && c.d && PRICES.cards[c.d]) || {};
    for (const [key, label] of [['pulse', 'PulseAPI UK market'], ['cm', 'Cardmarket trend'], ['low', 'Cheapest listing']]) {
      if (!p[key]) continue;
      const [price, url, hover] = p[key];
      const row = document.createElement('a');
      row.href = url; row.target = '_blank'; row.rel = 'noopener';
      row.title = hover || '';
      row.innerHTML = '<span></span><b></b>';
      row.firstChild.textContent = label + (/last seen/.test(hover || '') ? ' (last seen)' : '');
      row.lastChild.textContent = CUR + price;
      const worn = key === 'low' && / · (LP|MP|HP|DMG)( · |$)/.exec(hover || '');
      if (worn) { row.className = 'worn'; row.lastChild.dataset.worn = worn[1]; }
      list.appendChild(row);
    }
    if (!list.childElementCount) {
      const none = document.createElement('p');
      none.className = 'none';
      none.textContent = c.v ? 'Reverse holos aren\'t priced: PulseAPI\'s price is the normal print\'s.' : 'No price yet.';
      list.appendChild(none);
    }
    const i = slots.indexOf(c);
    dialog.querySelector('.prev').disabled = !slots.slice(0, i).some(Boolean);
    dialog.querySelector('.next').disabled = !slots.slice(i + 1).some(Boolean);
    if (!dialog.open) dialog.showModal();
  }

  function stepCard(dir) {
    let i = slots.indexOf(shown);
    do i += dir; while (i >= 0 && i < slots.length && !slots[i]);
    if (i >= 0 && i < slots.length) openCard(slots[i]);
  }

  dialog.querySelector('.close').addEventListener('click', () => dialog.close());
  dialog.querySelector('.prev').addEventListener('click', () => stepCard(-1));
  dialog.querySelector('.next').addEventListener('click', () => stepCard(1));
  const settings = $('settings');
  $('gear').addEventListener('click', () => settings.showModal());
  settings.querySelector('.close').addEventListener('click', () => settings.close());
  settings.addEventListener('click', e => { if (e.target === settings) settings.close(); });
  // A click on the backdrop (the dialog itself, outside its box) closes it.
  dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
  dialog.addEventListener('close', () => {
    // Back to the page the last card shown is on.
    if (shown && view !== CLOSED) {
      const v = viewOfCard(shown);
      if (v !== view) { view = v; layout(); update(); }
    }
  });

  function goTo(number) {
    const want = number.trim().replace(/^#/, '').toUpperCase().replace(/\d+/g, d => String(+d));
    if (!want) return;
    const norm = n => n.toUpperCase().replace(/\d+/g, d => String(+d));
    let i = slots.findIndex(c => c && norm(c.n) === want);
    if (i < 0) {
      const lower = want.toLowerCase();
      i = slots.findIndex(c => c && ((c.e || '').toLowerCase().includes(lower) || c.a.toLowerCase().includes(lower)));
    }
    find.classList.toggle('nope', i < 0);
    if (i < 0) return;
    view = viewOf(Math.floor(i / pockets) + 1);
    layout(); update();
    const el = book.querySelector(`.cell[data-n="${CSS.escape(slots[i].n)}"]`);
    if (el) { el.classList.remove('found'); void el.offsetWidth; el.classList.add('found'); }
  }

  tiles.forEach(t => t.addEventListener('click', () => { if (t.dataset.key !== set.key) choose(t.dataset.key); }));
  secret.addEventListener('change', () => { store.set('secret', secret.checked ? '1' : '0'); choose(set.key, true); });
  document.querySelectorAll('input[name=pockets]').forEach(r => r.addEventListener('change', () => {
    const was = firstShown();
    pockets = +r.value; store.set('pockets', pockets);
    paginate();
    if (view !== CLOSED) view = viewOfCard(was);
    layout(); update();
  }));
  find.addEventListener('keydown', e => { if (e.key === 'Enter') goTo(find.value); });
  find.addEventListener('search', () => goTo(find.value));
  prevBtn.addEventListener('click', () => flip(-1));
  nextBtn.addEventListener('click', () => flip(1));
  document.addEventListener('keydown', e => {
    const t = e.target;
    if (settings.open) return;
    if (dialog.open) {  // ← → step through the cards instead of turning pages
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); stepCard(e.key === 'ArrowRight' ? 1 : -1); }
      return;
    }
    if ((t.closest && t.closest('input, select, textarea')) || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'ArrowRight') { e.preventDefault(); flip(1); }
    if (e.key === 'ArrowLeft') { e.preventDefault(); flip(-1); }
  });
  let startX = null;
  book.addEventListener('pointerdown', e => { startX = e.clientX; });
  let swiped = false;
  book.addEventListener('pointerup', e => {
    if (startX === null) return;
    const dx = e.clientX - startX;
    startX = null;
    swiped = Math.abs(dx) >= 40;
    if (swiped) flip(dx < 0 ? 1 : -1);
  });
  book.addEventListener('click', e => {
    const was = swiped;
    swiped = false;
    if (animating || was) { e.preventDefault(); return; }
    if (view === CLOSED && e.target.closest('.cover')) { flip(1); return; }
    const el = e.target.closest('.cell');
    if (el && el.card && !el.closest('.flap')) openCard(el.card);
  });
  book.addEventListener('keydown', e => {
    const el = e.target.closest && e.target.closest('.cell');
    if (el && el.card && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openCard(el.card); }
  });
  const relayout = () => {
    if (view !== CLOSED) view = viewOfCard(firstShown());
    layout(); update();
  };
  if (narrow.addEventListener) narrow.addEventListener('change', relayout);
  window.addEventListener('hashchange', () => {
    const key = decodeURIComponent(location.hash.slice(1));
    if (key && key !== set.key) choose(key);
  });

  const fromHash = decodeURIComponent(location.hash.slice(1));
  choose(SETS.some(s => s.key === fromHash) ? fromHash : store.get('set', SETS[0].key));
})();
"""


def _tiles(sets):
    """The set picker: a tile per binder with the set's logo, code and how
    much of it is owned, all in one line, by series -- the series with the newest
    set first, and within each the newest set first, a set's "with
    variants" binder after its plain one."""
    e = html.escape
    groups = {}
    for s in sets:
        groups.setdefault(s["series"] or "Other", []).append(s)
    newest = lambda ss: max(s["released"] or "" for s in ss)  # noqa: E731
    out = []
    for series, members in sorted(groups.items(), key=lambda g: newest(g[1]), reverse=True):
        members.sort(key=lambda s: (s["released"] or "", s["code"]), reverse=True)
        tiles = []
        for s in members:
            owned, total = sum(1 for c in s["cards"] if c.get("o")), len(s["cards"])
            pct = 100 * owned / total if total else 0
            logo = (f'<img src="{e(s["logo"])}" alt="" '
                    f'onerror="this.replaceWith(Object.assign(document.createElement(\'b\'),'
                    f'{{textContent: this.dataset.code}}))" data-code="{e(s["code"])}">'
                    if s.get("logo") else f'<b>{e(s["code"])}</b>')
            variants = s["key"].endswith("-variants")
            extra = '<span class="var">Variants</span>' if variants else ""
            # The plain name: the badge says it's the variants binder.
            name = s["name"].removesuffix(" (with variants)") if variants else s["name"]
            tiles.append(
                f'<button type="button" class="tile" data-key="{e(s["key"])}" aria-pressed="false" '
                f'title="{e(s["name"])} · {e(s["code"])} · {e(s["lang"])}: {owned}/{total} owned">'
                f'<span class="logo">{logo}</span>{extra}<span class="sname">{e(name)}</span>'
                f'<span class="meta">{e(s["code"])} · {owned}/{total}</span>'
                f'<span class="bar"><i style="width: {pct:.1f}%"></i></span></button>')
        out.append(f'<div class="series"><h2>{e(series)}</h2><div class="row">{"".join(tiles)}</div></div>')
    return "".join(out)


GEAR = ('<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="6.5"/>'
        '<circle cx="12" cy="12" r="2.5"/><path d="M12 5.500V2.500M12 21.500v-3M5.500 12h-3M21.500 12h-3'
        'M7.400 7.400 5.300 5.300M18.700 18.700l-2.100-2.100M7.400 16.600l-2.100 2.100M18.700 5.300l-2.100 2.100"/></svg>')


def _pocket_icon(cols, rows):
    """A page of cols x rows pockets, as an icon."""
    w, h = (20 - 2 * (cols - 1)) / cols, (24 - 2 * (rows - 1)) / rows
    return ('<svg viewBox="0 0 20 24" aria-hidden="true">' + "".join(
        f'<rect x="{x * (w + 2):.2f}" y="{y * (h + 2):.2f}" width="{w:.2f}" height="{h:.2f}" rx="1"/>'
        for y in range(rows) for x in range(cols)) + "</svg>")


def write_binder_html(sets, path, prices=None):
    """Write the binder page for `sets` (missing_cards.binder_data's list),
    with `prices` (card_prices.read_card_prices) for the inside covers' cost
    to complete; price_search.py swaps in fresh ones after its search.
    Returns how many sets it has."""
    e = html.escape
    blob = json.dumps({"suffixes": PICTURE_SUFFIXES, "sets": sets}, ensure_ascii=False,
                      separators=(",", ":")).replace("</", "<\\/")
    pockets = "".join(
        f'<label title="{n} pockets a page"><input type="radio" name="pockets" value="{n}" '
        f'aria-label="{n} pockets a page"><span>{_pocket_icon(cols, rows)}</span></label>'
        for n, cols, rows in ((4, 2, 2), (9, 3, 3), (12, 3, 4)))
    body = (
        # The set's numbers are on its binder's inside cover.
        '<h1 class="vh">Binders</h1>'
        '<div class="strip"><button type="button" id="setsleft" aria-label="Earlier in the list" hidden>‹</button>'
        f'<nav class="sets" id="sets" aria-label="Sets">{_tiles(sets)}</nav>'
        '<button type="button" id="setsright" aria-label="More sets" hidden>›</button></div>'
        '<div class="binder" id="binder">'
        '<button type="button" id="prev" aria-label="Previous page">‹</button>'
        '<div class="book" id="book"><div class="rings" aria-hidden="true">'
        + "<span></span>" * 6 +
        '</div></div>'
        '<button type="button" id="next" aria-label="Next page">›</button></div>'
        '<div class="below"><span id="where"></span>'
        '<div class="controls">'
        '<input type="search" id="find" placeholder="Go to #" aria-label="Go to a card number or name">'
        f'<button type="button" id="gear" aria-label="Settings" title="Settings">{GEAR}</button></div>'
        '<span id="here"></span></div>'
        '<dialog id="settings" aria-labelledby="settingstitle"><div class="box">'
        '<div class="top"><h2 id="settingstitle">Settings</h2>'
        '<button type="button" class="close" aria-label="Close">×</button></div>'
        '<div class="opt"><span>Pockets a page</span>'
        f'<div class="pockets" role="radiogroup" aria-label="Pockets a page">{pockets}</div></div>'
        '<label class="opt switch"><span>Secret rares</span><input type="checkbox" id="secret"><i></i></label>'
        '<label class="opt switch"><span>Prices</span><input type="checkbox" id="showprices"><i></i></label>'
        '</div></dialog>'
        '<dialog id="card" aria-label="Card"><div class="box">'
        '<button type="button" class="close" aria-label="Close">×</button>'
        '<div class="big"><img alt=""></div>'
        '<div class="about"><h2></h2><p class="alt"></p><p class="where"></p>'
        '<p class="status"></p><div class="prices"></div>'
        '<a class="full" target="_blank" rel="noopener">Open the full-size picture</a>'
        '<div class="step"><button type="button" class="prev">‹ Previous</button>'
        '<button type="button" class="next">Next ›</button></div></div></div></dialog>'
        '<p class="note">Cards go in set order, a pocket each, starting on the right-hand page as '
        'a binder does when its cover opens. Secret rares are the cards numbered past the set\'s '
        'printed count. Click a card for its big picture, prices and whether it\'s owned or on order; turn pages with the arrows, the '
        '← → keys or a swipe.</p>'
        if sets else '<h1>Binders</h1><p class="empty-page">No sets yet.</p>')
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{e(site_nav.page_title("Binders"))}</title>'
        f'<style>{STYLE}{site_nav.NAV_CSS}</style></head>'
        f'<body>{site_nav.nav_html(PAGE_NAME)}<main>{body}'
        f'<p class="note">Updated {datetime.datetime.now():%d %b %Y, %H:%M}.</p></main>'
        f'<script type="application/json" id="binder-data">{blob}</script>'
        f'{prices_block(prices or {"cards": {}})}'
        f'<script>{SCRIPT}</script></body></html>')
    ensure_parent(path)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(page)
    os.replace(tmp, path)
    return len(sets)
