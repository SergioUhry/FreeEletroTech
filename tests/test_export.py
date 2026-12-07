"""Testes da exportação (CSV e PDF) sem depender do Qt/FreeCAD."""
import shutil
import tempfile
import unittest
from pathlib import Path

from freeeletrotech.export import ExportError, exportar_lista, exportar_pdf
from freeeletrotech.schematic import ProjectPreviewer

PROJETO = b'''<?xml version="1.0" encoding="UTF-8"?>
<project title="Export" version="0.80"><diagram title="Folha 1" cols="4" colsize="60"
 rows="2" rowsize="80" height="180"><elements>
<element x="20" y="30" orientation="0" type="embed://import/lamp.elmt">
  <terminals><terminal id="a1" x="0" y="0"/></terminals>
  <dynamic_texts><dynamic_elmt_text><text>H1 - Led Teto</text></dynamic_elmt_text></dynamic_texts>
</element>
<element x="120" y="30" orientation="0" type="embed://import/breaker.elmt">
  <terminals><terminal id="b1" x="0" y="0"/></terminals>
  <dynamic_texts><dynamic_elmt_text><text>Q1 - Disjuntor</text></dynamic_elmt_text></dynamic_texts>
</element>
</elements><conductors><conductor terminal1="a1" terminal2="b1">
<segment orientation="horizontal" length="100"/></conductor></conductors></diagram></project>'''


class ExportTests(unittest.TestCase):
    def test_csv_lists_components_with_identification(self):
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / 'lista.csv'
            caminho, linhas = exportar_lista(PROJETO, destino)
            self.assertEqual(linhas, 2)
            texto = caminho.read_text(encoding='utf-8')
            self.assertIn('folha;indice;simbolo;identificacao', texto)
            self.assertIn('1;1;lamp.elmt;H1 - Led Teto', texto)
            self.assertIn('1;2;breaker.elmt;Q1 - Disjuntor', texto)

    def test_csv_and_pdf_never_overwrite(self):
        with tempfile.TemporaryDirectory() as pasta:
            existente = Path(pasta) / 'lista.csv'
            existente.write_text('meu trabalho', encoding='utf-8')
            with self.assertRaises(ExportError):
                exportar_lista(PROJETO, existente)
            self.assertEqual(existente.read_text(encoding='utf-8'), 'meu trabalho')

    def test_csv_rejects_wrong_extension(self):
        with tempfile.TemporaryDirectory() as pasta:
            with self.assertRaises(ExportError):
                exportar_lista(PROJETO, Path(pasta) / 'lista.txt')

    @unittest.skipUnless(shutil.which('inkscape') and shutil.which('pdfunite'),
                         'Inkscape/pdfunite não instalados')
    def test_pdf_has_one_page_per_sheet(self):
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / 'folhas.pdf'
            previewer = ProjectPreviewer(PROJETO)
            caminho = exportar_pdf(previewer, destino)
            self.assertTrue(caminho.is_file())
            self.assertGreater(caminho.stat().st_size, 1000)
            self.assertTrue(caminho.read_bytes().startswith(b'%PDF'))

    def test_pdf_rejects_existing_destination(self):
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / 'folhas.pdf'
            destino.write_bytes(b'%PDF-1.4 existente')
            with self.assertRaises(ExportError):
                exportar_pdf(ProjectPreviewer(PROJETO), destino)


class DxfTests(unittest.TestCase):
    def _previewer(self):
        from freeeletrotech.editor import EditableProject
        from freeeletrotech.library import Biblioteca
        from freeeletrotech.schematic import ProjectPreviewer
        simbolo = Biblioteca().pesquisar('disjuntor', limite=1)[0].caminho
        editor = EditableProject(EditableProject.novo_projeto('DXF', 'Comando'))
        editor.add_component(0, simbolo, 120, 120, identificacao='-Q1')
        editor.add_sheet('Potência')
        editor.add_component(1, simbolo, 200, 200, identificacao='-Q2')
        return ProjectPreviewer(editor.data)

    def test_dxf_estrutura(self):
        import tempfile
        from pathlib import Path as _Path
        from freeeletrotech.dxf import exportar_dxf
        with tempfile.TemporaryDirectory() as pasta:
            destino = _Path(pasta) / 'esquema.dxf'
            alvo, entidades = exportar_dxf(self._previewer(), destino)
            texto = alvo.read_text(encoding='latin-1')
        self.assertGreater(entidades, 20)
        self.assertIn('SECTION', texto)
        self.assertIn('ENTITIES', texto)
        self.assertIn('AC1009', texto)
        self.assertIn('$INSUNITS', texto)
        self.assertTrue(texto.rstrip().endswith('EOF'))
        self.assertIn('LINE', texto)
        self.assertIn('TEXT', texto)

    def test_dxf_folha_unica_e_erros(self):
        import tempfile
        from pathlib import Path as _Path
        from freeeletrotech.dxf import exportar_dxf
        with tempfile.TemporaryDirectory() as pasta:
            destino = _Path(pasta) / 'uma.dxf'
            _, entidades = exportar_dxf(self._previewer(), destino, indices=[0])
            self.assertGreater(entidades, 10)
            with self.assertRaises(Exception):
                exportar_dxf(self._previewer(), destino, indices=[0])
            with self.assertRaises(Exception):
                exportar_dxf(self._previewer(), _Path(pasta) / 'x.txt', indices=[0])
            with self.assertRaises(Exception):
                exportar_dxf(self._previewer(), _Path(pasta) / 'y.dxf', indices=[9])


class RelatorioHTMLTests(unittest.TestCase):
    def test_relatorio_tem_secoes_e_tabelas(self):
        import tempfile
        from pathlib import Path as _Path
        from freeeletrotech.editor import EditableProject
        from freeeletrotech.schematic import ProjectPreviewer
        from freeeletrotech.export import exportar_relatorio
        from freeeletrotech.library import Biblioteca

        simbolo = Biblioteca().pesquisar('disjuntor', limite=1)[0].caminho
        editor = EditableProject(EditableProject.novo_projeto('Relatório', 'Folha 1'))
        editor.add_component(0, simbolo, 120, 120, identificacao='-Q1')
        editor.set_titleblock('Uhry', 'Cliente X', 'Sérgio', '1:25')
        with tempfile.TemporaryDirectory() as pasta:
            destino = _Path(pasta) / 'r.html'
            _, fios = exportar_relatorio(ProjectPreviewer(editor.data), destino,
                                         editor=editor)
            texto = destino.read_text(encoding='utf-8')
        for secao in ('Carimbo', 'Verificação', 'Folhas', 'Materiais'):
            self.assertIn(f'<h2>{secao}</h2>', texto)
        self.assertIn('<svg', texto)
        self.assertIn('Cliente X', texto)
        self.assertIn('-Q1', texto)
        self.assertGreaterEqual(fios, 0)
        with self.assertRaises(Exception):
            exportar_relatorio(ProjectPreviewer(editor.data), destino, editor=editor)


class IntervaloEEscalaTests(unittest.TestCase):
    def test_interpretar_folhas(self):
        from freeeletrotech.export import interpretar_folhas
        self.assertEqual(interpretar_folhas('', 3), [0, 1, 2])
        self.assertEqual(interpretar_folhas('todas', 3), [0, 1, 2])
        self.assertEqual(interpretar_folhas('1-2', 5), [0, 1])
        self.assertEqual(interpretar_folhas('3-1', 5), [0, 1, 2])
        self.assertEqual(interpretar_folhas('1,3', 5), [0, 2])
        self.assertEqual(interpretar_folhas('2,2', 5), [1])
        with self.assertRaises(Exception):
            interpretar_folhas('9', 3)

    def test_escala_do_svg(self):
        from freeeletrotech.export import _escalar_svg
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50" width="100" height="50" />'
        metade = _escalar_svg(svg, 0.5)
        self.assertIn('width="50.0000"', metade)
        self.assertIn('height="25.0000"', metade)
        self.assertIn('viewBox="0 0 100 50"', metade)
        self.assertEqual(_escalar_svg(svg, 1.0), svg)


if __name__ == '__main__':
    unittest.main()
