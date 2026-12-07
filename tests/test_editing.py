"""Inserção de símbolos, condutores, exclusão e duplicação (sem Qt/FreeCAD)."""
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from freeeletrotech.editor import EditableProject, EditError
from freeeletrotech.library import BIBLIOTECA_PADRAO, Biblioteca
from freeeletrotech.project import parse_project

PROJETO = b'''<?xml version="1.0" encoding="UTF-8"?>
<project title="Novo" version="0.80"><diagram title="Folha 1" cols="18" colsize="60"
 rows="9" rowsize="80" height="740"><elements/><conductors/></diagram></project>'''


def _simbolo_com_terminais(quantidade=2):
    if not BIBLIOTECA_PADRAO.is_dir():
        return None
    biblioteca = Biblioteca()
    from freeeletrotech.qet import load_element
    for simbolo in biblioteca.simbolos:
        try:
            elemento = load_element(simbolo.caminho)
        except Exception:
            continue
        if len(elemento.terminals) == quantidade:
            return simbolo
    return None


class EditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.simbolo = _simbolo_com_terminais(2)
        if cls.simbolo is None:
            raise unittest.SkipTest('biblioteca do QElectroTech indisponível')

    def _projeto(self):
        return EditableProject(PROJETO)

    def _ids_terminais(self, editor, sheet=0, componente=0):
        root = ET.fromstring(editor.data)
        elemento = root.findall('diagram')[sheet].findall('./elements/element')[componente]
        return [t.get('id') for t in elemento.findall('./terminals/terminal')]

    # ---------- biblioteca ----------
    def test_biblioteca_indexa_e_pesquisa(self):
        biblioteca = Biblioteca()
        self.assertGreater(len(biblioteca.simbolos), 100)
        achados = biblioteca.pesquisar('disjuntor')
        self.assertTrue(achados, 'busca por "disjuntor" não retornou nada')
        self.assertTrue(biblioteca.categorias())

    def test_previa_svg_do_simbolo(self):
        biblioteca = Biblioteca()
        svg = biblioteca.previa_svg(self.simbolo)
        self.assertIn('<svg', svg)

    # ---------- inserção ----------
    def test_inserir_simbolo_cria_elemento_e_embeda_definicao(self):
        editor = self._projeto()
        indice = editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-K1')
        self.assertEqual(indice, 0)
        root = ET.fromstring(editor.data)
        diagrama = root.findall('diagram')[0]
        elemento = diagrama.findall('./elements/element')[0]
        self.assertEqual(elemento.get('x'), '100')
        self.assertEqual(elemento.get('y'), '200')
        self.assertTrue(elemento.get('type', '').startswith('embed://import/'))
        terminais = elemento.findall('./terminals/terminal')
        self.assertEqual(len(terminais), 2)
        # o QET trata id 0 como "sem terminal": os IDs começam em 1
        self.assertEqual([t.get('id') for t in terminais], ['1', '2'])
        # a definição foi embutida no projeto
        # o símbolo é embutido espelhando as pastas da biblioteca
        nomes = [e.get('name') for e in root.iter('element') if e.find('definition') is not None]
        self.assertIn(self.simbolo.caminho.name, nomes)
        # o projeto continua legível pelo analisador
        self.assertEqual(parse_project(editor.data).audit()['componentes'], 1)

    def test_ids_de_terminal_sao_unicos_entre_componentes(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.add_component(0, self.simbolo.caminho, 300, 200)
        ids_a = self._ids_terminais(editor, 0, 0)
        ids_b = self._ids_terminais(editor, 0, 1)
        self.assertFalse(set(ids_a) & set(ids_b))

    # ---------- condutores ----------
    def test_criar_condutor_liga_terminais_e_roteia_ortogonal(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.add_component(0, self.simbolo.caminho, 300, 300)
        a = self._ids_terminais(editor, 0, 0)[0]
        b = self._ids_terminais(editor, 0, 1)[0]
        editor.add_conductor(0, a, b)
        root = ET.fromstring(editor.data)
        condutor = root.findall('diagram')[0].find('./conductors/conductor')
        self.assertEqual({condutor.get('terminal1'), condutor.get('terminal2')}, {a, b})
        segmentos = condutor.findall('segment')
        self.assertTrue(segmentos)
        self.assertTrue(all(s.get('orientation') in ('horizontal', 'vertical')
                            for s in segmentos))
        auditoria = parse_project(editor.data).audit()
        self.assertEqual(auditoria['condutores'], 1)

    def test_condutor_duplicado_e_recusado(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.add_component(0, self.simbolo.caminho, 300, 300)
        a = self._ids_terminais(editor, 0, 0)[0]
        b = self._ids_terminais(editor, 0, 1)[0]
        editor.add_conductor(0, a, b)
        with self.assertRaises(EditError):
            editor.add_conductor(0, a, b)
        with self.assertRaises(EditError):
            editor.add_conductor(0, a, a)

    def test_excluir_condutor(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.add_component(0, self.simbolo.caminho, 300, 300)
        a = self._ids_terminais(editor, 0, 0)[0]
        b = self._ids_terminais(editor, 0, 1)[0]
        editor.add_conductor(0, a, b)
        editor.delete_conductor(0, 0)
        self.assertEqual(parse_project(editor.data).audit()['condutores'], 0)

    def test_editar_tracado_do_condutor(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.add_component(0, self.simbolo.caminho, 400, 300)
        a = self._ids_terminais(editor, 0, 0)[0]
        b = self._ids_terminais(editor, 0, 1)[0]
        editor.add_conductor(0, a, b)
        pontos = editor.conductor_points(0, 0)
        self.assertGreaterEqual(len(pontos), 2)
        # move o canto intermediário 20 unidades para baixo
        intermediario = len(pontos) // 2
        x, y = pontos[intermediario]
        editor.move_conductor_point(0, 0, intermediario, x + 20, y + 20)
        novos = editor.conductor_points(0, 0)
        self.assertEqual(novos[0], pontos[0])
        self.assertEqual(novos[-1], pontos[-1])
        self.assertNotEqual(novos[intermediario], pontos[intermediario])
        # desfazer devolve o traçado anterior
        editor.undo()
        self.assertEqual(editor.conductor_points(0, 0), pontos)

    def test_inserir_e_remover_ponto_do_condutor(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.add_component(0, self.simbolo.caminho, 400, 300)
        a = self._ids_terminais(editor, 0, 0)[0]
        b = self._ids_terminais(editor, 0, 1)[0]
        editor.add_conductor(0, a, b)
        antes = len(editor.conductor_points(0, 0))
        editor.insert_conductor_point(0, 0, 0, 150, 250)
        depois = len(editor.conductor_points(0, 0))
        self.assertGreater(depois, antes)
        editor.remove_conductor_point(0, 0, 1)
        finais = editor.conductor_points(0, 0)
        self.assertEqual(finais[0], editor.conductor_points(0, 0)[0])
        # o traçado continua ortogonal depois de inserir e remover pontos
        for (x1, y1), (x2, y2) in zip(finais, finais[1:]):
            self.assertTrue(abs(x1 - x2) < 1e-6 or abs(y1 - y2) < 1e-6)

    # ---------- exclusão e duplicação ----------
    def test_excluir_componente_remove_fios_ligados(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.add_component(0, self.simbolo.caminho, 300, 300)
        a = self._ids_terminais(editor, 0, 0)[0]
        b = self._ids_terminais(editor, 0, 1)[0]
        editor.add_conductor(0, a, b)
        removidos = editor.delete_component(0, 0)
        self.assertEqual(removidos, [0])
        auditoria = parse_project(editor.data).audit()
        self.assertEqual(auditoria['componentes'], 1)
        self.assertEqual(auditoria['condutores'], 0)

    def test_duplicar_componente_gera_novos_ids_e_posicao(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        original = ET.fromstring(editor.data).findall('diagram')[0].findall('./elements/element')[0]
        indice = editor.duplicate_component(0, 0, 120, 40)
        self.assertEqual(indice, 1)
        root = ET.fromstring(editor.data)
        copia = root.findall('diagram')[0].findall('./elements/element')[1]
        self.assertNotEqual(copia.get('uuid'), original.get('uuid'))
        self.assertEqual(float(copia.get('x')), 220.0)
        self.assertEqual(float(copia.get('y')), 240.0)
        self.assertFalse(set(self._ids_terminais(editor, 0, 0)) &
                         set(self._ids_terminais(editor, 0, 1)))

    def test_adicionar_folha_e_renomear(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        indice = editor.add_sheet('Potência')
        self.assertEqual(indice, 1)
        projeto = parse_project(editor.data)
        self.assertEqual(len(projeto.sheets), 2)
        self.assertEqual(projeto.sheets[1].title, 'Potência')
        self.assertEqual(len(projeto.sheets[1].components), 0)
        editor.rename_sheet(1, 'Comando')
        self.assertEqual(parse_project(editor.data).sheets[1].title, 'Comando')

    def test_definir_identificacao(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.set_identification(0, 0, '-K7')
        root = ET.fromstring(editor.data)
        texto = root.findall('diagram')[0].findall('./elements/element')[0].find(
            './dynamic_texts/dynamic_elmt_text/text')
        self.assertEqual(texto.text, '-K7')

    def test_copiar_e_colar_componente(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-K1')
        xml = editor.copy_component(0, 0)
        indice = editor.paste_component(0, xml, 60, 30)
        self.assertEqual(indice, 1)
        root = ET.fromstring(editor.data)
        colado = root.findall('diagram')[0].findall('./elements/element')[1]
        self.assertEqual(float(colado.get('x')), 160.0)
        self.assertEqual(float(colado.get('y')), 230.0)
        self.assertFalse(set(self._ids_terminais(editor, 0, 0)) &
                         set(self._ids_terminais(editor, 0, 1)))
        with self.assertRaises(EditError):
            editor.paste_component(0, '<invalido/>')

    def test_novo_projeto_valido_com_uma_folha(self):
        dados = EditableProject.novo_projeto('Comando Motor', 'Comando')
        projeto = parse_project(dados)
        self.assertEqual(len(projeto.sheets), 1)
        self.assertEqual(projeto.sheets[0].title, 'Comando')
        editor = EditableProject(dados)
        editor.add_component(0, self.simbolo.caminho, 100, 100)
        self.assertEqual(parse_project(editor.data).audit()['componentes'], 1)

    def test_duplicar_folha_com_novos_uuids(self):
        editor = EditableProject(EditableProject.novo_projeto('P', 'F1'))
        editor.add_component(0, self.simbolo.caminho, 100, 100)
        indice = editor.duplicate_sheet(0, 'F1 cópia')
        self.assertEqual(indice, 1)
        projeto = parse_project(editor.data)
        self.assertEqual(len(projeto.sheets), 2)
        self.assertEqual(projeto.sheets[1].title, 'F1 cópia')
        self.assertEqual(len(projeto.sheets[1].components), 1)
        uuids = {c.uuid for folha in projeto.sheets for c in folha.components}
        self.assertEqual(len(uuids), 2, 'uuid duplicado entre folhas')

    def test_excluir_folha_respeita_minimo(self):
        editor = EditableProject(EditableProject.novo_projeto('P', 'F1'))
        with self.assertRaises(EditError):
            editor.delete_sheet(0)
        editor.add_sheet('F2')
        editor.delete_sheet(0)
        projeto = parse_project(editor.data)
        self.assertEqual(len(projeto.sheets), 1)
        self.assertEqual(projeto.sheets[0].title, 'F2')

    def test_painel_de_propriedades_info_e_alteracoes(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-K1')
        info = editor.component_info(0, 0)
        self.assertEqual(info['identificacao'], '-K1')
        self.assertEqual((info['x'], info['y']), (100.0, 200.0))
        self.assertEqual(info['orientacao'], 0)
        editor.set_identification(0, 0, '-K2')
        editor.set_position(0, 0, 150, 260)
        editor.set_orientation(0, 0, 1)
        novo = editor.component_info(0, 0)
        self.assertEqual(novo['identificacao'], '-K2')
        self.assertEqual((novo['x'], novo['y']), (150.0, 260.0))
        self.assertEqual(novo['orientacao'], 1)

    def test_atributos_do_elemento(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.set_information(0, 0, 'label', 'Q1')
        editor.set_information(0, 0, 'fabricante', 'WEG')
        info = editor.component_info(0, 0)
        self.assertIn(('label', 'Q1'), info['atributos'])
        self.assertIn(('fabricante', 'WEG'), info['atributos'])
        editor.set_information(0, 0, 'label', 'Q2')
        self.assertIn(('label', 'Q2'), editor.component_info(0, 0)['atributos'])
        with self.assertRaises(EditError):
            editor.set_information(0, 0, '', 'x')

    def test_mover_varios_com_um_desfazer(self):
        editor = self._projeto()
        for x in (100, 200, 300):
            editor.add_component(0, self.simbolo.caminho, x, 150)
        antes = [editor.component_info(0, i)['x'] for i in range(3)]
        self.assertEqual(editor.move_components(0, [0, 1, 2], 10, 20), 3)
        depois = [editor.component_info(0, i)['x'] for i in range(3)]
        self.assertEqual(depois, [x + 10 for x in antes])
        editor.undo()
        self.assertEqual([editor.component_info(0, i)['x'] for i in range(3)], antes)

    def test_alinhar_componentes(self):
        editor = self._projeto()
        for x, y in ((100, 100), (200, 300), (300, 200)):
            editor.add_component(0, self.simbolo.caminho, x, y)
        editor.align_components(0, [0, 1, 2], 'topo')
        ys = [editor.component_info(0, i)['y'] for i in range(3)]
        self.assertEqual(len(set(ys)), 1)
        editor.align_components(0, [0, 1, 2], 'esquerda')
        xs = [editor.component_info(0, i)['x'] for i in range(3)]
        self.assertEqual(len(set(xs)), 1)
        with self.assertRaises(EditError):
            editor.align_components(0, [0], 'topo')

    def test_distribuir_componentes(self):
        editor = self._projeto()
        for x in (100, 140, 400):
            editor.add_component(0, self.simbolo.caminho, x, 100)
        editor.distribute_components(0, [0, 1, 2], 'horizontal')
        xs = sorted(editor.component_info(0, i)['x'] for i in range(3))
        self.assertAlmostEqual(xs[1] - xs[0], xs[2] - xs[1], places=6)
        with self.assertRaises(EditError):
            editor.distribute_components(0, [0, 1], 'horizontal')

    def test_carimbo_campos_editaveis(self):
        editor = EditableProject(EditableProject.novo_projeto('P', 'F1'))
        editor.set_titleblock('FreeEletroTech', 'Bela Dora', 'Sérgio', '1:50')
        props = editor.properties()
        self.assertEqual(props['uhry-empresa'], 'FreeEletroTech')
        self.assertEqual(props['uhry-cliente'], 'Bela Dora')
        self.assertEqual(props['uhry-responsavel'], 'Sérgio')
        self.assertEqual(props['uhry-escala'], '1:50')
        editor.set_titleblock(empresa='Outra')
        self.assertEqual(editor.properties()['uhry-empresa'], 'Outra')
        editor.undo()
        self.assertEqual(editor.properties()['uhry-empresa'], 'FreeEletroTech')

    def test_mover_e_girar_texto(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-K1')
        itens = editor.text_geometry(0, 0)
        self.assertTrue(itens)
        x0, y0 = itens[0]['x'], itens[0]['y']
        editor.move_text(0, 0, itens[0]['indice'], 30, -10)
        depois = editor.text_geometry(0, 0)[0]
        self.assertAlmostEqual(depois['x'], x0 + 30, places=6)
        self.assertAlmostEqual(depois['y'], y0 - 10, places=6)
        editor.rotate_text(0, 0, itens[0]['indice'])
        self.assertAlmostEqual(editor.text_geometry(0, 0)[0]['rotacao'], 90, places=6)
        editor.undo()
        self.assertAlmostEqual(editor.text_geometry(0, 0)[0]['rotacao'], 0, places=6)

    def test_fonte_do_texto(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-Q1')
        self.assertAlmostEqual(editor.text_size(0, 0, 0), 7.0)
        editor.set_text_size(0, 0, 0, 10.5)
        self.assertAlmostEqual(editor.text_size(0, 0, 0), 10.5)
        self.assertEqual(editor.undo_label, 'Fonte do texto')
        with self.assertRaises(EditError):
            editor.set_text_size(0, 0, 0, 2)
        with self.assertRaises(EditError):
            editor.text_size(0, 0, 5)

    def test_renumerar_cabos(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-A')
        editor.add_component(0, self.simbolo.caminho, 300, 200, identificacao='-B')
        ids_a = [t.get('id') for t in ET.fromstring(editor.data)
                 .findall('diagram')[0].findall('./elements/element')[0]
                 .findall('./terminals/terminal')]
        ids_b = [t.get('id') for t in ET.fromstring(editor.data)
                 .findall('diagram')[0].findall('./elements/element')[1]
                 .findall('./terminals/terminal')]
        editor.add_conductor(0, ids_a[0], ids_b[0])
        editor.add_conductor(0, ids_a[1], ids_b[1])
        editor.set_conductor_cable(0, 0, 'CEL1')
        editor.set_conductor_cable(0, 1, 'CEL2')
        self.assertEqual(editor.renumber_cables(), 2)
        nomes = [c['cabo'] for c in editor.cable_summary()]
        self.assertEqual(nomes, ['W1', 'W2'])
        self.assertEqual(editor.renumber_cables(), 0)     # idempotente
        self.assertEqual(editor.undo_label, 'Renumerar cabos')

    def test_mover_e_renumerar_folhas(self):
        editor = self._projeto()
        editor.add_sheet('Potência')
        editor.add_sheet('Sinalização')
        titulos = [f.title for f in editor.project.sheets]
        self.assertEqual(titulos, ['Folha 1', 'Potência', 'Sinalização'])
        # move a última para o começo
        self.assertEqual(editor.move_sheet(2, 0), 0)
        self.assertEqual([f.title for f in editor.project.sheets],
                         ['Sinalização', 'Folha 1', 'Potência'])
        self.assertEqual([f.order for f in editor.project.sheets], ['1', '2', '3'])
        self.assertEqual(editor.undo_label, 'Mover folha')
        editor.undo()
        self.assertEqual([f.title for f in editor.project.sheets],
                         ['Folha 1', 'Potência', 'Sinalização'])
        # mover para a mesma posição não mexe no histórico
        self.assertEqual(editor.move_sheet(1, 1), 1)
        # o projeto de teste não tem 'order' nas folhas: renumerar normaliza
        editor.renumber_sheets()
        self.assertEqual([f.order for f in editor.project.sheets], ['1', '2', '3'])
        # e é idempotente
        self.assertEqual(editor.renumber_sheets(), 0)

    def test_numeracao_por_formula(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-A')
        editor.add_component(0, self.simbolo.caminho, 300, 200, identificacao='-B')
        ids_a = [t.get('id') for t in ET.fromstring(editor.data)
                 .findall('diagram')[0].findall('./elements/element')[0]
                 .findall('./terminals/terminal')]
        ids_b = [t.get('id') for t in ET.fromstring(editor.data)
                 .findall('diagram')[0].findall('./elements/element')[1]
                 .findall('./terminals/terminal')]
        editor.add_conductor(0, ids_a[0], ids_b[0])
        editor.add_conductor(0, ids_a[1], ids_b[1])
        editor.set_conductor_cable(0, 0, 'W1')
        editor.set_conductor_cable(0, 1, 'W2')
        self.assertEqual(editor.number_conductors(0, formula='{cabo}-{seq:02}'), 2)
        self.assertEqual(editor.conductor_number(0, 0), 'W1-01')
        self.assertEqual(editor.conductor_number(0, 1), 'W2-02')
        # fórmula inválida (sem {seq}) é recusada
        for indice in (0, 1):
            editor.set_conductor_number(0, indice, '')
        with self.assertRaises(EditError):
            editor.number_conductors(0, formula='sem-sequencial')
        # {folio} usa o número da folha
        self.assertEqual(editor.number_conductors(0, formula='{folio}.{seq}'), 2)
        self.assertEqual(editor.conductor_number(0, 0), '1.1')

    def test_renumeracao_por_tipo(self):
        editor = self._projeto()
        # bobina (base) + contato auxiliar vinculado + disjuntor
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-Z9')
        editor.add_component(0, self.simbolo.caminho, 300, 400, identificacao='-A7')
        editor.add_component(0, self.simbolo.caminho, 300, 200, identificacao='-X3')
        editor.link_elements(0, 0, 0, 1)
        quantos = editor.renumber_components()
        self.assertGreaterEqual(quantos, 1)
        rotulos = [editor._identificacao(0, i) for i in range(3)]
        self.assertEqual(len(set(rotulos)), 3, f'rótulos repetidos: {rotulos}')
        for rotulo in rotulos:
            self.assertRegex(rotulo, r'^-[A-Z][0-9]+(\.[0-9]+)?$')
        # idempotente
        self.assertEqual(editor.renumber_components(), 0)
        self.assertEqual(editor.undo_label, 'Renumerar componentes')

    def test_numeracao_com_prefixo(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-A')
        editor.add_component(0, self.simbolo.caminho, 300, 200, identificacao='-B')
        ids_a = [t.get('id') for t in ET.fromstring(editor.data)
                 .findall('diagram')[0].findall('./elements/element')[0]
                 .findall('./terminals/terminal')]
        ids_b = [t.get('id') for t in ET.fromstring(editor.data)
                 .findall('diagram')[0].findall('./elements/element')[1]
                 .findall('./terminals/terminal')]
        editor.add_conductor(0, ids_a[0], ids_b[0])
        editor.add_conductor(0, ids_a[1], ids_b[1])
        self.assertEqual(editor.number_conductors(0, prefixo='F', largura=2), 2)
        self.assertEqual(editor.conductor_number(0, 0), 'F01')
        self.assertEqual(editor.conductor_number(0, 1), 'F02')
        self.assertEqual(editor.number_conductors(0, prefixo='X'), 0)  # já numerados
        with self.assertRaises(EditError):
            editor.number_conductors(0, largura=9)

    def test_cabos(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-A')
        editor.add_component(0, self.simbolo.caminho, 300, 200, identificacao='-B')
        ids_a = [t.get('id') for t in ET.fromstring(editor.data)
                 .findall('diagram')[0].findall('./elements/element')[0]
                 .findall('./terminals/terminal')]
        ids_b = [t.get('id') for t in ET.fromstring(editor.data)
                 .findall('diagram')[0].findall('./elements/element')[1]
                 .findall('./terminals/terminal')]
        editor.add_conductor(0, ids_a[0], ids_b[0])
        editor.add_conductor(0, ids_a[1], ids_b[1])
        editor.number_conductors(0)
        self.assertEqual(editor.conductor_cable(0, 0), '')
        editor.set_conductor_cable(0, 0, 'W1')
        editor.set_conductor_cable(0, 1, 'W1')
        editor.set_conductor_section(0, 0, '1.5')
        self.assertEqual(editor.conductor_cable(0, 0), 'W1')
        self.assertEqual(editor.conductor_section(0, 0), '1.5')
        cabos = editor.cable_summary()
        self.assertEqual(len(cabos), 1)
        self.assertEqual(cabos[0]['cabo'], 'W1')
        self.assertEqual(cabos[0]['fios'], 2)
        self.assertEqual(cabos[0]['secoes'], ['1.5'])
        # histórico rotulado
        self.assertEqual(editor.undo_label, 'Seção do condutor')
        # cabo com um fio gera aviso, sem seção gera info
        editor.set_conductor_cable(0, 1, 'W2')
        codigos = {p.codigo for p in editor.electrical_report()}
        self.assertIn('cabo_com_um_fio', codigos)
        self.assertIn('cabo_sem_secao', codigos)

    def test_rotulos_do_historico(self):
        editor = self._projeto()
        self.assertFalse(editor.can_undo)
        self.assertEqual(editor.undo_label, '')
        editor.add_component(0, self.simbolo.caminho, 100, 100)
        self.assertEqual(editor.undo_label, 'Inserir símbolo')
        editor.undo()
        self.assertEqual(editor.redo_label, 'Inserir símbolo')
        self.assertEqual(editor.undo_label, '')
        editor.redo()
        self.assertEqual(editor.undo_label, 'Inserir símbolo')
        self.assertEqual(editor.redo_label, '')
        editor.set_titleblock('E', 'C', 'R', '1:50')
        self.assertEqual(editor.undo_label, 'Editar carimbo')

    def test_salvar_sobre_o_proprio_arquivo(self):
        import shutil, tempfile
        with tempfile.TemporaryDirectory() as pasta:
            alvo = Path(pasta) / 'projeto.qet'
            shutil.copy(Path(__file__).resolve().parent / 'exemplo.qet', alvo) \
                if (Path(__file__).resolve().parent / 'exemplo.qet').is_file() else None
            editor = EditableProject(EditableProject.novo_projeto('Teste', 'Folha 1'))
            editor.add_component(0, self.simbolo.caminho, 100, 200)
            salvo = editor.save_copy(alvo)
            self.assertTrue(salvo.is_file())
            editor.add_component(0, self.simbolo.caminho, 300, 200)
            editor.save()
            self.assertTrue(Path(str(alvo) + '.bak').is_file())
            self.assertEqual(len(EditableProject.open(alvo).project.sheets[0].components), 2)
            # sem arquivo definido não salva por cima
            outro = EditableProject(EditableProject.novo_projeto('X', 'F'))
            with self.assertRaises(EditError):
                outro.save()

    def test_numeracao_de_condutores(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-A')
        editor.add_component(0, self.simbolo.caminho, 300, 200, identificacao='-B')
        terminais = [t.get('id') for t in ET.fromstring(editor.data)
                     .findall('diagram')[0].findall('./elements/element')[0]
                     .findall('./terminals/terminal')]
        outros = [t.get('id') for t in ET.fromstring(editor.data)
                  .findall('diagram')[0].findall('./elements/element')[1]
                  .findall('./terminals/terminal')]
        editor.add_conductor(0, terminais[0], outros[0])
        editor.add_conductor(0, terminais[1], outros[1])
        self.assertEqual(editor.conductor_number(0, 0), '')
        self.assertEqual(editor.number_conductors(0), 2)
        self.assertEqual(editor.conductor_number(0, 0), '1')
        self.assertEqual(editor.conductor_number(0, 1), '2')
        # numerar de novo não renumerar quem já tem número
        self.assertEqual(editor.number_conductors(0), 0)
        editor.set_conductor_number(0, 0, 'L1')
        self.assertEqual(editor.conductor_number(0, 0), 'L1')
        editor.undo()
        self.assertEqual(editor.conductor_number(0, 0), '1')

    def test_referencias_cruzadas(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-K1')
        editor.add_component(0, self.simbolo.caminho, 300, 200, identificacao='-K1.1')
        editor.link_elements(0, 0, 0, 1)
        self.assertEqual(len(editor.links_of(0, 0)), 1)
        self.assertEqual(len(editor.links_of(0, 1)), 1)
        root = ET.fromstring(editor.data)
        el = root.findall('diagram')[0].findall('./elements/element')[0]
        self.assertIsNotNone(el.find('./links_uuids/link_uuid'))
        # não permite duplicar o mesmo vínculo
        with self.assertRaises(EditError):
            editor.link_elements(0, 0, 0, 1)
        # remover limpa dos dois lados
        self.assertEqual(editor.unlink_elements(0, 0), 1)
        self.assertEqual(editor.links_of(0, 0), [])
        self.assertEqual(editor.links_of(0, 1), [])

    # ---------- histórico ----------
    def test_desfazer_desfaz_insercao_e_condutor(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200)
        editor.add_component(0, self.simbolo.caminho, 300, 300)
        a = self._ids_terminais(editor, 0, 0)[0]
        b = self._ids_terminais(editor, 0, 1)[0]
        editor.add_conductor(0, a, b)
        editor.undo()
        self.assertEqual(parse_project(editor.data).audit()['condutores'], 0)
        editor.undo()
        self.assertEqual(parse_project(editor.data).audit()['componentes'], 1)
        editor.redo()
        self.assertEqual(parse_project(editor.data).audit()['componentes'], 2)

    def test_salvar_copia_e_reabrir_mantem_simbolos(self):
        editor = self._projeto()
        editor.add_component(0, self.simbolo.caminho, 100, 200, identificacao='-K1')
        editor.add_component(0, self.simbolo.caminho, 300, 300)
        a = self._ids_terminais(editor, 0, 0)[0]
        b = self._ids_terminais(editor, 0, 1)[0]
        editor.add_conductor(0, a, b)
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / 'novo.qet'
            editor.save_copy(destino)
            auditoria = parse_project(destino.read_bytes()).audit()
            self.assertEqual(auditoria['componentes'], 2)
            self.assertEqual(auditoria['condutores'], 1)
            reaberto = EditableProject.open(destino)
            self.assertEqual(len(reaberto.project.sheets[0].components), 2)


if __name__ == '__main__':
    unittest.main()
