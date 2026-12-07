"""Verificação elétrica do projeto: erros, avisos e informações.

Diferencia o que compromete o arquivo (erro), o que é suspeita de projeto
(aviso) e o que é apenas informação — terminal sem fio, por exemplo, é uso
legítimo e nunca é tratado como erro.
"""
from __future__ import annotations

from dataclasses import dataclass

from .project import Project

SEVERIDADES = ('erro', 'aviso', 'info')

ROTULOS = {
    'unresolved_wire_endpoint': 'Condutor aponta para terminal inexistente',
    'duplicate_terminal_id': 'ID de terminal repetido na folha',
    'missing_terminal_id': 'Terminal sem ID',
    'condutor_duplicado': 'Dois condutores ligam o mesmo par de terminais',
    'condutor_curto': 'Condutor liga um terminal a ele mesmo',
    'simbolo_ausente': 'Símbolo do componente não está no projeto nem na biblioteca',
    'componente_sem_identificacao': 'Componente sem identificação',
    'componente_sem_terminal': 'Componente sem terminais',
    'terminal_livre': 'Terminal sem condutor (pode ser intencional)',
    'cabo_com_um_fio': 'Cabo com um único condutor (verifique o agrupamento)',
    'cabo_sem_secao': 'Condutor de cabo sem seção definida',
}


@dataclass(frozen=True)
class Problema:
    folha: int
    folha_titulo: str
    codigo: str
    severidade: str
    componente: int | None
    condutor: int | None
    descricao: str

    @property
    def texto(self) -> str:
        partes = [f'Folha {self.folha + 1}']
        if self.componente is not None:
            partes.append(f'comp. {self.componente + 1}')
        if self.condutor is not None:
            partes.append(f'fio {self.condutor + 1}')
        return f"{self.severidade.upper()} · " + ' · '.join(partes) + f" — {self.descricao}"


def _pares_duplicados(folha) -> list[int]:
    vistos: dict[frozenset, int] = {}
    repetidos: list[int] = []
    for condutor in folha.conductors:
        par = frozenset((condutor.terminal1, condutor.terminal2))
        if len(par) < 2:
            continue
        if par in vistos:
            repetidos.append(condutor.index)
        else:
            vistos[par] = condutor.index
    return repetidos


def inspecionar(projeto: Project, somente_folha: int | None = None,
                identificacoes: dict | None = None,
                simbolos: set[str] | None = None) -> list[Problema]:
    """Lista os problemas do projeto, da folha indicada ou de todas."""
    problemas: list[Problema] = []
    identificacoes = identificacoes or {}
    simbolos = simbolos or set()

    for folha in projeto.sheets:
        if somente_folha is not None and folha.index != somente_folha:
            continue
        titulo = folha.title or f'Folha {folha.index + 1}'

        for issue in folha.integrity_issues():
            problemas.append(Problema(folha.index, titulo, issue.code, 'erro', None, None,
                                      f'{ROTULOS.get(issue.code, issue.code)} ({issue.detail})'))

        for indice in _pares_duplicados(folha):
            problemas.append(Problema(folha.index, titulo, 'condutor_duplicado', 'erro',
                                      None, indice,
                                      ROTULOS['condutor_duplicado']))

        for condutor in folha.conductors:
            if condutor.terminal1 and condutor.terminal1 == condutor.terminal2:
                problemas.append(Problema(folha.index, titulo, 'condutor_curto', 'erro',
                                          None, condutor.index, ROTULOS['condutor_curto']))

        # cabos: um cabo com um só fio costuma ser agrupamento incompleto
        por_cabo: dict[str, list] = {}
        for condutor in folha.conductors:
            cabo = dict(condutor.attributes).get('cable', '') or ''
            if cabo.strip():
                por_cabo.setdefault(cabo.strip(), []).append(condutor)
        for nome, fios in por_cabo.items():
            if len(fios) == 1:
                problemas.append(Problema(folha.index, titulo, 'cabo_com_um_fio', 'aviso',
                                          None, fios[0].index,
                                          f'{ROTULOS["cabo_com_um_fio"]}: {nome}'))
            for fio in fios:
                if not (dict(fio.attributes).get('conductor_section', '') or '').strip():
                    problemas.append(Problema(folha.index, titulo, 'cabo_sem_secao', 'info',
                                              None, fio.index,
                                              f'{ROTULOS["cabo_sem_secao"]}: {nome}'))
                    break

        ligados: dict[str, int] = {}
        for condutor in folha.conductors:
            for ponta in (condutor.terminal1, condutor.terminal2):
                if ponta:
                    ligados[ponta] = ligados.get(ponta, 0) + 1

        for componente in folha.components:
            if not componente.terminals:
                problemas.append(Problema(folha.index, titulo, 'componente_sem_terminal',
                                          'aviso', componente.index, None,
                                          ROTULOS['componente_sem_terminal']))
            identificacao = str(identificacoes.get((folha.index, componente.index), '')).strip()
            if not identificacao:
                problemas.append(Problema(folha.index, titulo,
                                          'componente_sem_identificacao', 'aviso',
                                          componente.index, None,
                                          ROTULOS['componente_sem_identificacao']))
            if simbolos and componente.symbol_path not in simbolos:
                problemas.append(Problema(folha.index, titulo, 'simbolo_ausente', 'erro',
                                          componente.index, None,
                                          ROTULOS['simbolo_ausente']))
            livres = [t for t in componente.terminals
                      if not any(ligados.get(alias) for alias in t.aliases)]
            if livres:
                problemas.append(Problema(
                    folha.index, titulo, 'terminal_livre', 'info', componente.index, None,
                    f'{len(livres)} terminal(is) sem condutor em {identificacao or "símbolo"}'
                ))
    return problemas


def resumo(problemas: list[Problema]) -> dict[str, int]:
    contagem = {severidade: 0 for severidade in SEVERIDADES}
    for problema in problemas:
        contagem[problema.severidade] = contagem.get(problema.severidade, 0) + 1
    return contagem
