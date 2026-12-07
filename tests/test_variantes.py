"""Variantes de símbolo: lâmpadas por cor, contatos NA/NF."""
import unittest
from pathlib import Path

from freeeletrotech.library import Biblioteca

BIBLIOTECA = Path('/usr/share/qelectrotech/elements')


class VariantesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BIBLIOTECA.is_dir():
            raise unittest.SkipTest('biblioteca do QElectroTech ausente')
        cls.biblioteca = Biblioteca()

    def test_lampada_por_cor(self):
        lampada = next((s for s in self.biblioteca.simbolos
                        if s.caminho.name == 'lampara-azul.elmt'), None)
        if lampada is None:
            self.skipTest('sem lampara-azul na biblioteca')
        variantes = self.biblioteca.variantes(lampada)
        rotulos = [rotulo for rotulo, _ in variantes]
        self.assertIn('Azul', rotulos)
        self.assertIn('Verde', rotulos)
        chaves = {self.biblioteca._chave_variante(s.caminho.name)[0] for _, s in variantes}
        self.assertEqual(len(chaves), 1, 'variantes devem ser da mesma família')

    def test_contato_na_nf(self):
        contato = next((s for s in self.biblioteca.simbolos
                        if s.caminho.name == 'con_simple.elmt'), None)
        if contato is None:
            self.skipTest('sem con_simple na biblioteca')
        rotulos = [rotulo for rotulo, _ in self.biblioteca.variantes(contato)]
        self.assertIn('NA', rotulos)
        self.assertIn('NF', rotulos)

    def test_simbolo_sem_variante(self):
        simbolo = next((s for s in self.biblioteca.simbolos
                        if s.caminho.name == 'sec_fus1.elmt'), None)
        if simbolo is None:
            self.skipTest('sem sec_fus1 na biblioteca')
        self.assertEqual(self.biblioteca.variantes(simbolo), [])


if __name__ == '__main__':
    unittest.main()
