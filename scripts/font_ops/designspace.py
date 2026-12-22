from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from fontTools.designspaceLib import (
    AxisDescriptor,
    DesignSpaceDocument,
    InstanceDescriptor,
    SourceDescriptor,
)
from ufoLib2 import Font as UFOFont

from scripts.font_ops.metrics import calculate_line_height_metrics
from scripts.font_ops.transform import scale_ufo_width

if TYPE_CHECKING:
    from collections.abc import Iterable

SourceStyle = Literal["regular", "italic"]


@dataclass(frozen=True, slots=True)
class PreparedDesignspaceSource:
    source_path: Path
    style: SourceStyle
    designspace: DesignSpaceDocument
    vertical_metric: tuple[int, int]


def _resolve_default_source_vertical_metric(
    default_source: SourceDescriptor,
) -> tuple[int, int]:
    if default_source.font is None:
        raise ValueError("Default source has no UFO font")
    info = default_source.font.info
    ascender = (
        info.openTypeHheaAscender
        if info.openTypeHheaAscender is not None
        else info.ascender
    )
    descender = (
        info.openTypeHheaDescender
        if info.openTypeHheaDescender is not None
        else info.descender
    )
    if ascender is None or descender is None:
        raise ValueError("UFO source is missing vertical metrics")
    return round(ascender), round(descender)


def _apply_metrics_and_width_to_sources(
    sources: list[SourceDescriptor],
    target_vertical_metric: tuple[int, int] | None,
    target_width: int | None,
    original_ref_width: int,
    path: Path,
) -> None:
    for source in sources:
        if source.font is None:
            raise ValueError(f"Designspace source master has no UFO font: {path}")
        if target_vertical_metric is not None:
            target_ascender, target_descender = target_vertical_metric
            info = source.font.info
            info.ascender = target_ascender
            info.descender = target_descender
            info.openTypeHheaAscender = target_ascender
            info.openTypeHheaDescender = target_descender
            info.openTypeOS2TypoAscender = target_ascender
            info.openTypeOS2TypoDescender = target_descender
            info.openTypeOS2WinAscent = target_ascender
            info.openTypeOS2WinDescent = -target_descender
        if target_width is not None:
            scale_ufo_width(
                source.font,
                target_width=target_width,
                original_ref_width=original_ref_width,
            )


def _extract_weight_axis_mapping(
    items: Iterable[SourceDescriptor | InstanceDescriptor],
    axis_name: str,
    weight_mapping: dict[str, int],
    is_instance: bool = False,
) -> list[tuple[float, float]]:
    mapping: list[tuple[float, float]] = []
    for item in items:
        style_name = item.styleName or item.name or ""
        base_style = style_name.removesuffix("Italic") or "Regular"
        weight_name = base_style.replace(" ", "").lower()
        if weight_name not in weight_mapping:
            continue
        design_weight = (
            item.designLocation.get(axis_name)
            if is_instance
            else item.location.get(axis_name)
        )
        if design_weight is not None and not isinstance(design_weight, tuple):
            mapping.append((weight_mapping[weight_name], float(design_weight)))
    return mapping


def _apply_designspace_weight_mapping(
    designspace: DesignSpaceDocument,
    weight_mapping: dict[str, int] | None,
) -> None:
    """Apply configured user weights while preserving source design locations."""
    if weight_mapping is None:
        return
    if weight_mapping["thin"] != 100:
        raise ValueError("Font weight of 'thin' must be 100")
    if weight_mapping["extrabold"] != 800:
        raise ValueError("Font weight of 'extrabold' must be 800")

    weight_axis = next((axis for axis in designspace.axes if axis.tag == "wght"), None)
    if weight_axis is None:
        raise ValueError("Designspace source is missing a wght axis")
    if not isinstance(weight_axis, AxisDescriptor) or weight_axis.name is None:
        raise ValueError("Designspace wght axis must be continuous and named")
    axis_name = weight_axis.name

    mapping = _extract_weight_axis_mapping(
        designspace.sources, axis_name, weight_mapping, is_instance=False
    )
    mapping.extend(
        _extract_weight_axis_mapping(
            designspace.instances, axis_name, weight_mapping, is_instance=True
        )
    )
    if mapping:
        mapped_weights: dict[float, float] = {}
        for user_weight, design_weight in mapping:
            previous = mapped_weights.get(user_weight)
            if previous is not None and previous != design_weight:
                raise ValueError(
                    "weight_mapping values must be unique and strictly increase "
                    "from Thin to ExtraBold"
                )
            mapped_weights[user_weight] = design_weight

        axis_map = sorted(mapped_weights.items())
        design_weights = [design_weight for _, design_weight in axis_map]
        if design_weights != sorted(design_weights):
            raise ValueError(
                "weight_mapping values must be unique and strictly increase "
                "from Thin to ExtraBold"
            )

        weight_axis.map = axis_map
        weight_axis.minimum = axis_map[0][0]
        weight_axis.maximum = axis_map[-1][0]
        weight_axis.default = weight_mapping["regular"]


def _set_designspace_family(designspace: DesignSpaceDocument, family_name: str) -> None:
    """Rename masters and instances together before gftools chooses output names."""
    if not family_name.strip() or any(c in family_name for c in "/\\:"):
        raise ValueError(f"Invalid font family name for filenames: {family_name!r}")
    for source in designspace.sources:
        if source.font is None:
            raise ValueError(f"Designspace source has no UFO font: {source.name}")
        info = source.font.info
        source.name = f"{family_name} {source.styleName}"
        source.familyName = family_name
        if info.styleMapFamilyName and info.familyName:
            info.styleMapFamilyName = (
                family_name + info.styleMapFamilyName.removeprefix(info.familyName)
            )
        info.familyName = family_name

    for instance in designspace.instances:
        if instance.styleMapFamilyName and instance.familyName:
            instance.styleMapFamilyName = (
                family_name
                + instance.styleMapFamilyName.removeprefix(instance.familyName)
            )
        instance.familyName = family_name
        instance.name = f"{family_name} {instance.styleName}"
        if instance.filename:
            base = f"{family_name}-{instance.styleName}".replace(" ", "")
            instance.filename = f"instance_ufos/{base}.ufo"


def read_canonical_designspace_vertical_metric(
    source_path: str | Path,
    expected_fea_text: str,
    weight_mapping: dict[str, int] | None = None,
    family_name: str | None = None,
) -> tuple[int, int] | None:
    """Return vertical metrics if committed Designspace/UFOs match unchanged inputs."""
    path = Path(source_path)
    if not path.is_file():
        return None
    designspace = DesignSpaceDocument.fromfile(path)
    if family_name is not None and any(
        entry.familyName != family_name
        for entry in (*designspace.sources, *designspace.instances)
    ):
        return None
    if not designspace.sources:
        return None
    for source in designspace.sources:
        ufo_path = Path(source.path) if source.path is not None else None
        if ufo_path is None or not ufo_path.is_dir():
            return None
        fea_file = ufo_path / "features.fea"
        if not fea_file.is_file():
            return None
        if fea_file.read_text(encoding="utf-8") != expected_fea_text:
            return None
    weight_axis = next(
        (axis for axis in designspace.axes if axis.tag == "wght"),
        None,
    )
    if not isinstance(weight_axis, AxisDescriptor) or weight_axis.name is None:
        return None
    if weight_mapping:
        before = (
            list(weight_axis.map),
            weight_axis.minimum,
            weight_axis.maximum,
            weight_axis.default,
        )
        _apply_designspace_weight_mapping(designspace, weight_mapping)
        after = (
            list(weight_axis.map),
            weight_axis.minimum,
            weight_axis.maximum,
            weight_axis.default,
        )
        if before != after:
            return None
    default_source = designspace.findDefault()
    if default_source is None or default_source.path is None:
        return None
    default_font = UFOFont.open(Path(default_source.path), validate=False)
    try:
        default_source.font = default_font
        return _resolve_default_source_vertical_metric(default_source)
    finally:
        with suppress(Exception):
            default_font.close()
        default_source.font = None


def read_default_source_vertical_metric(
    designspace_path: str | Path,
) -> tuple[int, int] | None:
    """Return the unscaled vertical metric of a Designspace's default source."""
    default_source = DesignSpaceDocument.fromfile(designspace_path).findDefault()
    if default_source is None or default_source.path is None:
        return None
    ufo_path = Path(default_source.path)
    if not ufo_path.is_dir():
        return None
    default_font = UFOFont.open(ufo_path, validate=False)
    try:
        default_source.font = default_font
        return _resolve_default_source_vertical_metric(default_source)
    finally:
        with suppress(Exception):
            default_font.close()
        default_source.font = None


def prepare_designspace_source(
    source_path: str | Path,
    style: SourceStyle,
    target_width: int | None = None,
    original_ref_width: int = 600,
    weight_mapping: dict[str, int] | None = None,
    line_height: float = 1,
    family_name: str | None = None,
) -> PreparedDesignspaceSource:
    """Load committed Designspace/UFO sources and apply current build settings."""
    path = Path(source_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Generated font source is missing: {path}; "
            "run `python task.py designspace`"
        )

    designspace = DesignSpaceDocument.fromfile(path)
    opened_fonts: list[UFOFont] = []
    try:
        for source in designspace.sources:
            ufo_path = Path(source.path) if source.path is not None else None
            if ufo_path is None or not ufo_path.is_dir():
                label = source.filename or source.name or "Unknown"
                raise FileNotFoundError(
                    f"Generated UFO source is missing: {label}; "
                    "run `python task.py designspace`"
                )
            source.font = UFOFont.open(ufo_path)
            opened_fonts.append(source.font)

        _apply_designspace_weight_mapping(designspace, weight_mapping)
        if family_name is not None:
            _set_designspace_family(designspace, family_name)
        weight_axis = next(
            (axis for axis in designspace.axes if axis.tag == "wght"),
            None,
        )
        if not isinstance(weight_axis, AxisDescriptor) or weight_axis.name is None:
            raise ValueError(
                f"Designspace source requires a continuous named wght axis: {path}"
            )
        sources = list(designspace.sources)
        default_source = designspace.findDefault()
        if default_source is None or default_source.font is None:
            default_design_weight = weight_axis.map_forward(weight_axis.default)
            raise ValueError(
                "Designspace source is missing its default wght master "
                f"(user={weight_axis.default:g}, design={default_design_weight:g}): "
                f"{path}"
            )

        vertical_metric = _resolve_default_source_vertical_metric(default_source)
        target_vertical_metric = (
            calculate_line_height_metrics(line_height, vertical_metric)
            if line_height != 1
            else None
        )
        _apply_metrics_and_width_to_sources(
            sources,
            target_vertical_metric,
            target_width,
            original_ref_width,
            path,
        )

        return PreparedDesignspaceSource(
            source_path=path,
            style=style,
            designspace=designspace,
            vertical_metric=vertical_metric,
        )
    except BaseException:
        for font in opened_fonts:
            with suppress(Exception):
                font.close()
        raise


def materialize_prepared_source(
    prepared: PreparedDesignspaceSource,
    workspace: str | Path,
) -> Path:
    """Write one immutable Designspace/UFO tree for all fontmake branches."""
    root = Path(workspace)
    root.mkdir(parents=True, exist_ok=True)
    designspace_path = root / f"{prepared.style}.designspace"
    prepared.designspace.path = str(designspace_path.resolve())

    fonts_to_close = []
    try:
        missing_source = None
        for source in prepared.designspace.sources:
            if source.font is None:
                missing_source = source
                continue
            fonts_to_close.append((source, source.font))
        if missing_source is not None:
            raise ValueError(f"Prepared source has no UFO font: {missing_source.name}")

        used_names: set[str] = set()
        for index, (source, font) in enumerate(fonts_to_close):
            filename = Path(source.filename or f"master-{index}.ufo").name
            if filename in used_names:
                stem = Path(filename).stem
                suffix = Path(filename).suffix or ".ufo"
                filename = f"{stem}-{index}{suffix}"
            used_names.add(filename)
            ufo_path = root / filename
            font.save(ufo_path, overwrite=True)
            source.filename = filename
            source.path = str(ufo_path.resolve())

        while fonts_to_close:
            source, font = fonts_to_close.pop()
            try:
                font.close()
            finally:
                source.font = None

        for instance in prepared.designspace.instances:
            if instance.filename is not None:
                instance.path = str((root / Path(instance.filename)).resolve())

        prepared.designspace.write(designspace_path.resolve())
        return designspace_path
    finally:
        while fonts_to_close:
            source, font = fonts_to_close.pop()
            try:
                with suppress(Exception):
                    font.close()
            finally:
                source.font = None


__all__ = [
    "PreparedDesignspaceSource",
    "SourceStyle",
    "_apply_designspace_weight_mapping",
    "materialize_prepared_source",
    "prepare_designspace_source",
    "read_canonical_designspace_vertical_metric",
    "read_default_source_vertical_metric",
]
