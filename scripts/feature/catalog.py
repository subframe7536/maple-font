"""Feature presets and metadata shared by configuration and source generation."""

from scripts.feature import italic, regular
from scripts.feature.ast.nodes import FeatureWithDocs
from scripts.feature.cv import cv95, cv96, cv97, cv98, cv99

NORMAL_ENABLED_FEATURES = (
    "cv01",
    "cv02",
    "cv33",
    "cv34",
    "cv35",
    "cv36",
    "cv61",
    "cv62",
    "cv69",
    "ss05",
    "ss06",
    "ss07",
    "ss08",
)

# Stylistic sets that build ligatures on their own. Disabling ligatures removes
# them unless the feature is frozen on. `calt` is not consulted at runtime by
# editors that only toggle the set, so a calt-only removal would leave them in.
LIGATURE_FEATURES = ("ss03", "ss07", "ss08", "ss09", "ss10", "ss11")
TAG_LIGATURE_FEATURES = ("ss03",)

CJK_FEATURES: tuple[FeatureWithDocs, ...] = (
    cv95.cv95_feat_cn,
    cv96.cv96_feat_cn,
    cv97.cv97_feat_cn,
    cv98.cv98_feat_cn,
    cv99.cv99_feat_cn,
)

ZERO_DESC = "Zero style variant"
_ALL_FEATURES = (
    *regular.cv_list(),
    *italic.cv_list(),
    *CJK_FEATURES,
    *regular.ss_list(),
    *italic.ss_list(),
)


def get_total_feat_dict() -> dict[str, str]:
    result = {}
    for item in _ALL_FEATURES:
        if item.tag not in result:
            result[item.tag] = f"[v{item.version}] " + item.desc.replace("`", "'")
    result["zero"] = f"[v7.0] {ZERO_DESC}"
    return dict(sorted(result.items()))


def get_freeze_moving_rules() -> list[str]:
    return sorted({feat.tag for feat in _ALL_FEATURES if feat.has_lookup})
