import tempfile, unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from freeeletrotech.editor import EditableProject, EditError
from freeeletrotech.library import Biblioteca
from freeeletrotech.project import parse_project
from freeeletrotech.schematic import ProjectPreviewer

class JunctionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        b = Biblioteca()
        cls.simbolo = None
        for s in b.simbolos:
            from freeeletrotech.qet import load_element
            try:
                if len(load_element(s.caminho).terminals) == 2:
                    cls.simbolo = s; break
            except Exception:
                continue
        if cls.simbolo is None:
            raise unittest.SkipTest('biblioteca indisponível')

    def _projeto(self):
        return EditableProject(EditableProject.novo_projeto('Derivação', 'Folha 1'))

    def _ids(self, ed, comp):
        raiz = ET.fromstring(ed.data)
        el = raiz.findall('diagram')[0].findall('./elements/element')[comp]
        return [t.get('id') for t in el.findall('./terminals/terminal')]

    def test_criar_juncao_embute_simbolo(self):
        ed = self._projeto()
        indice, ids = ed.add_junction(0, 200, 200)
        self.assertEqual(set(ids), {'n', 'e', 's', 'w'})
        raiz = ET.fromstring(ed.data)
        el = raiz.findall('diagram')[0].findall('./elements/element')[indice]
        self.assertTrue(el.get('type').endswith('uhry_junction.elmt'))
        self.assertEqual(len(el.findall('./terminals/terminal')), 4)
        nomes = [e.get('name') for e in raiz.findall('./collection/category/element')]
        self.assertIn('uhry_junction.elmt', nomes)

    def test_derivacao_cria_t_e_preserva_terminais(self):
        ed = self._projeto()
        a = ed.add_component(0, self.simbolo.caminho, 100, 200)
        b = ed.add_component(0, self.simbolo.caminho, 400, 200)
        c = ed.add_component(0, self.simbolo.caminho, 200, 400)
        ta, tb, tc = self._ids(ed, a)[0], self._ids(ed, b)[0], self._ids(ed, c)[0]
        ed.add_conductor(0, ta, tb)
        pontos = ed.conductor_points(0, 0)
        meio = pontos[len(pontos) // 2]
        ed.add_derivation(0, 0, meio, tc)
        auditoria = parse_project(ed.data).audit()
        self.assertEqual(auditoria['condutores'], 3)   # 2 do split + 1 do ramo
        self.assertEqual(auditoria['componentes'], 4)  # 3 símbolos + junção
        self.assertTrue(auditoria['conexoes_locais_validas'], auditoria['problemas_por_tipo'])
        # o ramo novo liga o terminal de origem a um terminal da junção
        raiz = ET.fromstring(ed.data)
        condutores = raiz.findall('diagram')[0].findall('./conductors/conductor')
        pontas = {c.get('terminal1') for c in condutores} | {c.get('terminal2') for c in condutores}
        self.assertIn(tc, pontas)

    def test_derivacao_desfaz_em_um_passo(self):
        ed = self._projeto()
        a = ed.add_component(0, self.simbolo.caminho, 100, 200)
        b = ed.add_component(0, self.simbolo.caminho, 400, 200)
        c = ed.add_component(0, self.simbolo.caminho, 200, 400)
        ta, tb, tc = self._ids(ed, a)[0], self._ids(ed, b)[0], self._ids(ed, c)[0]
        ed.add_conductor(0, ta, tb)
        antes = parse_project(ed.data).audit()['condutores']
        # usa um ponto do próprio caminho (o símbolo escolhido muda a geometria)
        pontos = ed.conductor_points(0, 0)
        ed.add_derivation(0, 0, pontos[len(pontos) // 2], tc)
        ed.undo()
        self.assertEqual(parse_project(ed.data).audit()['condutores'], antes)

    def test_derivacao_precisa_estar_perto_do_fio(self):
        ed = self._projeto()
        a = ed.add_component(0, self.simbolo.caminho, 100, 200)
        b = ed.add_component(0, self.simbolo.caminho, 400, 200)
        c = ed.add_component(0, self.simbolo.caminho, 200, 400)
        ta, tb, tc = self._ids(ed, a)[0], self._ids(ed, b)[0], self._ids(ed, c)[0]
        ed.add_conductor(0, ta, tb)
        with self.assertRaises(EditError):
            ed.add_derivation(0, 0, (250, 900), tc)

if __name__ == '__main__':
    unittest.main()
