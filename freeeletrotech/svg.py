"""Conservative, dependency-free SVG previews for QET symbol definitions.

Unsupported drawing primitives are reported explicitly to callers: this
renderer never claims that a partial preview is a fully verified CAD drawing.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, radians, sin
from xml.etree import ElementTree as ET
import re

from .qet import Element, Node


SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


@dataclass(frozen=True)
class Preview:
    svg: str
    unsupported: tuple[str, ...]
    warnings: tuple[str, ...] = ()


def _element(parent: ET.Element, tag: str, attrs: dict[str, str]) -> ET.Element:
    return ET.SubElement(parent, f"{{{SVG_NS}}}{tag}", attrs)


def _attr(node: Node, name: str, default: str = "0") -> str:
    return node.attribute(name, default) or default


def _style(node: Node) -> dict[str, str]:
    parts = {}
    for token in _attr(node, "style", "").split(";"):
        if ":" in token:
            key, value = token.split(":", 1)
            parts[key.strip()] = value.strip()
    line_weight = parts.get("line-weight", "normal")
    stroke_width = {"none": "0.1", "thin": "0.45", "normal": "0.8",
                    "hight": "1.4", "high": "1.4"}.get(line_weight, "0.8")
    color = parts.get("color", "black")
    # Only permit simple SVG colors, never CSS functions, URLs or resources.
    if not re.fullmatch(r"#[0-9a-fA-F]{3,8}|[A-Za-z]{1,22}", color):
        color = "black"
    fill = parts.get("filling", "none")
    if fill in {"color", "true"}:
        fill = color
    elif not re.fullmatch(r"none|#[0-9a-fA-F]{3,8}|[A-Za-z]{1,22}", fill):
        fill = "none"
    attrs = {"stroke": color, "stroke-width": stroke_width,
             "stroke-linejoin": "round", "stroke-linecap": "round", "fill": fill}
    line_style = parts.get("line-style", "normal")
    if line_style == "dashed":
        attrs["stroke-dasharray"] = "3 2"
    elif line_style == "dotted":
        attrs["stroke-dasharray"] = "0.8 2"
    return attrs


def _fmt(value: float) -> str:
    """Use compact, stable coordinates and avoid SVG's negative zero."""
    if abs(value) < 1e-9:
        return "0"
    return f"{value:.9g}"


def _box(node: Node, width_field: str = "width", height_field: str = "height") -> tuple[float, float, float, float]:
    x = float(_attr(node, "x"))
    y = float(_attr(node, "y"))
    width = float(_attr(node, width_field))
    height = float(_attr(node, height_field))
    return min(x, x + width), min(y, y + height), abs(width), abs(height)


def _arc_point(cx: float, cy: float, rx: float, ry: float, angle: float) -> tuple[float, float]:
    rad = radians(angle)
    # Qt starts at the ellipse's rightmost point. Positive angles progress
    # counterclockwise, even though the SVG viewport has a downward Y axis.
    return cx + rx * cos(rad), cy - ry * sin(rad)


def _render_arc(parent: ET.Element, node: Node, warnings: set[str]) -> None:
    left, top, width, height = _box(node)
    if float(_attr(node, "width")) < 0 or float(_attr(node, "height")) < 0:
        warnings.add("arc:dimensao_negativa_normalizada")
    angle = float(_attr(node, "angle"))
    start_angle = float(_attr(node, "start"))
    if angle == 0:
        warnings.add("arc:angulo_zero")
        return
    rx, ry = width / 2, height / 2
    cx, cy = left + rx, top + ry
    start = _arc_point(cx, cy, rx, ry, start_angle)
    sweep_flag = "0" if angle > 0 else "1"
    style = {**_style(node), "fill": "none"}

    if rx == 0 or ry == 0:
        # SVG cannot create an elliptical arc with a zero radius. Render its
        # geometric limit as a line and flag it for human visual review.
        warnings.add("arc:dimensao_zero_aproximada")
        end = _arc_point(cx, cy, rx, ry, start_angle + angle)
        _element(parent, "line", {
            "x1": _fmt(start[0]), "y1": _fmt(start[1]),
            "x2": _fmt(end[0]), "y2": _fmt(end[1]), **style,
        })
        return

    # SVG's single A command cannot express a full 360-degree turn: split
    # full turns into two 180-degree segments, matching the outline in QET.
    span = min(abs(angle), 360)
    direction = 1 if angle > 0 else -1
    subspans = (180, 180) if span == 360 else (span,)
    current = start
    commands = [f"M {_fmt(current[0])} {_fmt(current[1])}"]
    drawn = 0.0
    for subspan in subspans:
        drawn += subspan
        end = _arc_point(cx, cy, rx, ry, start_angle + direction * drawn)
        large_flag = "1" if subspan > 180 else "0"
        commands.append(
            f"A {_fmt(rx)} {_fmt(ry)} 0 {large_flag} {sweep_flag} {_fmt(end[0])} {_fmt(end[1])}"
        )
        current = end
    _element(parent, "path", {"d": " ".join(commands), **style})


def _polygon_points(node: Node) -> str:
    result = []
    index = 1
    while node.attribute(f"x{index}") is not None:
        result.append(f'{_attr(node, f"x{index}")},{_attr(node, f"y{index}")}')
        index += 1
    return " ".join(result)


def render_preview(
    symbol: Element,
    *,
    show_terminals: bool = False,
    show_placeholders: bool = False,
    padding: float = 10,
) -> Preview:
    """Render supported geometry using its original QET local coordinates."""
    if padding < 0:
        raise ValueError("A margem não pode ser negativa")
    root = ET.Element(f"{{{SVG_NS}}}svg", {
        "viewBox": " ".join(str(value) for value in (
            -symbol.hotspot_x - padding, -symbol.hotspot_y - padding,
            symbol.width + 2 * padding, symbol.height + 2 * padding,
        )),
        "width": str(symbol.width + 2 * padding),
        "height": str(symbol.height + 2 * padding),
        "role": "img", "aria-label": symbol.name(),
    })
    _element(root, "title", {}).text = symbol.name()
    group = _element(root, "g", {})
    unsupported: set[str] = set()
    warnings: set[str] = set()

    for node in symbol.primitives:
        tag = node.tag
        if tag == "terminal":
            if show_terminals:
                _element(group, "circle", {"cx": _attr(node, "x"),
                    "cy": _attr(node, "y"), "r": "1.7",
                    "fill": "#ea580c", "stroke": "none"})
            continue
        if tag == "line":
            _element(group, "line", {
                **{field: _attr(node, field) for field in ("x1", "y1", "x2", "y2")},
                **_style(node),
            })
        elif tag == "polygon":
            shape = "polygon" if _attr(node, "closed", "true") != "false" else "polyline"
            _element(group, shape, {"points": _polygon_points(node), **_style(node)})
        elif tag == "rect":
            left, top, width, height = _box(node)
            if float(_attr(node, "width")) < 0 or float(_attr(node, "height")) < 0:
                warnings.add("rect:dimensao_negativa_normalizada")
            if width == 0 or height == 0:
                warnings.add("rect:dimensao_zero_aproximada")
                _element(group, "line", {
                    "x1": _fmt(left), "y1": _fmt(top),
                    "x2": _fmt(left + width), "y2": _fmt(top + height),
                    **{**_style(node), "fill": "none"},
                })
            else:
                _element(group, "rect", {"x": _fmt(left), "y": _fmt(top),
                    "width": _fmt(width), "height": _fmt(height), **_style(node)})
        elif tag == "ellipse":
            left, top, width, height = _box(node)
            if float(_attr(node, "width")) < 0 or float(_attr(node, "height")) < 0:
                warnings.add("ellipse:dimensao_negativa_normalizada")
            if width == 0 or height == 0:
                warnings.add("ellipse:dimensao_zero_aproximada")
                if width == 0:
                    x1, y1, x2, y2 = left, top, left, top + height
                else:
                    x1, y1, x2, y2 = left, top, left + width, top
                _element(group, "line", {
                    "x1": _fmt(x1), "y1": _fmt(y1),
                    "x2": _fmt(x2), "y2": _fmt(y2),
                    **{**_style(node), "fill": "none"},
                })
            else:
                _element(group, "ellipse", {"cx": _fmt(left + width / 2),
                    "cy": _fmt(top + height / 2), "rx": _fmt(width / 2),
                    "ry": _fmt(height / 2), **_style(node)})
        elif tag == "circle":
            diameter = float(_attr(node, "diameter"))
            if diameter < 0:
                warnings.add("circle:dimensao_negativa_normalizada")
            if diameter == 0:
                warnings.add("circle:dimensao_zero_omitida")
                continue
            _element(group, "circle", {"cx": _fmt(float(_attr(node, "x")) + diameter/2),
                "cy": _fmt(float(_attr(node, "y")) + diameter/2),
                "r": _fmt(abs(diameter)/2), **_style(node)})
        elif tag == "arc":
            _render_arc(group, node, warnings)
        elif tag in {"text", "input", "dynamic_text"}:
            content = node.attribute("text", "") or ""
            if tag == "dynamic_text":
                # Campos automáticos (text_from != UserText) são preenchidos
                # pelo QET com dados do elemento; o <text> do símbolo é só um
                # exemplo — desenhá-lo duplicaria/erradaria o rótulo.
                origem = node.attribute("text_from", "UserText") or "UserText"
                if origem.lower() != "usertext":
                    if not show_placeholders:
                        continue
                inner_text = node.child("text")
                content = inner_text.text.strip() if inner_text is not None else ""
                if not content and show_placeholders:
                    field = node.child("info_name")
                    content = f"[{field.text.strip() if field else 'campo'}]"
            elif tag == "input" and content in {"", "_"}:
                content = "[etiqueta]" if show_placeholders else ""
            if not content:
                continue
            size = _attr(node, "size", "7") if tag != "dynamic_text" else "7"
            attrs = {"x": _attr(node, "x"), "y": _attr(node, "y"),
                     "font-size": size, "font-family": "sans-serif",
                     "fill": "#111827", "stroke": "none"}
            angle = _attr(node, "rotation", "0")
            if angle not in {"0", "0.0"}:
                attrs["transform"] = f'rotate({angle} {_attr(node, "x")} {_attr(node, "y")})'
            _element(group, "text", attrs).text = content
        else:
            unsupported.add(tag)

    return Preview(svg=ET.tostring(root, encoding="unicode"),
                   unsupported=tuple(sorted(unsupported)),
                   warnings=tuple(sorted(warnings)))

