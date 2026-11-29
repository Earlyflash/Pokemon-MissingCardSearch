"""Imports pokemon-binder-cover-tool's binder_cover.py, vendored as a git
submodule under vendor/pokemon-binder-cover-tool, for the modules that
reuse it (missing_cards.py's TCGdex lookups, rarity.py's rarity codes).

binder_cover imports Pillow at load time for its drawing code, which
nothing here uses, so when Pillow isn't installed empty stand-in modules
take its place: Pillow isn't a required install just to satisfy that
import. Raises ImportError if the submodule hasn't been checked out.
"""
import os
import sys
import types

BINDER_TOOL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor",
                               "pokemon-binder-cover-tool")

if not os.path.isfile(os.path.join(BINDER_TOOL_DIR, "binder_cover.py")):
    raise ImportError("vendor/pokemon-binder-cover-tool is empty -- run "
                      "`git submodule update --init` first.")
if BINDER_TOOL_DIR not in sys.path:
    sys.path.insert(0, BINDER_TOOL_DIR)
try:
    import PIL  # noqa: F401
except ImportError:
    _pil = types.ModuleType("PIL")
    for _sub in ("Image", "ImageDraw", "ImageFont", "ImageFilter"):
        setattr(_pil, _sub, types.ModuleType(f"PIL.{_sub}"))
        sys.modules[f"PIL.{_sub}"] = getattr(_pil, _sub)
    sys.modules["PIL"] = _pil
import binder_cover  # noqa: E402,F401  (path set up just above)
