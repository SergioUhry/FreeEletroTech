"""Favoritos da biblioteca (persistência em disco)."""
import tempfile
import unittest
from pathlib import Path

from freeeletrotech.favorites import Favoritos


class FavoritosTests(unittest.TestCase):
    def test_alternar_e_persistir(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / 'fav.json'
            favoritos = Favoritos(arquivo)
            self.assertEqual(len(favoritos), 0)
            self.assertTrue(favoritos.alternar('/simbolos/a.elmt'))
            self.assertIn('/simbolos/a.elmt', favoritos)
            self.assertEqual(len(favoritos), 1)
            outro = Favoritos(arquivo)
            self.assertEqual(outro.caminhos(), ['/simbolos/a.elmt'])
            self.assertFalse(favoritos.alternar('/simbolos/a.elmt'))
            self.assertEqual(len(Favoritos(arquivo)), 0)

    def test_arquivo_corrompido_nao_quebra(self):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / 'fav.json'
            arquivo.write_text('isto não é json', encoding='utf-8')
            favoritos = Favoritos(arquivo)
            self.assertEqual(len(favoritos), 0)
            self.assertTrue(favoritos.alternar('/x.elmt'))

    def test_limpar(self):
        with tempfile.TemporaryDirectory() as pasta:
            favoritos = Favoritos(Path(pasta) / 'f.json')
            favoritos.alternar('/a.elmt')
            favoritos.alternar('/b.elmt')
            favoritos.limpar()
            self.assertEqual(len(Favoritos(Path(pasta) / 'f.json')), 0)


if __name__ == '__main__':
    unittest.main()
