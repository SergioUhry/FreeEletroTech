"""Comparação entre duas versões de um projeto QET.

Casa os componentes pelo UUID (e, quando falta, pela identificação) para
distinguir "mudou" de "foi removido e outro entrou". O resultado é uma lista
de mudanças legível, pronta para tela, CSV ou relatório.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .project import Project, parse_project

CATEGORIAS = ('folha', 'componente', 'condutor', 'cabo')


@dataclass
class Mudanca:
    categoria: str
    tipo: str          # adicionado | removido | alterado
    referencia: str
    detalhe: str = ''

    def linha(self) -> str:
        marca = {'adicionado': '+', 'removido': '−', 'alterado': '~'}.get(self.tipo, '?')
        texto = f'{marca} {self.categoria} {self.referencia}'
        return f'{texto}: {self.detalhe}' if self.detalhe else texto


@dataclass
class Diferenca:
    mudancas: list = field(default_factory=list)
    versao_a: str = ''
    versao_b: str = ''

    def por_tipo(self) -> dict:
        contagem = {}
        for mudanca in self.mudancas:
            contagem[mudanca.tipo] = contagem.get(mudanca.tipo, 0) + 1
        return contagem

    def vazio(self) -> bool:
        return not self.mudancas

    def texto(self) -> str:
        if self.vazio():
            return 'Nenhuma diferença encontrada.'
        linhas = [m.linha() for m in self.mudancas]
        return '\n'.join(linhas)


def _identificacao(componente) -> str:
    textos = getattr(componente, 'textos', ())
    return textos[0] if textos else ''


def _componentes(projeto: Project) -> dict:
    """Mapa (folio, uuid|identificação) → dados comparáveis do componente."""
    itens = {}
    for folha in projeto.sheets:
        for componente in folha.components:
            identificacao = _identificacao(componente)
            chave = componente.uuid or f'{folha.index}:{identificacao}:{componente.symbol_path}'
            itens[chave] = {
                'folio': folha.index,
                'uuid': componente.uuid,
                'identificacao': identificacao,
                'simbolo': componente.symbol_path.rsplit('/', 1)[-1],
                'x': round(componente.x, 1), 'y': round(componente.y, 1),
                'orientacao': componente.orientation,
                'ligacoes': tuple(sorted(componente.linked_uuids)),
            }
    return itens


def _condutores(projeto: Project) -> dict:
    itens = {}
    for folha in projeto.sheets:
        for fio in folha.conductors:
            chave = (folha.index, fio.terminal1, fio.terminal2)
            atributos = dict(fio.attributes)
            itens[chave] = {
                'folio': folha.index,
                'numero': fio.label,
                'cabo': atributos.get('cable', '') or '',
                'secao': atributos.get('conductor_section', '') or '',
            }
    return itens


def _cabos(editor_a, editor_b) -> dict:
    def resumo(editor):
        if editor is None:
            return {}
        return {c['cabo']: (c['fios'], tuple(c['secoes'])) for c in editor.cable_summary()}
    return {'a': resumo(editor_a), 'b': resumo(editor_b)}


def comparar(dados_a: bytes, dados_b: bytes,
             editor_a=None, editor_b=None) -> Diferenca:
    """Compara dois projetos e devolve as mudanças (componentes, fios, cabos, folhas)."""
    projeto_a = parse_project(dados_a)
    projeto_b = parse_project(dados_b)
    diferenca = Diferenca(versao_a=projeto_a.title or 'A', versao_b=projeto_b.title or 'B')

    # folhas
    titulos_a = {f.index: (f.title or '') for f in projeto_a.sheets}
    titulos_b = {f.index: (f.title or '') for f in projeto_b.sheets}
    for indice in sorted(set(titulos_a) | set(titulos_b)):
        if indice not in titulos_a:
            diferenca.mudancas.append(Mudanca('folha', 'adicionado',
                                              f'{indice + 1:02d}', titulos_b[indice]))
        elif indice not in titulos_b:
            diferenca.mudancas.append(Mudanca('folha', 'removido',
                                              f'{indice + 1:02d}', titulos_a[indice]))
        elif titulos_a[indice] != titulos_b[indice]:
            diferenca.mudancas.append(Mudanca(
                'folha', 'alterado', f'{indice + 1:02d}',
                f'"{titulos_a[indice]}" → "{titulos_b[indice]}"'))

    # componentes
    comp_a = _componentes(projeto_a)
    comp_b = _componentes(projeto_b)
    for chave in sorted(set(comp_a) | set(comp_b), key=str):
        a, b = comp_a.get(chave), comp_b.get(chave)
        referencia = (b or a)['identificacao'] or (b or a)['simbolo']
        if a is None:
            diferenca.mudancas.append(Mudanca(
                'componente', 'adicionado', referencia,
                f'{b["simbolo"]} na folha {b["folio"] + 1:02d}'))
        elif b is None:
            diferenca.mudancas.append(Mudanca(
                'componente', 'removido', referencia,
                f'{a["simbolo"]} na folha {a["folio"] + 1:02d}'))
        else:
            partes = []
            if a['identificacao'] != b['identificacao']:
                partes.append(f'identificação "{a["identificacao"]}" → "{b["identificacao"]}"')
            if a['simbolo'] != b['simbolo']:
                partes.append(f'símbolo {a["simbolo"]} → {b["simbolo"]}')
            if (a['x'], a['y']) != (b['x'], b['y']):
                partes.append(f'posição ({a["x"]:g},{a["y"]:g}) → ({b["x"]:g},{b["y"]:g})')
            if a['orientacao'] != b['orientacao']:
                partes.append(f'rotação {a["orientacao"]} → {b["orientacao"]}')
            if a['ligacoes'] != b['ligacoes']:
                partes.append('referências cruzadas mudaram')
            if partes:
                diferenca.mudancas.append(Mudanca('componente', 'alterado',
                                                  b['identificacao'] or b['simbolo'],
                                                  '; '.join(partes)))

    # condutores
    fios_a = _condutores(projeto_a)
    fios_b = _condutores(projeto_b)
    for chave in sorted(set(fios_a) | set(fios_b), key=str):
        a, b = fios_a.get(chave), fios_b.get(chave)
        referencia = f'folha {(b or a)["folio"] + 1:02d} fio {(b or a)["numero"] or "?"}'
        if a is None:
            diferenca.mudancas.append(Mudanca('condutor', 'adicionado', referencia))
        elif b is None:
            diferenca.mudancas.append(Mudanca('condutor', 'removido', referencia))
        elif a != b:
            partes = []
            if a['numero'] != b['numero']:
                partes.append(f'número "{a["numero"]}" → "{b["numero"]}"')
            if a['cabo'] != b['cabo']:
                partes.append(f'cabo "{a["cabo"]}" → "{b["cabo"]}"')
            if a['secao'] != b['secao']:
                partes.append(f'seção "{a["secao"]}" → "{b["secao"]}"')
            diferenca.mudancas.append(Mudanca('condutor', 'alterado', referencia,
                                              '; '.join(partes)))

    # cabos
    resumo = _cabos(editor_a, editor_b)
    for nome in sorted(set(resumo['a']) | set(resumo['b'])):
        a, b = resumo['a'].get(nome), resumo['b'].get(nome)
        if a is None:
            diferenca.mudancas.append(Mudanca('cabo', 'adicionado', nome,
                                              f'{b[0]} fio(s), seção {", ".join(b[1]) or "-"}'))
        elif b is None:
            diferenca.mudancas.append(Mudanca('cabo', 'removido', nome))
        elif a != b:
            diferenca.mudancas.append(Mudanca(
                'cabo', 'alterado', nome,
                f'{a[0]} → {b[0]} fio(s); seção {", ".join(a[1]) or "-"} → '
                f'{", ".join(b[1]) or "-"}'))
    return diferenca
