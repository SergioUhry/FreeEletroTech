"""Tests for the first safe editing milestone, no Qt or FreeCAD required."""
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from freeeletrotech.editor import EditableProject, EditError

WIRED = b'''<?xml version="1.0" encoding="UTF-8"?>
<project title="Rede" version="0.80"><diagram title="Comando"><elements>
<element x="20" y="30" orientation="0" type="embed://a"><terminals><terminal id="a1" x="0" y="0"/></terminals></element>
<element x="200" y="30" orientation="0" type="embed://b"><terminals><terminal id="b1" x="0" y="0"/></terminals></element>
</elements><conductors><conductor terminal1="a1" terminal2="b1"><segment orientation="horizontal" length="180"/></conductor></conductors></diagram></project>'''

SAMPLE = b'''<?xml version="1.0" encoding="UTF-8"?>
<project title="Teste" version="0.80"><diagram title="Comando"><elements>
<element x="20" y="30" orientation="0" type="embed://a"><terminals><terminal id="t0" x="0" y="0"/></terminals><dynamic_texts><dynamic_elmt_text><text>KM1</text></dynamic_elmt_text></dynamic_texts><unknown preserve="yes" /></element>
<element x="100" y="80" orientation="0" type="embed://b"><terminals><terminal id="t1" x="0" y="0"/></terminals></element>
</elements><conductors><conductor terminal1="t1" terminal2="t1"/></conductors><custom>preservar</custom></diagram></project>'''


class EditorTests(unittest.TestCase):
    def test_move_unwired_and_undo(self):
        editor = EditableProject(SAMPLE)
        self.assertFalse(editor.component_has_wires(0, 0))
        editor.move_component(0, 0, 55, 65)
        self.assertEqual(editor.project.sheets[0].components[0].x, 55)
        self.assertTrue(editor.dirty)
        editor.undo()
        self.assertEqual(editor.project.sheets[0].components[0].x, 20)
        self.assertFalse(editor.dirty)

    def test_exact_position_redo_and_new_edit_clears_redo(self):
        editor = EditableProject(SAMPLE)
        self.assertEqual(editor.component_position(0, 0), (20, 30))
        editor.move_component(0, 0, 123.5, 77.25)
        self.assertEqual(editor.component_position(0, 0), (123.5, 77.25))
        self.assertFalse(editor.can_redo)
        editor.undo()
        self.assertTrue(editor.can_redo)
        self.assertEqual(editor.component_position(0, 0), (20, 30))
        editor.redo()
        self.assertTrue(editor.dirty)
        self.assertEqual(editor.component_position(0, 0), (123.5, 77.25))
        editor.undo()
        editor.set_text(0, 0, 0, 'KM3')
        self.assertFalse(editor.can_redo)
        with self.assertRaises(EditError):
            editor.redo()

    def test_repeated_undo_redo_preserves_original_and_unrecognized_xml(self):
        editor = EditableProject(SAMPLE)
        editor.move_component(0, 0, 80, 100)
        editor.rotate_component(0, 0)
        editor.set_text(0, 0, 0, 'KM2')
        for _ in range(3):
            editor.undo()
        self.assertFalse(editor.dirty)
        for _ in range(3):
            editor.redo()
        self.assertTrue(editor.dirty)
        root = ET.fromstring(editor.data)
        element = root.find('./diagram/elements/element')
        self.assertEqual(element.find('unknown').get('preserve'), 'yes')
        self.assertEqual(element.get('x'), '80')
        self.assertEqual(element.get('orientation'), '1')
        self.assertEqual(element.find('./dynamic_texts/dynamic_elmt_text/text').text, 'KM2')

    def _wire_points(self, editor):
        """Reconstrói os pontos do condutor a partir dos segmentos gravados."""
        root = ET.fromstring(editor.data)
        wire = root.find('./diagram/conductors/conductor')
        positions = {}
        for component in root.findall('./diagram/elements/element'):
            cx, cy = float(component.get('x', 0)), float(component.get('y', 0))
            for terminal in component.findall('./terminals/terminal'):
                positions[terminal.get('id')] = (cx + float(terminal.get('x', 0)),
                                                 cy + float(terminal.get('y', 0)))
        x, y = positions[wire.get('terminal1')]
        points = [(x, y)]
        for segment in wire.findall('segment'):
            length = float(segment.get('length'))
            if segment.get('orientation') == 'horizontal':
                x += length
            else:
                y += length
            points.append((x, y))
        return points, positions

    def test_move_connected_component_reroutes_wire_and_keeps_far_end(self):
        editor = EditableProject(WIRED)
        self.assertTrue(editor.component_has_wires(0, 1))
        editor.move_component(0, 1, 200, 130)
        points, positions = self._wire_points(editor)
        self.assertEqual(positions['a1'], (20, 30))          # ponta fixa não se mexe
        self.assertEqual(positions['b1'], (200, 130))
        self.assertEqual(points[0], (20, 30))
        self.assertEqual(points[-1], (200, 130))             # fio acompanhou o terminal
        for a, b in zip(points, points[1:]):                 # continua ortogonal
            self.assertTrue(abs(a[0] - b[0]) < 1e-9 or abs(a[1] - b[1]) < 1e-9)

    def test_move_start_terminal_keeps_wire_connected(self):
        editor = EditableProject(WIRED)
        editor.move_component(0, 0, 20, 130)
        points, positions = self._wire_points(editor)
        self.assertEqual(positions['a1'], (20, 130))
        self.assertEqual(points[0], (20, 130))
        self.assertEqual(points[-1], positions['b1'])
        for a, b in zip(points, points[1:]):
            self.assertTrue(abs(a[0] - b[0]) < 1e-9 or abs(a[1] - b[1]) < 1e-9)

    def test_rotate_connected_component_rotates_terminals_and_keeps_wire(self):
        editor = EditableProject(WIRED)
        editor.rotate_component(0, 0)
        root = ET.fromstring(editor.data)
        component = root.find('./diagram/elements/element')
        self.assertEqual(component.get('orientation'), '1')
        points, positions = self._wire_points(editor)
        self.assertEqual(points[0], positions['a1'])
        self.assertEqual(points[-1], positions['b1'])

    def test_undo_restores_wire_geometry(self):
        editor = EditableProject(WIRED)
        original = editor.data
        editor.move_component(0, 1, 260, 90)
        self.assertNotEqual(editor.data, original)
        editor.undo()
        self.assertEqual(editor.data, original)

    def test_text_and_rotation_and_preserve_unknown(self):
        editor = EditableProject(SAMPLE)
        editor.set_text(0, 0, 0, 'KM2')
        editor.rotate_component(0, 0)
        root = ET.fromstring(editor.data)
        component = root.find('./diagram/elements/element')
        self.assertEqual(component.find('./dynamic_texts/dynamic_elmt_text/text').text, 'KM2')
        self.assertEqual(component.get('orientation'), '1')
        self.assertEqual(component.find('unknown').get('preserve'), 'yes')
        self.assertEqual(root.find('./diagram/custom').text, 'preservar')

    def test_save_copy_does_not_overwrite_original_or_existing(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / 'original.qet'
            original.write_bytes(SAMPLE)
            editor = EditableProject.open(original)
            editor.set_text(0, 0, 0, 'K1')
            with self.assertRaises(EditError):
                editor.save_copy(original)
            output = Path(folder) / 'copia.qet'
            editor.save_copy(output)
            self.assertEqual(original.read_bytes(), SAMPLE)
            self.assertIn(b'K1', output.read_bytes())
            with self.assertRaises(FileExistsError):
                editor.save_copy(output)

    def test_no_dtd_or_bad_field(self):
        with self.assertRaises(ValueError):
            EditableProject(b'<!DOCTYPE project><project/>')
        editor = EditableProject(SAMPLE)
        with self.assertRaises(EditError):
            editor.set_text(0, 0, 3, 'teste')
        with self.assertRaises(EditError):
            editor.set_text(0, 0, 0, 'X' * 501)


    def test_rotacao_nao_move_terminais_gravados_e_refaz_os_fios(self):
        fonte = (b'<?xml version="1.0" encoding="UTF-8"?><project title="R" version="0.80">'
                 b'<diagram title="F"><elements>'
                 b'<element x="100" y="100" orientation="0" type="embed://a"><terminals>'
                 b'<terminal id="a1" x="10" y="0"/><terminal id="a2" x="0" y="20"/>'
                 b'</terminals></element>'
                 b'<element x="300" y="100" orientation="0" type="embed://b"><terminals>'
                 b'<terminal id="b1" x="0" y="0"/></terminals></element>'
                 b'</elements><conductors><conductor terminal1="a1" terminal2="b1">'
                 b'<segment orientation="horizontal" length="190"/>'
                 b'<segment orientation="vertical" length="0"/></conductor></conductors>'
                 b'</diagram></project>')
        editor = EditableProject(fonte)
        antes = ET.fromstring(editor.data).findall('diagram')[0].findall('./elements/element')[0]
        terminais_antes = [(t.get('x'), t.get('y')) for t in antes.findall('./terminals/terminal')]
        pontos_antes = editor.conductor_points(0, 0)
        editor.rotate_component(0, 0)
        root = ET.fromstring(editor.data)
        elemento = root.findall('diagram')[0].findall('./elements/element')[0]
        self.assertEqual(elemento.get('orientation'), '1')
        # o arquivo mantém o terminal no referencial do símbolo (padrão QET)
        terminais_depois = [(t.get('x'), t.get('y')) for t in elemento.findall('./terminals/terminal')]
        self.assertEqual(terminais_antes, terminais_depois)
        # mas a ponta do fio acompanha a posição girada
        pontos_depois = editor.conductor_points(0, 0)
        self.assertNotEqual(pontos_antes[0], pontos_depois[0])
        self.assertEqual(pontos_depois[-1], pontos_antes[-1])


if __name__ == '__main__':
    unittest.main()
