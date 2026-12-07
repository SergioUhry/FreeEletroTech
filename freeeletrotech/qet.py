"""Read QElectroTech .elmt XML without relying on a FreeCAD installation.

QET's symbol coordinates and the terminals' orientations are intentionally
preserved. Connectivity belongs to a *diagram*, not to a symbol definition.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
import re
import xml.etree.ElementTree as ET


MAX_ELEMENT_BYTES = 2 * 1024 * 1024
_DISALLOWED_DECLARATIONS = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.I)
_GEOMETRIC_FIELDS: dict[str, tuple[str, ...]] = {
    "line": ("x1", "y1", "x2", "y2"),
    "terminal": ("x", "y"),
    "text": ("x", "y"),
    "input": ("x", "y"),
    "dynamic_text": ("x", "y"),
    "polygon": ("x1", "y1", "x2", "y2"),
    "rect": ("x", "y", "width", "height"),
    "ellipse": ("x", "y", "width", "height"),
    "circle": ("x", "y", "diameter"),
    "arc": ("x", "y", "width", "height", "start", "angle"),
}
_NUMERIC_OPTIONAL: dict[str, tuple[str, ...]] = {
    "polygon": ("x3", "y3"),
    "text": ("size", "rotation"),
    "input": ("size", "rotation"),
    "dynamic_text": ("rotation", "text_width"),
}
_VALID_ORIENTATIONS = frozenset({"n", "e", "s", "w"})


class ElementFormatError(ValueError):
    """The symbol file is unsafe, malformed or structurally invalid."""


@dataclass(frozen=True)
class Node:
    tag: str
    attributes: tuple[tuple[str, str], ...]
    text: str
    children: tuple["Node", ...]

    def attribute(self, key: str, default: str | None = None) -> str | None:
        return next((value for name, value in self.attributes if name == key), default)

    def child(self, tag: str) -> "Node | None":
        return next((child for child in self.children if child.tag == tag), None)


@dataclass(frozen=True)
class Terminal:
    index: int
    x: float
    y: float
    orientation: str


@dataclass(frozen=True)
class ElementField:
    name: str
    value: str
    show: bool


@dataclass(frozen=True)
class Element:
    width: float
    height: float
    hotspot_x: float
    hotspot_y: float
    version: str
    kind: str
    link_type: str
    uuid: str | None
    names: tuple[tuple[str, str], ...]
    informations: str
    fields: tuple[ElementField, ...]
    primitives: tuple[Node, ...]
    terminals: tuple[Terminal, ...]

    def name(self, locale: str = "pt_BR") -> str:
        """Pick a localized name, falling back to English and then any name."""
        dictionary = dict(self.names)
        canonical = locale.replace("-", "_")
        options = (canonical, canonical.split("_", 1)[0], "en", "fr")
        return next((dictionary[key] for key in options if dictionary.get(key)),
                    self.names[0][1] if self.names else "Sem nome")

    def primitive_counts(self) -> dict[str, int]:
        return dict(sorted(Counter(node.tag for node in self.primitives).items()))


def _number(value: str | None, field: str, *, required: bool = True) -> float | None:
    if value is None or not value.strip():
        if required:
            raise ElementFormatError(f"Campo numérico obrigatório ausente: {field}")
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError) as exc:
        raise ElementFormatError(f"Número inválido em {field}: {value!r}") from exc
    if not isfinite(converted):
        raise ElementFormatError(f"Número não finito em {field}: {value!r}")
    return converted


def _node_from_xml(element: ET.Element) -> Node:
    return Node(
        tag=element.tag,
        attributes=tuple(element.attrib.items()),
        text=(element.text or ""),
        children=tuple(_node_from_xml(child) for child in element),
    )


def _validate_geometry(node: Node) -> None:
    if node.tag in _GEOMETRIC_FIELDS:
        for field in _GEOMETRIC_FIELDS[node.tag]:
            _number(node.attribute(field), f"{node.tag}.{field}")
        for field in _NUMERIC_OPTIONAL.get(node.tag, ()):
            _number(node.attribute(field), f"{node.tag}.{field}", required=False)
        # QET permits zero and signed dimensions in its QRectF descriptions.
        # They are preserved verbatim here; SVG export normalizes or reports
        # degenerate geometry. Rejecting them used to exclude valid QET files.
        if node.tag == "polygon":
            count = 3
            while node.attribute(f"x{count}") is not None or node.attribute(f"y{count}") is not None:
                _number(node.attribute(f"x{count}"), f"polygon.x{count}")
                _number(node.attribute(f"y{count}"), f"polygon.y{count}")
                count += 1
                if count > 10_000:
                    raise ElementFormatError("Polígono com pontos em excesso")
        if node.tag == "terminal":
            orientation = node.attribute("orientation")
            if orientation not in _VALID_ORIENTATIONS:
                raise ElementFormatError(f"Orientação de terminal inválida: {orientation!r}")
    # Newer QET dynamic_text contains a nested <text> with no coordinates.
    # It is the value of the parent, not another drawing primitive.
    if node.tag != "dynamic_text":
        for child in node.children:
            _validate_geometry(child)


def parse_element(data: bytes | str) -> Element:
    """Parse a single QET element definition, rejecting DTDs and huge inputs."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    if not isinstance(data, bytes):
        raise TypeError("O conteúdo precisa ser bytes ou texto XML")
    if len(data) > MAX_ELEMENT_BYTES:
        raise ElementFormatError("Símbolo maior que o limite de segurança de 2 MiB")
    if b"\x00" in data:
        raise ElementFormatError("O arquivo deve ser XML em UTF-8")
    if _DISALLOWED_DECLARATIONS.search(data):
        raise ElementFormatError("Declarações DTD/ENTITY não são permitidas")
    try:
        xml_text = data.decode("utf-8-sig")
        root = ET.fromstring(xml_text)
    except (ET.ParseError, UnicodeError) as exc:
        raise ElementFormatError(f"XML inválido ou fora do padrão UTF-8: {exc}") from exc
    if root.tag != "definition":
        raise ElementFormatError("O elemento raiz deve ser <definition>")

    width = _number(root.get("width"), "definition.width")
    height = _number(root.get("height"), "definition.height")
    hotspot_x = _number(root.get("hotspot_x"), "definition.hotspot_x")
    hotspot_y = _number(root.get("hotspot_y"), "definition.hotspot_y")
    assert width is not None and height is not None
    assert hotspot_x is not None and hotspot_y is not None
    if width <= 0 or height <= 0:
        raise ElementFormatError("Largura e altura devem ser positivas")

    description = root.find("description")
    if description is None:
        raise ElementFormatError("Símbolo sem <description>")

    primitives = tuple(_node_from_xml(child) for child in description)
    for primitive in primitives:
        _validate_geometry(primitive)
    terminals = tuple(
        Terminal(index=index, x=float(node.attribute("x")),
                 y=float(node.attribute("y")),
                 orientation=str(node.attribute("orientation")))
        for index, node in enumerate(p for p in primitives if p.tag == "terminal")
    )
    names_root = root.find("names")
    names = tuple(
        (name.get("lang", "und"), "".join(name.itertext()).strip())
        for name in names_root if name.tag == "name" and "".join(name.itertext()).strip()
    ) if names_root is not None else ()
    information = root.find("informations")
    fields_root = root.find("elementInformations")
    fields = tuple(
        ElementField(
            name=child.get("name", ""),
            value="".join(child.itertext()).strip(),
            show=child.get("show", "1") not in ("false", "0"),
        )
        for child in fields_root if child.tag == "elementInformation"
    ) if fields_root is not None else ()
    uuid_node = root.find("uuid")
    return Element(
        width=width, height=height, hotspot_x=hotspot_x, hotspot_y=hotspot_y,
        version=root.get("version", ""), kind=root.get("type", ""),
        link_type=root.get("link_type", ""),
        uuid=uuid_node.get("uuid") if uuid_node is not None else None,
        names=names,
        informations=(information.text or "").strip() if information is not None else "",
        fields=fields, primitives=primitives, terminals=terminals,
    )


def load_element(path: str | Path) -> Element:
    """Load a local .elmt file. It is never evaluated or executed."""
    file_path = Path(path)
    if file_path.stat().st_size > MAX_ELEMENT_BYTES:
        raise ElementFormatError("Símbolo maior que o limite de segurança de 2 MiB")
    return parse_element(file_path.read_bytes())

