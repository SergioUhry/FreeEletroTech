"""Project, sheet, terminal identity and wire graph regression tests."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import os
import tempfile
import unittest

from freeeletrotech.project import (
    MAX_PROJECT_BYTES, ProjectFormatError, load_project, parse_project,
)
from freeeletrotech.__main__ import main


FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<project title="Comando Elétrico" version="0.80">
    <diagram title="Controle" order="1">
      <elements>
        <element x="100" y="150" orientation="1" type="embed://interruptor.elmt" uuid="{A}">
          <terminals>
            <terminal id="0" uuid="{T0}" x="-10" y="0" orientation="3" />
            <terminal id="1" x="10" y="0" orientation="1" />
          </terminals>
        </element>
        <element x="300" y="150" orientation="0" type="embed://rele.elmt" uuid="{B}">
          <terminals><terminal id="2" x="0" y="0" orientation="0" /></terminals>
          <links_uuids><link_uuid uuid="{LINK}" /></links_uuids>
        </element>
      </elements>
      <conductors>
        <conductor terminal1="0" terminal2="1" num="L1" type="multi">
          <segment orientation="horizontal" length="-25"/>
          <segment orientation="vertical" length="45"/>
        </conductor>
        <conductor terminal1="{T0}" terminal2="2" num="L2" type="simple" />
      </conductors>
      <tables />
    </diagram>
    <diagram title="Potência" order="2">
      <elements>
        <element x="0" y="0" orientation="0" type="embed://other.elmt" uuid="{C}">
          <terminals><terminal id="0" x="0" y="0" orientation="0" /></terminals>
        </element>
      </elements>
    </diagram>
    <collection><category name="import"><element name="rele.elmt"><definition /></element></category></collection>
</project>"""


class ProjectReader(unittest.TestCase):
    def test_metadata_and_components(self):
        project = parse_project(FIXTURE)
        self.assertEqual(project.title, "Comando Elétrico")
        self.assertEqual(project.version, "0.80")
        self.assertEqual(len(project.sheets), 2)
        self.assertEqual(project.embedded_symbols, 1)
        self.assertEqual(project.sheets[0].title, "Controle")
        self.assertEqual(project.sheets[0].components[0].orientation, "1")
        self.assertEqual(project.sheets[0].components[0].x, 100)
        self.assertEqual(project.sheets[0].components[1].linked_uuids, ("{LINK}",))

    def test_same_numeric_id_in_another_sheet_is_valid(self):
        project = parse_project(FIXTURE)
        self.assertEqual(project.integrity_issues(), ())
        self.assertEqual(project.sheets[0].components[0].terminals[0].aliases, ("{T0}", "0"))

    def test_conductor_segments_keep_sign_and_order(self):
        wire = parse_project(FIXTURE).sheets[0].conductors[0]
        self.assertEqual((wire.terminal1, wire.terminal2, wire.label), ("0", "1", "L1"))
        self.assertEqual([(s.orientation, s.length) for s in wire.segments],
                         [("horizontal", -25), ("vertical", 45)])

    def test_connected_nets_resolve_uuid_and_numeric_aliases(self):
        sheet = parse_project(FIXTURE).sheets[0]
        self.assertEqual(sheet.connected_nets(), (frozenset({"{T0}", "1", "2"}),))
        self.assertEqual(parse_project(FIXTURE).sheets[1].connected_nets(), ())

    def test_missing_endpoint_reports_wire_and_field(self):
        broken = FIXTURE.replace('terminal2="2"', 'terminal2="missing"')
        problems = parse_project(broken).integrity_issues()
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0].code, "unresolved_wire_endpoint")
        self.assertIn("terminal2='missing'", problems[0].detail)

    def test_duplicate_terminal_id_in_same_sheet(self):
        broken = FIXTURE.replace('<terminal id="2"', '<terminal id="1"')
        problems = parse_project(broken).integrity_issues()
        self.assertTrue(any(p.code == "duplicate_terminal_id" for p in problems))

    def test_nonexistent_terminal_id_reported(self):
        broken = FIXTURE.replace('<terminal id="2"', '<terminal')
        problems = parse_project(broken).integrity_issues()
        self.assertTrue(any(p.code == "missing_terminal_id" for p in problems))

    def test_embedded_collection_count_is_not_instance_count(self):
        self.assertEqual(parse_project(FIXTURE).audit()["componentes"], 3)
        self.assertEqual(parse_project(FIXTURE).audit()["simbolos_embutidos"], 1)

    def test_unknown_extra_sheet_sections_are_preserved_by_name(self):
        project = parse_project(FIXTURE)
        self.assertIn("tables", project.sheets[0].other_sections)

    def test_doctype_and_entities_rejected(self):
        prefix = '<!DOCTYPE project [<!ENTITY exploit SYSTEM "file:///etc/passwd">]>'
        with self.assertRaisesRegex(ProjectFormatError, "inseguro"):
            parse_project(prefix + FIXTURE)

    def test_oversize_is_rejected(self):
        with self.assertRaisesRegex(ProjectFormatError, "32 MiB"):
            parse_project(b"A" * (MAX_PROJECT_BYTES + 1))

    def test_invalid_root_is_rejected(self):
        with self.assertRaisesRegex(ProjectFormatError, "raiz"):
            parse_project("<incorrect />")

    def test_invalid_numeric_is_rejected(self):
        with self.assertRaisesRegex(ProjectFormatError, "element.x"):
            parse_project(FIXTURE.replace('x="100"', 'x="infinity"'))

    def test_cli_report_write_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as dirname:
            root = Path(dirname)
            project = root / "fixture.qet"
            project.write_text(FIXTURE, encoding="utf-8")
            output = root / "resultado.json"
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(main(["project-audit", str(project), "-o", str(output)]), 0)
            previous = output.read_bytes()
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(main(["project-audit", str(project), "-o", str(output)]), 1)
            self.assertEqual(output.read_bytes(), previous)


class ActualQETProjects(unittest.TestCase):
    def test_factory_examples_integrity(self):
        dirname = os.environ.get("QET_PROJECT_DIR")
        if not dirname:
            self.skipTest("Defina QET_PROJECT_DIR para verificar os exemplos reais")
        root = Path(dirname)
        expectations = {
            "industrial.qet": (50, 618, 1421, 671, 192, 66),
            "Habitat-Unifilaire.qet": (1, 35, 56, 32, 0, 18),
        }
        for filename, expected in expectations.items():
            with self.subTest(project=filename):
                project = load_project(root / filename)
                audit = project.audit()
                found = tuple(audit[key] for key in (
                    "folhas", "componentes", "terminais", "condutores",
                    "segmentos_de_condutores", "simbolos_embutidos"))
                self.assertEqual(found, expected)
                self.assertEqual(project.integrity_issues(), ())


if __name__ == "__main__":
    unittest.main()

