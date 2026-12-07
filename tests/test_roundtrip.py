"""Teste de ida-e-volta em projeto QET real: nada pode ser perdido silenciosamente."""
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

from freeeletrotech.editor import EditableProject
from freeeletrotech.project import parse_project

REFERENCIA = Path('/usr/share/qelectrotech/examples/industrial.qet')


def _estrutura(dados: bytes) -> dict:
    root = ET.fromstring(dados)
    resumo = {'diagrams': len(root.findall('diagram')), 'elements': 0, 'terminals': 0,
              'conductors': 0, 'segments': 0, 'colecoes': len(root.findall('.//collection'))}
    for diagram in root.findall('diagram'):
        resumo['elements'] += len(diagram.findall('./elements/element'))
        resumo['terminals'] += len(diagram.findall('.//terminals/terminal'))
        resumo['conductors'] += len(diagram.findall('./conductors/conductor'))
        resumo['segments'] += len(diagram.findall('./conductors/conductor/segment'))
    return resumo


@unittest.skipUnless(REFERENCIA.is_file(), 'Projeto industrial.qet não instalado')
class RoundTripTests(unittest.TestCase):
    def test_move_connected_component_preserves_everything_else(self):
        original = REFERENCIA.read_bytes()
        editor = EditableProject.open(REFERENCIA)

        # primeiro componente com fios da folha 8 (mesmo alvo do teste manual)
        folha = 8
        alvo = next(c for c in editor.project.sheets[folha].components
                    if editor.component_has_wires(folha, c.index))
        tocados = editor.move_component(folha, alvo.index, alvo.x + 20, alvo.y + 10)
        self.assertTrue(tocados, 'nenhum condutor foi reconectado')

        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / 'copia.qet'
            editor.save_copy(destino)
            salvo = destino.read_bytes()

        self.assertEqual(REFERENCIA.read_bytes(), original, 'arquivo original foi alterado')
        antes, depois = _estrutura(original), _estrutura(salvo)
        self.assertEqual(antes['diagrams'], depois['diagrams'])
        self.assertEqual(antes['elements'], depois['elements'])
        self.assertEqual(antes['terminals'], depois['terminals'])
        self.assertEqual(antes['conductors'], depois['conductors'])
        self.assertEqual(antes['colecoes'], depois['colecoes'])
        # pode haver novos segmentos (reroteação ortogonal), nunca menos
        self.assertGreaterEqual(depois['segments'], antes['segments'])

        auditoria_antes = parse_project(original).audit()
        auditoria_depois = parse_project(salvo).audit()
        self.assertEqual(auditoria_antes['conexoes_locais_validas'], True)
        self.assertEqual(auditoria_depois['conexoes_locais_validas'], True)
        self.assertEqual(auditoria_depois['problemas_por_tipo'], {})

        # o componente movido está na posição nova; os vizinhos não se mexeram
        novo_root = ET.fromstring(salvo)
        elemento = novo_root.findall('diagram')[folha].findall('./elements/element')[alvo.index]
        self.assertEqual(float(elemento.get('x')), alvo.x + 20)
        self.assertEqual(float(elemento.get('y')), alvo.y + 10)

    def test_namespace_do_svg_embutido_nao_contamina_a_raiz(self):
        """O carimbo do QET embute um <svg>; a raiz do .qet deve continuar sem xmlns."""
        import freeeletrotech.svg  # registra o namespace global do ElementTree
        editor = EditableProject.open(REFERENCIA)
        dados = editor.data
        self.assertTrue(dados.startswith(b"<?xml"))
        self.assertIn(b'<project title=', dados[:200])
        self.assertNotIn(b'<project xmlns=', dados[:200])
        self.assertNotIn(b'xmlns:svg=', dados)
        self.assertIn(b'<svg xmlns="http://www.w3.org/2000/svg"', dados)
        raiz = ET.fromstring(dados)
        self.assertEqual(raiz.tag, 'project')
        self.assertNotIn('xmlns', raiz.attrib)

    def test_unknown_sections_survive_na_exportacao(self):
        original = REFERENCIA.read_bytes()
        editor = EditableProject.open(REFERENCIA)
        editor.set_text(0, 0, 0, 'TESTE-UHRY') if editor._element(0, 0).findall(
            './dynamic_texts/dynamic_elmt_text') else None
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / 'copia.qet'
            editor.save_copy(destino)
            salvo = destino.read_bytes()
        raiz_antes = ET.fromstring(original)
        raiz_depois = ET.fromstring(salvo)
        tags_antes = {filho.tag for filho in raiz_antes}
        tags_depois = {filho.tag for filho in raiz_depois}
        self.assertEqual(tags_antes, tags_depois)


if __name__ == '__main__':
    unittest.main()
