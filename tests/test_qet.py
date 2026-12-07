"""Unit and real-symbol compatibility tests; no FreeCAD dependency."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree

from freeeletrotech.__main__ import main
from freeeletrotech.audit import audit_library
from freeeletrotech.qet import ElementFormatError, MAX_ELEMENT_BYTES, load_element, parse_element
from freeeletrotech.svg import render_preview


SYMBOL = """<?xml version="1.0" encoding="UTF-8"?>
<definition width="30" height="40" hotspot_x="15" hotspot_y="20"
            version="0.80" type="element" link_type="simple">
  <uuid uuid="{example-uuid}" />
  <names><name lang="en">Switch</name><name lang="pt">Interruptor</name></names>
  <informations>Author: example</informations>
  <elementInformations><elementInformation name="label" show="1">Q1</elementInformation></elementInformations>
  <description>
    <line x1="-5" y1="0" x2="5" y2="0" style="line-style:normal;line-weight:normal" />
    <polygon x1="-2" y1="-3" x2="0" y2="-6" x3="2" y3="-3" closed="false" />
    <text x="0" y="9" text="A &amp; B" size="5" />
    <input x="0" y="11" tagg="label" text="_" />
    <dynamic_text x="0" y="15" rotation="0"><text></text><info_name>label</info_name></dynamic_text>
    <terminal x="-5" y="0" orientation="w" />
    <terminal x="5" y="0" orientation="e" />
  </description>
</definition>"""


class QETElementParsing(unittest.TestCase):
    def test_all_fields_and_frozen_geometry(self):
        symbol = parse_element(SYMBOL)
        self.assertEqual(symbol.version, "0.80")
        self.assertEqual(symbol.width, 30)
        self.assertEqual(symbol.hotspot_y, 20)
        self.assertEqual(symbol.uuid, "{example-uuid}")
        self.assertEqual(symbol.fields[0].name, "label")
        self.assertEqual(symbol.fields[0].value, "Q1")
        self.assertEqual(symbol.informations, "Author: example")
        self.assertEqual(symbol.primitives[0].attribute("x2"), "5")

    def test_localization_fallback(self):
        symbol = parse_element(SYMBOL)
        self.assertEqual(symbol.name("pt_BR"), "Interruptor")
        self.assertEqual(symbol.name("en_US"), "Switch")
        self.assertEqual(symbol.name("de_DE"), "Switch")

    def test_terminals_preserve_order_orientation_coordinates(self):
        terminals = parse_element(SYMBOL).terminals
        self.assertEqual([t.index for t in terminals], [0, 1])
        self.assertEqual([(t.x, t.y, t.orientation) for t in terminals],
                         [(-5, 0, "w"), (5, 0, "e")])

    def test_primitive_count(self):
        self.assertEqual(parse_element(SYMBOL).primitive_counts(), {
            "dynamic_text": 1, "input": 1, "line": 1, "polygon": 1, "terminal": 2, "text": 1})

    def test_unknown_geometry_is_preserved(self):
        xml = SYMBOL.replace('<terminal x="5"', '<mysterious kind="future"><point x="1"/></mysterious><terminal x="5"')
        node = next(p for p in parse_element(xml).primitives if p.tag == "mysterious")
        self.assertEqual(node.attributes, (("kind", "future"),))
        self.assertEqual(node.children[0].attribute("x"), "1")
        self.assertEqual(render_preview(parse_element(xml)).unsupported, ("mysterious",))

    def test_missing_required_number(self):
        with self.assertRaisesRegex(ElementFormatError, "definition.width"):
            parse_element(SYMBOL.replace('width="30"', ""))

    def test_bad_number(self):
        with self.assertRaisesRegex(ElementFormatError, "line.x2"):
            parse_element(SYMBOL.replace('x2="5"', 'x2="abc"'))

    def test_nan_rejected(self):
        with self.assertRaisesRegex(ElementFormatError, "não finito"):
            parse_element(SYMBOL.replace('width="30"', 'width="NaN"'))

    def test_bad_terminal_orientation(self):
        with self.assertRaisesRegex(ElementFormatError, "Orientação"):
            parse_element(SYMBOL.replace('orientation="w"', 'orientation="north"'))

    def test_root_is_definition(self):
        with self.assertRaisesRegex(ElementFormatError, "raiz"):
            parse_element(SYMBOL.replace("<definition", "<other").replace("</definition>", "</other>"))

    def test_missing_description(self):
        with self.assertRaisesRegex(ElementFormatError, "description"):
            parse_element(SYMBOL.replace("<description>", "<discarded>").replace("</description>", "</discarded>"))

    def test_doctype_external_entities_rejected(self):
        payload = '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>' + SYMBOL
        with self.assertRaisesRegex(ElementFormatError, "DTD/ENTITY"):
            parse_element(payload)

    def test_billion_laughs_pattern_rejected(self):
        payload = '<!DOCTYPE foo [<!ENTITY lol "lol">]>' + SYMBOL
        with self.assertRaisesRegex(ElementFormatError, "DTD/ENTITY"):
            parse_element(payload)

    def test_oversize_rejected(self):
        with self.assertRaisesRegex(ElementFormatError, "2 MiB"):
            parse_element(b"A" * (MAX_ELEMENT_BYTES + 1))

    def test_invalid_utf16_rejected(self):
        with self.assertRaisesRegex(ElementFormatError, "UTF-8"):
            parse_element(SYMBOL.encode("utf-16"))

    def test_xml_parse_error_reported(self):
        with self.assertRaisesRegex(ElementFormatError, "XML inválido"):
            parse_element("<definition>")

    def test_line_dimension_must_be_positive(self):
        with self.assertRaisesRegex(ElementFormatError, "positivas"):
            parse_element(SYMBOL.replace('height="40"', 'height="-1"'))

    def test_polygon_missing_y_coordinate_rejected(self):
        with self.assertRaisesRegex(ElementFormatError, "polygon.y3"):
            parse_element(SYMBOL.replace('y3="-3"', ""))

    def test_qet_allows_zero_and_signed_dimensions(self):
        xml = SYMBOL.replace("  </description>", """
            <rect x="1" y="4" width="0" height="12" />
            <ellipse x="4" y="8" width="-10" height="4" />
            <circle x="2" y="3" diameter="0" />
            <arc x="0" y="0" width="4" height="0" start="180" angle="90" />
          </description>""")
        symbol = parse_element(xml)
        preview = render_preview(symbol)
        self.assertEqual(preview.unsupported, ())
        self.assertIn("rect:dimensao_zero_aproximada", preview.warnings)
        self.assertIn("arc:dimensao_zero_aproximada", preview.warnings)
        self.assertIn("ellipse:dimensao_negativa_normalizada", preview.warnings)

    def test_arc_requires_start_and_angle(self):
        xml = SYMBOL.replace("  </description>",
            '    <arc x="0" y="0" width="10" height="10" start="0" /></description>')
        with self.assertRaisesRegex(ElementFormatError, "arc.angle"):
            parse_element(xml)


class SVGPreview(unittest.TestCase):
    @staticmethod
    def symbol_with_arc(*, start="0", angle="90", width="20", height="20"):
        xml = SYMBOL.replace("  </description>",
            f'    <arc x="-10" y="-10" width="{width}" height="{height}" '
            f'start="{start}" angle="{angle}" /></description>')
        return parse_element(xml)

    def test_qet_positive_angle_maps_to_svg_counterclockwise(self):
        preview = render_preview(self.symbol_with_arc())
        svg_root = ElementTree.fromstring(preview.svg)
        path = svg_root.find(".//{http://www.w3.org/2000/svg}path")
        self.assertIsNotNone(path)
        self.assertEqual(path.attrib["d"], "M 10 0 A 10 10 0 0 0 0 -10")
        self.assertEqual(preview.unsupported, ())

    def test_negative_angle_large_arc_flag(self):
        preview = render_preview(self.symbol_with_arc(angle="-270"))
        path = ElementTree.fromstring(preview.svg).find(
            ".//{http://www.w3.org/2000/svg}path")
        self.assertIn("A 10 10 0 1 1", path.attrib["d"])

    def test_full_circle_uses_two_svg_arcs(self):
        preview = render_preview(self.symbol_with_arc(angle="360"))
        path = ElementTree.fromstring(preview.svg).find(
            ".//{http://www.w3.org/2000/svg}path")
        self.assertEqual(path.attrib["d"].count("A 10 10"), 2)

    def test_zero_height_arc_reports_approximation(self):
        preview = render_preview(self.symbol_with_arc(height="0"))
        self.assertIn("arc:dimensao_zero_aproximada", preview.warnings)
        svg_root = ElementTree.fromstring(preview.svg)
        self.assertIsNotNone(svg_root.find(".//{http://www.w3.org/2000/svg}line"))

    def test_zero_width_rectangle_renders_line(self):
        xml = SYMBOL.replace("  </description>",
            '    <rect x="2" y="3" width="0" height="5" /></description>')
        preview = render_preview(parse_element(xml))
        self.assertIn("rect:dimensao_zero_aproximada", preview.warnings)

    def test_fill_green_not_discarded(self):
        xml = SYMBOL.replace("  </description>",
            '    <rect x="1" y="1" width="5" height="5" '
            'style="filling:green;color:green" /></description>')
        preview = render_preview(parse_element(xml))
        self.assertIn('fill="green"', preview.svg)

    def test_svg_geometry_labels_and_markers(self):
        preview = render_preview(parse_element(SYMBOL), show_terminals=True, show_placeholders=True)
        self.assertEqual(preview.unsupported, ())
        tree = ElementTree.fromstring(preview.svg)
        q = "{http://www.w3.org/2000/svg}"
        self.assertEqual(tree.attrib["viewBox"], "-25.0 -30.0 50.0 60.0")
        self.assertEqual(len(tree.findall(f".//{q}line")), 1)
        self.assertEqual(len(tree.findall(f".//{q}polyline")), 1)
        self.assertEqual(len(tree.findall(f".//{q}circle")), 2)
        self.assertIn("A &amp; B", preview.svg)
        self.assertIn("[label]", preview.svg)

    def test_terminals_off_and_placeholders_off_by_default(self):
        preview = render_preview(parse_element(SYMBOL))
        self.assertNotIn("[label]", preview.svg)
        self.assertNotIn("#ea580c", preview.svg)

    def test_style_injection_blocked(self):
        xml = SYMBOL.replace("line-weight:normal", "line-weight:normal;color:url(javascript:alert(1))")
        preview = render_preview(parse_element(xml))
        self.assertNotIn("javascript", preview.svg)

    def test_negative_padding_rejected(self):
        with self.assertRaises(ValueError):
            render_preview(parse_element(SYMBOL), padding=-1)

    def test_drawing_shapes_supported(self):
        xml = SYMBOL.replace("  </description>", """
            <rect x="-2" y="-2" width="4" height="4" />
            <circle x="-2" y="-2" diameter="4" />
            <ellipse x="-4" y="-2" width="8" height="4" />
          </description>""")
        preview = render_preview(parse_element(xml))
        self.assertEqual(preview.unsupported, ())
        svg = ElementTree.fromstring(preview.svg)
        namespace = "{http://www.w3.org/2000/svg}"
        for tag in ("rect", "circle", "ellipse"):
            self.assertIsNotNone(svg.find(f".//{namespace}{tag}"))


class CLI(unittest.TestCase):
    def test_preview_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.elmt"
            path.write_text(SYMBOL, encoding="utf-8")
            output = Path(folder) / "preview.svg"
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(main(["preview", str(path), "--output", str(output)]), 0)
            original = output.read_bytes()
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(main(["preview", str(path), "--output", str(output)]), 1)
            self.assertEqual(output.read_bytes(), original)

    def test_audit_reports_unsupported_types_and_invalid_xml(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "valid.elmt").write_text(SYMBOL, encoding="utf-8")
            (root / "invalid.elmt").write_text("<broken>", encoding="utf-8")
            (root / "unknown.elmt").write_text(
                SYMBOL.replace("<description>", "<description><future_obj />"),
                encoding="utf-8",
            )
            audit = audit_library(root)
            self.assertEqual(audit["arquivos_lidos"], 3)
            self.assertEqual(audit["arquivos_validos"], 2)
            self.assertEqual(audit["arquivos_com_erro"], 1)
            self.assertEqual(audit["tipos_ainda_sem_previa"], {"future_obj": 1})
            self.assertEqual(audit["terminais_total"], 4)

    def test_audit_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "first.elmt").write_text(SYMBOL, encoding="utf-8")
            (Path(folder) / "second.elmt").write_text(SYMBOL, encoding="utf-8")
            self.assertEqual(audit_library(Path(folder), max_files=1)["arquivos_lidos"], 1)


class RealQETSamples(unittest.TestCase):
    """Exercise every provided upstream asset when the fixture folder is present."""

    def test_all_15_local_qet_elements(self):
        folder = Path(os.environ.get("QET_SAMPLE_DIR", "")) if os.environ.get("QET_SAMPLE_DIR") else None
        if folder is None or not folder.is_dir():
            self.skipTest("Defina QET_SAMPLE_DIR para testar amostras reais fornecidas pelo usuário")
        paths = sorted(folder.glob("*.elmt"))
        self.assertEqual(len(paths), 15, "A amostra de validação deve conter 15 símbolos")
        for path in paths:
            with self.subTest(name=path.name):
                symbol = load_element(path)
                self.assertTrue(symbol.terminals)
                preview = render_preview(symbol, show_terminals=True)
                self.assertEqual(preview.unsupported, (), f"Símbolo parcial: {path.name}")
                ElementTree.fromstring(preview.svg)

    def test_real_zero_dimension_and_arc_fixtures(self):
        root = Path(os.environ.get("QET_FIX_DIR", "")) if os.environ.get("QET_FIX_DIR") else None
        if root is None or not root.is_dir():
            self.skipTest("Defina QET_FIX_DIR para executar os casos reais adicionais")
        matches = sorted(root.rglob("*.elmt"))
        self.assertEqual(len(matches), 2)
        warnings = set()
        for path in matches:
            with self.subTest(path=path.name):
                symbol = load_element(path)
                preview = render_preview(symbol, show_terminals=True)
                self.assertEqual(preview.unsupported, ())
                ElementTree.fromstring(preview.svg)
                warnings.update(preview.warnings)
        self.assertIn("rect:dimensao_zero_aproximada", warnings)
        self.assertIn("arc:dimensao_zero_aproximada", warnings)


if __name__ == "__main__":
    unittest.main()

