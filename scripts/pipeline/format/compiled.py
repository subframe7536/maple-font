"""Compatibility exports for compiled font outputs."""

from scripts.font_ops.fonttools import load_font as load_font
from scripts.font_ops.fonttools import save_font_atomic as save_font_atomic
from scripts.pipeline.format.compiled_base import Compiled
from scripts.pipeline.format.otf import Otf
from scripts.pipeline.format.ttf import Ttf
from scripts.pipeline.format.variable import Variable

__all__ = ["Compiled", "Otf", "Ttf", "Variable", "load_font", "save_font_atomic"]
