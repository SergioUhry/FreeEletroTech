"""Fundo de folha a partir de DXF: leitura, gravação, renderização e remoção."""
import tempfile
import unittest
from pathlib import Path

from freeeletrotech.dxf import exportar_dxf
from freeeletrotech.dxf_reader import ler_dxf, limites
from freeeletrotech.editor import EditableProject
from freeeletrotech.library import Biblioteca
from freeeletrotech.schematic import ProjectPreviewer


class FundoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        achados = Biblioteca().pesquisar('disjuntor', limite=1)
        if not achados:
            raise unittest.SkipTest('biblioteca indisponível')
        cls.simbolo = achados[0].caminho

    def _editor(self):
        editor = EditableProject(EditableProject.novo_projeto('Fundo', 'Comando'))
        editor.add_component(0, self.simbolo, 120, 120, identificacao='-Q1')
        return editor

    def test_round_trip_dxf(self):
        editor = self._editor()
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / 'esquema.dxf'
            exportar_dxf(ProjectPreviewer(editor.data), destino)
            tracos = ler_dxf(destino)
        self.assertGreater(len(tracos), 10)
        xmin, ymin, xmax, ymax = limites(tracos)
        self.assertGreater(xmax - xmin, 500)
        self.assertGreater(ymax - ymin, 300)

    def test_gravar_ler_e_renderizar_fundo(self):
        editor = self._editor()
        tracos = [[(0, 0), (100, 0), (100, 50)], [(10, 10), (90, 40)]]
        self.assertEqual(editor.set_background(0, tracos), 2)
        self.assertEqual(len(editor.background(0)), 2)
        svg = ProjectPreviewer(editor.data).render_sheet(0, grade=False).svg
        self.assertIn('id="fundo"', svg)
        self.assertEqual(svg.count('#9ca3af'), 2)
        # persiste ao salvar
        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / 'fundo.qet'
            editor.save_copy(alvo)
            relido = EditableProject.open(alvo)
        self.assertEqual(len(relido.background(0)), 2)

    def test_remover_fundo(self):
        editor = self._editor()
        editor.set_background(0, [[(0, 0), (10, 10)]])
        self.assertTrue(editor.clear_background(0))
        self.assertFalse(editor.clear_background(0))
        self.assertEqual(editor.background(0), [])

    def test_fundo_vazio_e_recusado(self):
        editor = self._editor()
        with self.assertRaises(Exception):
            editor.set_background(0, [])


if __name__ == '__main__':
    unittest.main()


class FundoImagemTests(unittest.TestCase):
    """Fundo por imagem (planta em PNG/PDF convertido)."""

    @classmethod
    def setUpClass(cls):
        achados = Biblioteca().pesquisar('disjuntor', limite=1)
        if not achados:
            raise unittest.SkipTest('biblioteca indisponível')
        cls.simbolo = achados[0].caminho
        # PNG 2x2 válido, gerado à mão
        import struct
        import zlib
        largura = altura = 2
        linhas = b''.join(b'\x00' + b'\xff\x00\x00' * largura for _ in range(altura))

        def bloco(tipo, dados):
            return (struct.pack('>I', len(dados)) + tipo + dados
                    + struct.pack('>I', zlib.crc32(tipo + dados) & 0xffffffff))

        cls.png = (b'\x89PNG\r\n\x1a\n'
                   + bloco(b'IHDR', struct.pack('>IIBBBBB', largura, altura, 8, 2, 0, 0, 0))
                   + bloco(b'IDAT', zlib.compress(linhas))
                   + bloco(b'IEND', b''))

    def _editor(self):
        editor = EditableProject(EditableProject.novo_projeto('Planta', 'Folha 1'))
        editor.add_component(0, self.simbolo, 200, 200, identificacao='-H1')
        return editor

    def test_gravar_ler_e_renderizar(self):
        editor = self._editor()
        info = editor.set_background_image(0, self.png, 'png', 800, 400)
        self.assertEqual(info['formato'], 'png')
        self.assertEqual(info['dados'], self.png)
        relida = editor.background_image(0)
        self.assertEqual(relida['dados'], self.png)
        self.assertAlmostEqual(relida['largura'], 800)
        svg = ProjectPreviewer(editor.data).render_sheet(0, grade=False).svg
        self.assertIn('data:image/png;base64', svg)

    def test_persistencia_e_remocao(self):
        editor = self._editor()
        editor.set_background_image(0, self.png, 'png', 400, 200)
        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / 'img.qet'
            editor.save_copy(alvo)
            relido = EditableProject.open(alvo)
        self.assertEqual(relido.background_image(0)['dados'], self.png)
        self.assertTrue(relido.clear_background(0))
        self.assertIsNone(relido.background_image(0))

    def test_formato_invalido(self):
        editor = self._editor()
        with self.assertRaises(Exception):
            editor.set_background_image(0, b'x', 'tiff', 10, 10)
