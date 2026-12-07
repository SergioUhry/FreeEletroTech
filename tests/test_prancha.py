"""Prancha do TechDraw: montagem do documento com uma página por folha."""
import tempfile
import unittest
from pathlib import Path

from freeeletrotech import printsheet
from freeeletrotech.editor import EditableProject
from freeeletrotech.library import Biblioteca
from freeeletrotech.schematic import ProjectPreviewer


class PranchaTests(unittest.TestCase):
    def test_montar_paginas(self):
        if not printsheet.disponivel():
            self.skipTest('FreeCAD/TechDraw indisponível')
        simbolo = Biblioteca().pesquisar('disjuntor', limite=1)[0].caminho
        editor = EditableProject(EditableProject.novo_projeto('Prancha', 'Comando'))
        editor.add_component(0, simbolo, 120, 120, identificacao='-Q1')
        segunda = editor.add_sheet('Potência')
        editor.add_component(segunda, simbolo, 200, 200, identificacao='-Q2')
        previewer = ProjectPreviewer(editor.data)
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / 'prancha.FCStd'
            printsheet.montar(previewer, [0, 1], escala=0.5, caminho=destino)
            self.assertTrue(destino.is_file())

            import FreeCAD
            documento = FreeCAD.openDocument(str(destino))
            try:
                paginas = [o for o in documento.Objects
                           if o.TypeId == 'TechDraw::DrawPage']
                desenhos = [o for o in documento.Objects
                            if o.TypeId == 'TechDraw::DrawViewSymbol']
                self.assertEqual(len(paginas), 2)
                self.assertEqual(len(desenhos), 2)
                self.assertAlmostEqual(float(desenhos[0].Scale), 0.5)
                self.assertTrue(desenhos[0].Symbol.strip().startswith('<svg'))
            finally:
                FreeCAD.closeDocument(documento.Name)

    def test_folha_fora_do_intervalo(self):
        if not printsheet.disponivel():
            self.skipTest('FreeCAD/TechDraw indisponível')
        editor = EditableProject(EditableProject.novo_projeto('X', 'F'))
        with self.assertRaises(ValueError):
            printsheet.montar(ProjectPreviewer(editor.data), [5])


if __name__ == '__main__':
    unittest.main()
