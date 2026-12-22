import re
from collections.abc import Sequence
from typing import TypeAlias

from scripts.feature.ast.glyphs import cls


class Line:
    __slots__ = ("level", "text")

    def __init__(self, text: str, level=0) -> None:
        self.text = text
        self.level = level

    def indent(self) -> "Line":
        return Line(self.text, self.level + 1 if self.text else 0)


class Clazz:
    __slots__ = ("glyphs", "name")

    def __init__(
        self, name: str, glyphs: "Sequence[str | Clazz] | None" = None
    ) -> None:
        if glyphs is None:
            glyphs = []
        self.name = name
        self.glyphs = tuple(glyphs)

    def use(self) -> str:
        return f"@{self.name}"

    def state(self) -> Line:
        return Line(f"{self.use()} = {cls(self.glyphs)};")


GlyphContext = str | Clazz | Sequence[str | Clazz] | None


class Lookup:
    __slots__ = ("content", "desc", "name")

    def __init__(self, name: str, desc: str | None, content: list) -> None:
        self.name = name
        self.desc = desc
        self.content = content

    def use(self) -> Line:
        return Line(f"lookup {self.name};")

    def state(self) -> list[Line]:
        arr = []

        if self.desc:
            arr.append(Line(f"# {self.desc}"))

        arr.append(Line(f"lookup {self.name} {{"))

        arr.extend(c.indent() for c in flatten_to_lines(self.content))

        arr.append(Line(f"}} {self.name};"))
        return arr


FeatureContent: TypeAlias = Clazz | Lookup | Line | Sequence["FeatureContent"] | None


class Feature:
    __slots__ = ("content", "has_lookup", "tag", "version")

    def __init__(self, tag: str, content: Clazz | Lookup | Line | list, version):
        self.tag = tag
        self.content = []
        self.has_lookup = False
        self.version = version
        if isinstance(content, Lookup):
            self.has_lookup = True
            self.content.append(content)
        elif isinstance(content, list):
            for item in recursive_iterate(content):
                if isinstance(item, Lookup):
                    self.has_lookup = True
                self.content.append(item)
        else:
            self.content.append(content)

    def use(self) -> Line:
        return Line(f"feature {self.tag};")

    def get_name_lines(self) -> list[Line]:
        return []

    def state(self) -> list[Line]:
        target = [
            c.indent() for c in self.get_name_lines() + flatten_to_lines(self.content)
        ]

        return [
            Line(f"feature {self.tag} {{"),
            Line(""),
            *target,
            Line(""),
            Line(f"}} {self.tag};"),
        ]


REGEXP = r"\(.*\)"


class FeatureWithDocs(Feature):
    __slots__ = ("desc", "example", "id")

    def __init__(
        self,
        id: int,  # noqa: A002
        tag: str,
        desc: str,
        content: Clazz | Lookup | Line | list,
        version: str,
        example: str,
    ):
        self.id = id
        self.desc = desc
        self.example = example
        Feature.__init__(self, tag, content, version)

    def desc_item(self):
        return f"- [v{self.version}] {self.tag}: {self.desc}"


class CharacterVariant(FeatureWithDocs):
    def __init__(
        self,
        id: int,  # noqa: A002
        desc: str,
        content: Clazz | Lookup | Line | list,
        version: str,
        example: str,
    ):
        if id < 1 or id > 99:
            raise TypeError(
                f"id should > 0 and < 100 in Character Variants, current is {id}"
            )
        FeatureWithDocs.__init__(
            self,
            id=id,
            tag=f"cv{id:02d}",
            desc=desc,
            content=content,
            version=version,
            example=example,
        )

    def get_name_lines(self) -> list[Line]:
        _name = re.sub(
            REGEXP, "", self.desc.replace("`", "").replace(EMPTY_FEAT_SYMBOL, " ")
        ).strip()
        return [
            Line("cvParameters {"),
            Line("FeatUILabelNameID {", 1),
            Line(f'name "{self.tag.upper()}: {_name}";', 2),
            Line("};", 1),
            Line("};"),
            Line(""),
        ]


class StylisticSet(FeatureWithDocs):
    def __init__(
        self,
        id: int,  # noqa: A002
        desc: str,
        content: Clazz | Lookup | Line | list,
        version: str,
        example: str,
    ):
        if id < 1 or id > 20:
            raise TypeError(
                f"id should > 0 and < 20 in Stylistic Sets, current is {id}"
            )

        FeatureWithDocs.__init__(
            self,
            id=id,
            tag=f"ss{id:02d}",
            desc=desc,
            content=content,
            version=version,
            example=example,
        )

    def get_name_lines(self) -> list[Line]:
        _name = re.sub(REGEXP, "", self.desc.replace("`", " ")).strip()
        return [
            Line("featureNames {"),
            Line(f'name "{self.tag.upper()}: {_name}";', 1),
            Line("};"),
            Line(""),
        ]


# Symbol for empty feature in its desc
EMPTY_FEAT_SYMBOL = "$$$"


def recursive_iterate(data):
    if isinstance(data, Sequence) and not isinstance(data, str):
        for item in data:
            yield from recursive_iterate(item)
    else:
        yield data


def flatten_to_lines(
    data: Line | Clazz | Lookup | Feature | list | tuple,
) -> list[Line]:
    result = []

    for item in recursive_iterate(data):
        if not item:
            continue
        if isinstance(item, Clazz):
            result.append(item.state())
        elif isinstance(item, Line):
            result.append(item)
        elif isinstance(item, (Lookup, Feature)):
            result.extend(item.state())
        else:
            raise TypeError(f"Invalid item to flatten: {item}")

    return result
