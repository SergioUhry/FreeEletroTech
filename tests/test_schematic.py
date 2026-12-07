"""Experimental SVG sheet viewer: embedded symbols and routed connections."""

from __future__ import annotations

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
import os
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from freeeletrotech.__main__ import main
from freeeletrotech.schematic import ProjectPreviewer
from freeeletrotech.project import ProjectFormatError


SAMPLE = '''<project title="Comando" version="0.80">
<diagram title="Partida" cols="3" colsize="100" height="250">
  <elements>
    <element x="100" y="100" orientation="1" type="embed://import/relé.elmt">
      <terminals><terminal id="0" x="0" y="0" orientation="1" /></terminals>
    </element>
    <element x="180" y="100" orientation="0" type="embed://import/relé.elmt">
      <terminals><terminal id="1" uuid="{1}" x="0" y="0" orientation="3" /></terminals>
    </element>
  </elements>
  <conductors><conductor terminal1="0" terminal2="{1}">
    <segment orientation="horizontal" length="80" />
  </conductor></conductors>
</diagram>
<collection><category name="import"><element name="relé.elmt">
  <definition width="40" height="30" hotspot_x="20" hotspot_y="15" version="0.80" type="element">
    <names><name lang="pt">Relé</name></names>
    <description><rect x="-10" y="-8" width="20" height="16" />
      <terminal x="-10" y="0" orientation="w" />
    </description>
  </definition>
</element></category></collection></project>'''


class SheetSvgTests(unittest.TestCase):
    def test_embed_symbol_position_rotation_and_shapes(self):
        reader = ProjectPreviewer(SAMPLE.encode("utf-8"))
        preview = reader.render_sheet(0, carimbo=False)
        self.assertEqual((preview.symbol_count, preview.wire_count), (2, 1))
        self.assertEqual(preview.warning_counts, {})
        # o desenho é deslocado pelo hotspot (20,15) do símbolo de teste
        self.assertIn("translate(80 85) rotate(90)", preview.svg)
        self.assertIn("translate(160 85) rotate(0)", preview.svg)
        self.assertIn('points="100,100 180,100 180,100"', preview.svg)
        root = ET.fromstring(preview.svg)
        # fundo + moldura (borda + área útil) + 2 símbolos
        rects = root.findall(".//{http://www.w3.org/2000/svg}rect")
        self.assertEqual(len(rects), 5)
        self.assertIsNotNone(root.find("./{http://www.w3.org/2000/svg}g[@id='gradeQET']"))
        moldura = root.find("./{http://www.w3.org/2000/svg}g[@id='moldura']")
        self.assertIsNotNone(moldura)
        pontilhado = [r for r in moldura.findall("{http://www.w3.org/2000/svg}rect")
                      if r.get("stroke-dasharray") == "2 2"]
        self.assertEqual(len(pontilhado), 1)
        # margem = (altura - linhas*rowsize)/2 (10 nas folhas A4 padrão do QET)
        self.assertGreater(float(pontilhado[0].get("y")), 0.0)
        self.assertLessEqual(float(pontilhado[0].get("y")), 10.0)
        self.assertAlmostEqual(float(pontilhado[0].get("width")),
                               float(root.get("width")) - 1.0, places=3)

    def test_carimbo_com_dados_da_folha(self):
        preview = ProjectPreviewer(SAMPLE.encode()).render_sheet(0)
        root = ET.fromstring(preview.svg)
        carimbo = root.find("./{http://www.w3.org/2000/svg}g[@id='carimbo']")
        self.assertIsNotNone(carimbo)
        textos = " ".join(t.text or "" for t in carimbo.findall(
            "{http://www.w3.org/2000/svg}text"))
        self.assertIn("Folha", textos)
        sem = ProjectPreviewer(SAMPLE.encode()).render_sheet(0, carimbo=False)
        self.assertNotIn("id=\"carimbo\"", sem.svg)

    def test_grade_pontilhada_opcional(self):
        with_grid = ProjectPreviewer(SAMPLE.encode()).render_sheet(0).svg
        sem_grid = ProjectPreviewer(SAMPLE.encode()).render_sheet(0, grade=False).svg
        self.assertIn('id="gradeQET"', with_grid)
        self.assertNotIn('id="gradeQET"', sem_grid)

    def test_nonexistent_symbol_is_explicitly_reported(self):
        missing = SAMPLE.replace("embed://import/relé.elmt", "embed://import/faltando.elmt")
        preview = ProjectPreviewer(missing.encode()).render_sheet(0)
        self.assertEqual(preview.warning_counts["simbolo_nao_resolvido"], 2)
        self.assertEqual(preview.symbol_count, 2)

    def test_unrouted_wire_is_orthogonal_and_marked_estimated(self):
        xml = SAMPLE.replace("y=\"100\" orientation=\"0\"", "y=\"130\" orientation=\"0\"")
        xml = xml.replace('<segment orientation="horizontal" length="80" />', "")
        page = ProjectPreviewer(xml.encode()).render_sheet(0)
        self.assertEqual(page.warning_counts["percurso_sem_segmentos_estimado"], 1)
        self.assertIn('points="100,100 100,115 180,115 180,130"', page.svg)

    def test_different_segment_endpoint_is_not_silently_discarded(self):
        mismatch = SAMPLE.replace('length="80"', 'length="70"')
        page = ProjectPreviewer(mismatch.encode()).render_sheet(0)
        self.assertEqual(page.warning_counts["percurso_reconciliado"], 1)
        self.assertIn('points="100,100 170,100 180,100"', page.svg)

    def test_unknown_symbol_tag_from_symbols_is_not_executed(self):
        invalid = SAMPLE.replace('<rect x=', '<unknown x=')
        page = ProjectPreviewer(invalid.encode()).render_sheet(0)
        self.assertEqual(page.warning_counts["primitiva_nao_suportada:unknown"], 2)

    def test_missing_and_invalid_page_index(self):
        reader = ProjectPreviewer(SAMPLE.encode())
        for index in (-1, 1):
            with self.subTest(index=index), self.assertRaises(IndexError):
                reader.render_sheet(index)

    def test_malformed_xml_rejected_before_building_view(self):
        with self.assertRaises(ProjectFormatError):
            ProjectPreviewer(b'<!DOCTYPE project><project />')

    def test_cli_preview_does_not_overwrite_existing_file(self):
        with tempfile.TemporaryDirectory() as dirname:
            root = Path(dirname)
            source = root / "fixture.qet"
            source.write_text(SAMPLE, encoding="utf-8")
            output = root / "visao.svg"
            args = ["project-preview", str(source), "--sheet", "0", "--output", str(output)]
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(main(args), 0)
                original = output.read_bytes()
                self.assertEqual(main(args), 1)
            self.assertEqual(output.read_bytes(), original)

    def test_parser_and_gui_module_can_import_without_pyside(self):
        import freeeletrotech.freecad_gui as gui
        self.assertTrue(callable(gui.show_viewer))

    def test_freecad_initgui_registers_workbench_and_open_command(self):
        base = Path(__file__).resolve().parent.parent
        init_file = base / "InitGui.py"
        if not init_file.exists():
            init_file = base / "freecad_mod" / "FreeEletroTech" / "InitGui.py"

        class FakeWorkbench:
            def appendToolbar(self, caption, commands):
                self.toolbar = caption, commands

            def appendMenu(self, caption, commands):
                self.menu = caption, commands

        class FakeGui:
            def __init__(self):
                self.workbench = None
                self.commands = {}

            def addWorkbench(self, workbench):
                self.workbench = workbench

            def addCommand(self, name, command):
                self.commands[name] = command

        fake = FakeGui()
        from types import SimpleNamespace
        app = SimpleNamespace(getUserAppDataDir=lambda: "/tmp/freecad-test/")
        with patch.dict(sys.modules, {"FreeCADGui": fake, "FreeCAD": app}):
            runpy.run_path(str(init_file), init_globals={"Workbench": FakeWorkbench})
            self.assertEqual(fake.workbench.GetClassName(), "Gui::PythonWorkbench")
            fake.workbench.Initialize()
        command = fake.commands["FreeEletroTech_AbrirQET"]
        self.assertTrue(command.IsActive())
        self.assertTrue(command.GetResources()["Pixmap"].endswith("freeeletrotech.svg"))
        self.assertEqual(fake.workbench.toolbar[1],
                         ["FreeEletroTech_AbrirQET", "FreeEletroTech_ExportarPDF",
                          "FreeEletroTech_ExportarCSV"])


class ActualSchematics(unittest.TestCase):
    def test_original_sample_projects_have_no_missing_embedded_symbols(self):
        sample_dir = os.environ.get("QET_PROJECT_DIR")
        if not sample_dir:
            self.skipTest("Defina QET_PROJECT_DIR para verificar os exemplos reais")
        for file_name in ("industrial.qet", "Habitat-Unifilaire.qet"):
            with self.subTest(project=file_name):
                reader = ProjectPreviewer.open(Path(sample_dir) / file_name)
                total = 0
                for index in range(len(reader.project.sheets)):
                    page = reader.render_sheet(index)
                    ET.fromstring(page.svg)
                    self.assertNotIn("simbolo_nao_resolvido", page.warning_counts)
                    total += page.symbol_count
                self.assertEqual(total, sum(len(sheet.components) for sheet in reader.project.sheets))


if __name__ == "__main__":
    unittest.main()

class RotulosECamposAutomaticosTests(unittest.TestCase):
    """Defeitos encontrados no projeto de comando de ponta a ponta."""

    def test_campo_automatico_nao_desenha_texto_de_exemplo(self):
        from freeeletrotech.qet import parse_element
        from freeeletrotech.svg import render_preview

        # símbolo com campo automático (text_from != UserText) contendo "-F1"
        xml = b"""<definition width="20" height="40" hotspot_x="10" hotspot_y="20" version="0.4">
            <uuid uuid="{00000000-0000-0000-0000-000000000001}"/>
            <names><name lang="pt">Fusivel</name></names>
            <description>
                <line x1="0" y1="-10" x2="0" y2="10"/>
                <dynamic_text x="10" y="-17.5" text_from="ElementInfo" rotation="0">
                    <text>-F1</text>
                </dynamic_text>
            </description>
        </definition>"""
        elemento = parse_element(xml)
        preview = render_preview(elemento)
        self.assertNotIn('-F1', preview.svg,
                         'texto de exemplo de campo automático não deve ser desenhado')
        com_placeholders = render_preview(elemento, show_placeholders=True)
        self.assertIn('-F1', com_placeholders.svg)

