import copy
import io
import json
from zipfile import ZipFile

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

MOVING_RULES = ["ss03", "ss07", "ss08", "ss09", "ss10", "ss11"]


def get_freeze_config_str(config):
    result = ""
    for k, v in sorted(config.items()):
        if v == "1":
            result += f"+{k};"
        if (v == "0" and k == "calt") or v == "-1":
            result += f"-{k};"
    return result


def get_frozen_glyph(font, old_key, new_key):
    glyph = font["glyf"][new_key]
    if not glyph.isComposite() or all(
        component.glyphName != old_key for component in glyph.components
    ):
        return glyph
    # Copying a composite that references the glyph it replaces (z.cv10 -> z)
    # would make that glyph reference itself, so decompose it first.
    glyph_set = font.getGlyphSet()
    recording_pen = DecomposingRecordingPen(glyph_set)
    glyph_set[new_key].draw(recording_pen)
    tt_pen = TTGlyphPen(None)
    recording_pen.replay(tt_pen)
    return tt_pen.glyph()


def copy_cff_charstring(top_dict, old_key, new_key):
    charstrings = top_dict.CharStrings
    charstring, fd_index = charstrings.getItemAndSelector(new_key)
    copied = copy.copy(charstring)
    copied.program = list(charstring.program)
    if fd_index is not None:
        if charstrings.charStringsAreIndexed:
            top_dict.FDSelect[charstrings.charStrings[old_key]] = fd_index
        else:
            copied.fdSelectIndex = fd_index
            if hasattr(top_dict, "FDSelect") and len(top_dict.FDSelect) > 0:
                top_dict.FDSelect[top_dict.charset.index(old_key)] = fd_index
    charstrings[old_key] = copied


def freeze_feature(font, moving_rules, config):
    feature_list = font["GSUB"].table.FeatureList
    feature_record = feature_list.FeatureRecord
    feature_dict = {
        feature.FeatureTag: (i, feature.Feature)
        for i, feature in enumerate(feature_record)
        if feature.FeatureTag != "calt"
    }

    calt_features = [
        feature.Feature for feature in feature_record if feature.FeatureTag == "calt"
    ]

    enable_calt = config.get("calt") == "1"
    if not enable_calt:
        for calt_feature in calt_features:
            calt_feature.LookupListIndex.clear()
            calt_feature.LookupCount = 0

    indices_to_remove = []
    for tag, status in config.items():
        if tag not in feature_dict or status == "0":
            continue

        index, target_feature = feature_dict[tag]
        if status == "-1":
            indices_to_remove.append(index)
            continue

        if tag in moving_rules and enable_calt:
            for calt_feature in calt_features:
                calt_feature.LookupListIndex.extend(target_feature.LookupListIndex)
        else:
            hmtx_dict = font["hmtx"].metrics
            glyf_dict = font["glyf"].glyphs if "glyf" in font else None
            cff_tag = "CFF " if "CFF " in font else "CFF2" if "CFF2" in font else None
            top_dict = (
                font[cff_tag].cff.topDictIndex[0]
                if glyf_dict is None and cff_tag is not None
                else None
            )
            glyph_dict = (
                glyf_dict
                if glyf_dict is not None
                else top_dict.CharStrings
                if top_dict is not None
                else None
            )
            if glyph_dict is None:
                continue
            for lookup_index in target_feature.LookupListIndex:
                mapping = getattr(
                    font["GSUB"].table.LookupList.Lookup[lookup_index].SubTable[0],
                    "mapping",
                    None,
                )
                if not mapping:
                    continue
                for old_key, new_key in mapping.items():
                    if (
                        old_key in glyph_dict
                        and old_key in hmtx_dict
                        and new_key in glyph_dict
                        and new_key in hmtx_dict
                    ):
                        if glyf_dict is not None:
                            glyf_dict[old_key] = get_frozen_glyph(
                                font, old_key, new_key
                            )
                        elif top_dict is not None:
                            copy_cff_charstring(top_dict, old_key, new_key)
                        hmtx_dict[old_key] = hmtx_dict[new_key]

    # Remove features's lookup list index in reverse order to maintain correct indices
    for index in sorted(indices_to_remove, reverse=True):
        feature_list.FeatureRecord[index].Feature.LookupCount = 0
        feature_list.FeatureRecord[index].Feature.LookupListIndex = []


def set_font_name(font, name: str, name_id: int):
    font["name"].setName(name, nameID=name_id, platformID=3, platEncID=1, langID=0x409)


def get_font_name(font, name_id: int) -> str:
    return (
        font["name"]
        .getName(nameID=name_id, platformID=3, platEncID=1, langID=0x409)
        .__str__()
    )


def main(zip_path: str, target_path: str, config: dict):
    with (
        ZipFile(zip_path, "r") as zip_in,
        ZipFile(target_path, "w") as zip_out,
    ):
        for file_info in zip_in.infolist():
            file_name = file_info.filename
            if file_name.lower().endswith((".ttf", ".otf")):
                print(f"Patch: {file_name}")
                with zip_in.open(file_info) as ttf_file:
                    font = TTFont(io.BytesIO(ttf_file.read()))

                    suffix = get_freeze_config_str(config)
                    freeze_feature(font, MOVING_RULES, config)
                    set_font_name(font, get_font_name(font, 3) + suffix, 3)

                    output_io = io.BytesIO()
                    font.save(output_io)
                    output_io.seek(0)
                    zip_out.writestr(file_info, output_io.read())
                    font.close()
            else:
                print(f"Skip:  {file_name}")
                zip_out.writestr(file_info, zip_in.read(file_info))

        zip_out.writestr(
            "patch-in-browser.json",
            json.dumps(
                {k: "freeze" if v == "1" else "ignore" for k, v in config.items()},
                indent=4,
            ),
        )
        print("Write: patch-in-browser.json")

    print("Repack zip")
