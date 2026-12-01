"""Add simplified-Chinese glyphs to the game's embedded dynamic fonts."""
from copy import deepcopy
from io import BytesIO
import unicodedata

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from fontTools.varLib.instancer import instantiateVariableFont

from survey_assets import PROJECT


REFERENCE_FONT = PROJECT.parents[1] / "Tools" / "Fonts" / "NotoSC" / "NotoSansSC-variable.ttf"
FONT_ASSETS = {
    "resources.assets", "sharedassets0.assets", "sharedassets1.assets",
    "sharedassets6.assets", "sharedassets16.assets", "sharedassets49.assets",
}


def required_characters(texts):
    return {
        ord(char) for text in texts for char in text
        if ord(char) >= 0x3000 and unicodedata.category(char)[0] in "PLN"
    }


def reference_subset(codes, weight, units_per_em):
    font = TTFont(REFERENCE_FONT)
    selector = subset.Subsetter()
    selector.populate(unicodes=codes)
    selector.subset(font)
    instantiateVariableFont(font, {"wght": weight}, inplace=True)
    if font["head"].unitsPerEm != units_per_em:
        scale_upem(font, units_per_em)
    return font


def add_glyphs(base, extra):
    original_cmap = dict(base.getBestCmap())
    additions = {
        code: name for code, name in extra.getBestCmap().items()
        if code not in original_cmap
    }
    names = {name: f"Han.{name}" for name in extra.getGlyphOrder() if name != ".notdef"}
    names[".notdef"] = ".notdef"
    glyf = base["glyf"]
    for name in extra.getGlyphOrder():
        if name == ".notdef":
            continue
        new_name = names[name]
        glyph = deepcopy(extra["glyf"][name])
        if glyph.isComposite():
            for component in glyph.components:
                component.glyphName = names[component.glyphName]
        glyph.removeHinting()
        glyf[new_name] = glyph
        base["hmtx"].metrics[new_name] = extra["hmtx"].metrics[name]
    cmap = base["cmap"]
    if any(code > 0xFFFF for code in additions) and not any(
        table.isUnicode() and table.format == 12 for table in cmap.tables
    ):
        table = CmapSubtable.newSubtable(12)
        table.platformID, table.platEncID, table.language = 3, 10, 0
        table.cmap = original_cmap.copy()
        cmap.tables.append(table)
    for table in cmap.tables:
        if table.isUnicode() and table.format in (4, 12):
            table.cmap.update({
                code: names[name] for code, name in additions.items()
                if code <= 0xFFFF or table.format == 12
            })
    return original_cmap


def updated_font(tree, codes):
    name = tree["m_Name"]
    embedded = TTFont(BytesIO(bytes(tree["m_FontData"])))
    missing = codes - set(embedded.getBestCmap())
    if not missing:
        return False
    weight = 700 if "bold" in name.casefold() else 300 if "light" in name.casefold() else 400
    units_per_em = embedded["head"].unitsPerEm
    original_cmap = {}
    if "glyf" in embedded:
        extra = reference_subset(missing, weight, units_per_em)
        original_cmap = add_glyphs(embedded, extra)
    else:
        # The Hack font uses CFF outlines. Use a static font including its
        # printable Latin characters and the project's Chinese glyphs.
        embedded = reference_subset(codes | set(range(32, 127)), weight, units_per_em)
        tree["m_FontNames"] = ["Noto Sans SC"]
    output = BytesIO()
    embedded.save(output)
    reloaded = TTFont(BytesIO(output.getvalue())).getBestCmap()
    if not codes <= set(reloaded) or any(reloaded.get(code) != name for code, name in original_cmap.items()):
        raise ValueError(f"Font coverage mismatch for {name}")
    tree["m_FontData"] = list(output.getvalue())
    return True


def font_changes(asset, name, codes):
    changes = {}
    if name not in FONT_ASSETS or not codes:
        return changes
    for obj in asset.objects.values():
        if obj.type.name != "Font":
            continue
        tree = obj.read_typetree()
        if not tree["m_FontData"] or tree["m_CharacterRects"]:
            continue
        if obj.save_typetree(tree) != obj.get_raw_data():
            raise ValueError(f"Font serialization mismatch for {name}#{obj.path_id}")
        if updated_font(tree, codes):
            changes[obj.path_id] = obj.save_typetree(tree)
    return changes
