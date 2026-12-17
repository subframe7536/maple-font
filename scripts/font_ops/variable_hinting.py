"""Conservative native TrueType alignment for merged variable Han glyphs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fontTools.ttLib.tables._f_p_g_m import table__f_p_g_m
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.unicodedata import script

from scripts.utils.errors import BuildDependencyError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from scripts.font_ops.fonttools import TTFont


# Include the program revision in the opt-in stage cache key.
VARIABLE_HINTING_REVISION = 6


def _horizontal_anchors(
    points: Sequence[tuple[int, int]],
    ends: Sequence[int],
    flags: Sequence[int],
    upem: int,
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    candidates: list[tuple[int, int, int]] = []
    edges: dict[int, tuple[int, int, int]] = {}
    start = 0
    for end in ends:
        for i in range(start, end + 1):
            j = start if i == end else i + 1
            if not flags[i] & flags[j] & 1:
                continue
            x, y = points[i]
            x_next, y_next = points[j]
            width = abs(x - x_next)
            if y == y_next and 5 * width >= upem:
                edges[i] = (min(x, x_next), max(x, x_next), x_next - x)
                candidates.append((-width, abs(20 * y - 7 * upem), i))
        start = end + 1

    # Keep the original strongest edge, then sample distinct vertical bands.
    # Nearby edges of one stroke should not dominate the vote.
    anchors: list[int] = []
    for _, _, i in sorted(candidates):
        if all(10 * abs(points[i][1] - points[j][1]) >= upem for j in anchors):
            anchors.append(i)
            if len(anchors) == 3:
                break
    # In clockwise TrueType outlines the top edge runs to the right.
    # Match the nearest facing edge with at least half the anchor span.
    guards: list[int] = []
    for i in anchors:
        left, right, dx = edges[i]
        y = points[i][1]
        matches = (
            (abs(y - points[j][1]), j)
            for j, (lo, hi, other_dx) in edges.items()
            if dx * other_dx < 0
            and (y - points[j][1]) * dx > 0
            and 10 * abs(y - points[j][1]) < upem
            and 2 * (min(right, hi) - max(left, lo)) >= right - left
        )
        nearest = min(matches, default=None)
        if nearest is not None and nearest[1] not in guards:
            guards.append(nearest[1])
    return tuple(anchors), tuple(guards)


# Stack: interpolated y -> signed shift in F26Dot6, tapered at half pixels.
_VOTE = (
    "DUP[] ROUND[00] SWAP[] SUB[] "
    "DUP[] ABS[] PUSHB[] 32 SWAP[] SUB[] PUSHB[] 8 MIN[] "
    "DUP[] NEG[] ROLL[] MAX[] MIN[]"
)
# Stack: a b -> median(a, b, 0). Opposite votes cancel; otherwise use
# the smaller magnitude so that no anchor overshoots its own target.
_CONSENSUS = (
    "PUSHB[] 2 CINDEX[] PUSHB[] 2 CINDEX[] MIN[] PUSHB[] 0 MAX[] "
    "ROLL[] ROLL[] MAX[] PUSHB[] 0 MIN[] ADD[]"
)


# Stack: shift, opposite y -> protected shift. Limit motion away from an
# already sharp edge. Release from 4/64 to 12/64 px at unit slope so a single
# F26Dot6 step cannot change the allowance by two steps.
# For signed grid error r and allowance a, clamp to [min(r,-a), max(r,a)].
_PROTECT = (
    "DUP[] ROUND[00] SWAP[] SUB[] "
    "DUP[] ABS[] PUSHB[] 4 SUB[] PUSHB[] 0 MAX[] "
    "PUSHB[] 2 CINDEX[] PUSHB[] 2 CINDEX[] MAX[] "
    "ROLL[] ROLL[] NEG[] MIN[] ROLL[] MAX[] MIN[]"
)


def _assemble(source: str) -> Program:
    program = Program()
    program.fromAssembly(source.split())
    return program


def _alignment_program(
    anchors: tuple[int, ...], guards: tuple[int, ...], contours: int, shared: bool
) -> Program:
    vote = "PUSHB[] 0 CALL[]" if shared else _VOTE
    consensus = "PUSHB[] 1 CALL[]" if shared else _CONSENSUS
    instructions = [
        "SVTCA[0] MPPEM[] PUSHB[] 9 GTEQ[] MPPEM[] PUSHB[] 20 LTEQ[] AND[] IF[]",
        "RTG[]",
        f"PUSH[] {anchors[0]} DUP[] MDAP[0] DUP[] GC[0] DUP[]",
        vote,
    ]
    for anchor in anchors[1:]:
        instructions.extend((f"PUSH[] {anchor} GC[0]", vote, consensus))
    protect = "PUSHB[] 2 CALL[]" if shared else _PROTECT
    for guard in guards:
        instructions.extend((f"PUSH[] {guard} GC[0]", protect))
    instructions.append("ADD[] SCFS[]")
    # Batch contour indices within the stack already needed for voting.
    for start in range(0, contours, 5):
        indices = range(start, min(start + 5, contours))
        instructions.append("PUSH[] " + " ".join(map(str, reversed(indices))))
        instructions.extend(["SHC[1]"] * len(indices))
    instructions.append("EIF[]")
    return _assemble(" ".join(instructions))


def autohint_variable_han(font: TTFont) -> int:
    """Add bounded small-size Y alignment to eligible Han outlines in place."""
    if not {"fvar", "gvar", "glyf", "maxp"}.issubset(font.keys()):
        raise BuildDependencyError("CJK VF AutoHint requires a TrueType variable font")
    if not any(axis.axisTag == "wght" for axis in font["fvar"].axes):
        raise BuildDependencyError("CJK VF AutoHint requires a wght axis")

    glyphs = font.table("glyf")
    upem = font.table("head").unitsPerEm
    maxp = font.table("maxp")
    composite_components = {
        component.glyphName
        for glyph_name in font.getGlyphOrder()
        if glyphs[glyph_name].isComposite()
        for component in glyphs[glyph_name].components
    }
    names = {
        name
        for cp, name in (font.getBestCmap() or {}).items()
        if script(cp) == "Hani" and name not in composite_components
    }
    # Never redefine function IDs owned by an existing font program.
    shared = "fpgm" not in font
    hinted = 0
    for name in sorted(names):
        glyph = glyphs[name]
        if glyph.numberOfContours <= 0:
            continue
        if glyph.program.getBytecode():
            raise BuildDependencyError(
                f"CJK VF AutoHint cannot replace existing hints on {name}"
            )
        anchors, guards = _horizontal_anchors(
            glyph.coordinates, glyph.endPtsOfContours, glyph.flags, upem
        )
        if not anchors:
            continue
        if max(anchors + guards) > 0x7FFF:
            raise BuildDependencyError(
                f"CJK VF AutoHint anchor index out of range on {name}"
            )
        program = _alignment_program(anchors, guards, glyph.numberOfContours, shared)
        size = len(program.getBytecode())
        if not 0 < size <= 0xFFFF:
            raise BuildDependencyError(
                f"CJK VF AutoHint generated invalid program size on {name}"
            )
        glyph.program = program
        maxp.maxSizeOfInstructions = max(maxp.maxSizeOfInstructions, size)
        hinted += 1

    if not hinted:
        raise BuildDependencyError("CJK VF AutoHint found no eligible Han glyphs")
    if shared:
        functions = table__f_p_g_m("fpgm")
        functions.program = _assemble(
            f"PUSHB[] 0 FDEF[] {_VOTE} ENDF[] PUSHB[] 1 FDEF[] {_CONSENSUS} ENDF[] "
            f"PUSHB[] 2 FDEF[] {_PROTECT} ENDF[]"
        )
        font["fpgm"] = functions
        maxp.maxFunctionDefs = max(maxp.maxFunctionDefs, 3)
    maxp.maxStackElements = max(maxp.maxStackElements, 7)
    return hinted
