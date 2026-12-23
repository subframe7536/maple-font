from scripts.feature.ast.nodes import Feature
from scripts.feature.base.case import get_case_feature
from scripts.feature.base.ccmp import get_ccmp_feature
from scripts.feature.base.locl import get_locl_feature_list
from scripts.feature.base.number import get_number_feature_list


def get_base_features(calt: Feature, is_cn: bool, is_italic: bool):
    aalt_feat_list = [
        *get_locl_feature_list(cn=is_cn, italic=is_italic),
        get_case_feature(),
        *get_number_feature_list(),
        calt,
    ]

    aalt_feature = Feature(
        "aalt",
        [feat.use() for feat in aalt_feat_list if isinstance(feat, Feature)],
        "7.0",
    )

    return [aalt_feature, get_ccmp_feature(cn=is_cn), *aalt_feat_list]


def get_base_feature_cn_only():
    result = get_locl_feature_list(cn=True, cn_only=True)
    result.append(get_ccmp_feature(cn=True, cn_only=True))
    return result
