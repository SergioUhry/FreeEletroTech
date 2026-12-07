"""Verificação elétrica: erros, avisos e informações."""
import unittest

from freeeletrotech.editor import EditableProject
from freeeletrotech.inspection import inspecionar, resumo

PROJETO = b'''<?xml version="1.0" encoding="UTF-8"?>
<project title="Teste" version="0.80"><diagram title="Folha" cols="18" colsize="60"
 rows="9" rowsize="80" height="740"><elements>
<element uuid="{a}" type="embed://import/x.elmt" x="100" y="100" orientation="0">
  <terminals><terminal id="1" x="0" y="0"/><terminal id="2" x="10" y="0"/></terminals>
  <dynamic_texts><dynamic_elmt_text><text>-K1</text></dynamic_elmt_text></dynamic_texts>
</element>
<element uuid="{b}" type="embed://import/y.elmt" x="300" y="100" orientation="0">
  <terminals><terminal id="3" x="0" y="0"/></terminals>
</element>
</elements><conductors>
<conductor terminal1="1" terminal2="3"><segment orientation="horizontal" length="190"/></conductor>
<conductor terminal1="1" terminal2="999"><segment orientation="horizontal" length="10"/></conductor>
<conductor terminal1="1" terminal2="3"><segment orientation="horizontal" length="190"/></conductor>
</conductors></diagram></project>'''


class InspectionTests(unittest.TestCase):
    def test_relatorio_separa_erros_avisos_e_informacoes(self):
        editor = EditableProject(PROJETO)
        problemas = inspecionar(editor.project, None, editor.identificacoes(),
                                editor.simbolos_disponiveis())
        codigos = [p.codigo for p in problemas]
        self.assertIn('unresolved_wire_endpoint', codigos)   # erro: terminal 999
        self.assertIn('condutor_duplicado', codigos)         # erro: par repetido
        self.assertIn('componente_sem_identificacao', codigos)  # aviso
        self.assertIn('terminal_livre', codigos)             # info (não é erro)
        contagem = resumo(problemas)
        self.assertGreaterEqual(contagem['erro'], 2)
        self.assertGreaterEqual(contagem['aviso'], 1)
        self.assertGreaterEqual(contagem['info'], 1)

    def test_terminal_sem_fio_nao_e_erro(self):
        editor = EditableProject(PROJETO)
        problemas = editor.electrical_report()
        livres = [p for p in problemas if p.codigo == 'terminal_livre']
        self.assertTrue(livres)
        self.assertTrue(all(p.severidade == 'info' for p in livres))

    def test_projeto_com_erros_nao_e_aprovado_no_audit(self):
        editor = EditableProject(PROJETO)
        self.assertFalse(editor.project.audit()['conexoes_locais_validas'])

    def test_verificacao_de_uma_folha(self):
        editor = EditableProject(PROJETO)
        editor.add_sheet('Outra')
        problemas = editor.electrical_report(1)
        self.assertTrue(all(p.folha == 1 for p in problemas))


if __name__ == '__main__':
    unittest.main()
