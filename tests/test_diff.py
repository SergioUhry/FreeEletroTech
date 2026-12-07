"""Comparação entre versões do projeto."""
import unittest

from freeeletrotech.diff import comparar
from freeeletrotech.editor import EditableProject
from freeeletrotech.library import Biblioteca


class DiffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        achados = Biblioteca().pesquisar('disjuntor', limite=1)
        if not achados:
            raise unittest.SkipTest('biblioteca indisponível')
        cls.simbolo = achados[0].caminho

    def _base(self):
        editor = EditableProject(EditableProject.novo_projeto('Revisão', 'Comando'))
        editor.add_component(0, self.simbolo, 100, 100, identificacao='-Q1')
        editor.add_component(0, self.simbolo, 300, 300, identificacao='-Q2')
        return editor

    def test_sem_diferenca(self):
        editor = self._base()
        diferenca = comparar(editor.data, editor.data)
        self.assertTrue(diferenca.vazio())
        self.assertEqual(diferenca.texto(), 'Nenhuma diferença encontrada.')

    def test_identificacao_e_posicao(self):
        editor = self._base()
        antes = editor.data
        editor.set_identification(0, 0, '-Q10')
        editor.move_component(0, 1, 340, 320)
        diferenca = comparar(antes, editor.data)
        texto = diferenca.texto()
        self.assertIn('-Q1', texto)
        self.assertIn('-Q10', texto)
        self.assertIn('posição', texto)

    def test_adicionado_e_removido(self):
        editor = self._base()
        antes = editor.data
        editor.delete_component(0, 1)
        editor.add_component(0, self.simbolo, 500, 100, identificacao='-Q3')
        diferenca = comparar(antes, editor.data)
        tipos = {m.tipo for m in diferenca.mudancas}
        self.assertIn('adicionado', tipos)
        self.assertIn('removido', tipos)

    def test_folha_e_cabo(self):
        editor = self._base()
        antes = editor.data
        editor.add_sheet('Potência')
        editor.add_component(1, self.simbolo, 200, 200, identificacao='-Q9')
        diferenca = comparar(antes, editor.data)
        categorias = {m.categoria for m in diferenca.mudancas}
        self.assertIn('folha', categorias)
        self.assertIn('componente', categorias)


if __name__ == '__main__':
    unittest.main()
