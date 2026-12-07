"""Criação e edição de símbolos `.elmt` da biblioteca (coleção do usuário).

O símbolo é montado em XML no mesmo formato do QElectroTech, com o elemento
``<description>`` contendo as primitivas e os terminais. Só as primitivas
básicas são editáveis pela bancada; o que já existir no arquivo é preservado.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .qet import ElementFormatError, parse_element

PASTA_USUARIO = Path.home() / '.local' / 'share' / 'qelectrotech' / 'elements'
ORIENTACOES = ('n', 'e', 's', 'w')
FONTES = 'Sans Serif,7,-1,5,50,0,0,0,0,0,Normal'


def _uuid() -> str:
    import uuid
    return '{' + str(uuid.uuid4()).upper() + '}'


@dataclass
class Primitiva:
    tipo: str                      # line | rect | circle | polygon | text
    x: float = 0.0
    y: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    texto: str = ''
    fechado: bool = False


@dataclass
class TerminalSimbolo:
    x: float
    y: float
    orientacao: str = 'n'
    nome: str = '_'


@dataclass
class SimboloNovo:
    nome: str = 'novo_simbolo'
    rotulo: str = 'Novo símbolo'
    categoria: str = 'uhry'
    largura: float = 40.0
    altura: float = 40.0
    hotspot_x: float = 20.0
    hotspot_y: float = 20.0
    primitivas: list = field(default_factory=list)
    terminais: list = field(default_factory=list)
    version: str = '0.4'
    link_type: str = 'simple'

    # ---------- validação ----------
    def validar(self) -> None:
        nome = (self.nome or '').strip()
        if not nome or any(c in nome for c in '/\\:*?"<>|'):
            raise ElementFormatError('Nome do símbolo inválido')
        if not self.terminais:
            raise ElementFormatError('O símbolo precisa de pelo menos um terminal')
        for terminal in self.terminais:
            if terminal.orientacao not in ORIENTACOES:
                raise ElementFormatError(f'Orientação inválida: {terminal.orientacao}')
        if self.largura <= 0 or self.altura <= 0:
            raise ElementFormatError('Largura e altura devem ser positivas')
        for primitiva in self.primitivas:
            if primitiva.tipo not in {'line', 'rect', 'circle', 'polygon', 'text'}:
                raise ElementFormatError(f'Primitiva desconhecida: {primitiva.tipo}')

    # ---------- XML ----------
    def para_xml(self) -> bytes:
        self.validar()
        definicao = ET.Element('definition', {
            'width': f'{self.largura:g}', 'height': f'{self.altura:g}',
            'hotspot_x': f'{self.hotspot_x:g}', 'hotspot_y': f'{self.hotspot_y:g}',
            'version': self.version, 'link_type': self.link_type, 'type': 'element',
        })
        uuid_el = ET.SubElement(definicao, 'uuid')
        uuid_el.set('uuid', _uuid())
        nomes = ET.SubElement(definicao, 'names')
        ET.SubElement(nomes, 'name', {'lang': 'pt'}).text = self.rotulo or self.nome
        ET.SubElement(definicao, 'kindInformations')
        ET.SubElement(definicao, 'informations').text = 'Criado na bancada FreeEletroTech'
        descricao = ET.SubElement(definicao, 'description')
        for primitiva in self.primitivas:
            _primitiva_xml(descricao, primitiva)
        for terminal in self.terminais:
            ET.SubElement(descricao, 'terminal', {
                'x': f'{terminal.x:g}', 'y': f'{terminal.y:g}',
                'orientation': terminal.orientacao, 'uuid': _uuid(),
            })
        return ET.tostring(definicao, encoding='utf-8')

    # ---------- arquivo ----------
    def salvar(self, pasta: Path | str | None = None) -> Path:
        """Grava o símbolo na coleção do usuário (nunca sobrescreve)."""
        self.validar()
        raiz = Path(pasta) if pasta else PASTA_USUARIO
        destino_dir = raiz / (self.categoria or 'uhry')
        destino_dir.mkdir(parents=True, exist_ok=True)
        destino = destino_dir / f'{self.nome}.elmt'
        if destino.exists():
            raise ElementFormatError(f'Já existe um símbolo em {destino}')
        conteudo = self.para_xml()
        parse_element(conteudo)          # valida o XML antes de gravar
        destino.write_bytes(conteudo)
        return destino


def _primitiva_xml(pai, primitiva: Primitiva) -> None:
    estilo = ('line-style:normal;line-weight:normal;filling:none;color:black')
    if primitiva.tipo == 'line':
        ET.SubElement(pai, 'line', {
            'x1': f'{primitiva.x:g}', 'y1': f'{primitiva.y:g}',
            'x2': f'{primitiva.x2:g}', 'y2': f'{primitiva.y2:g}',
            'length1': '1.5', 'length2': '1.5', 'end1': 'none', 'end2': 'none',
            'antialias': 'false', 'style': estilo,
        })
    elif primitiva.tipo == 'rect':
        ET.SubElement(pai, 'rect', {
            'x': f'{primitiva.x:g}', 'y': f'{primitiva.y:g}',
            'width': f'{primitiva.x2:g}', 'height': f'{primitiva.y2:g}',
            'style': estilo, 'antialias': 'false',
        })
    elif primitiva.tipo == 'circle':
        ET.SubElement(pai, 'circle', {
            'x': f'{primitiva.x:g}', 'y': f'{primitiva.y:g}',
            'diameter': f'{primitiva.x2:g}', 'style': estilo, 'antialias': 'true',
        })
    elif primitiva.tipo == 'polygon':
        ET.SubElement(pai, 'polygon', {
            'x1': f'{primitiva.x:g}', 'y1': f'{primitiva.y:g}',
            'x2': f'{primitiva.x2:g}', 'y2': f'{primitiva.y2:g}',
            'x3': f'{primitiva.x2:g}', 'y3': f'{primitiva.y:g}',
            'closed': 'true' if primitiva.fechado else 'false',
            'style': estilo, 'antialias': 'false',
        })
    elif primitiva.tipo == 'text':
        ET.SubElement(pai, 'input', {
            'x': f'{primitiva.x:g}', 'y': f'{primitiva.y:g}',
            'size': '9', 'text': primitiva.texto or '_', 'tagg': 'label',
        })


def abrir(caminho: Path | str) -> SimboloNovo:
    """Carrega um .elmt existente para edição (primitivas simples + terminais)."""
    caminho = Path(caminho)
    raiz = parse_element(caminho.read_bytes())
    xml = ET.fromstring(caminho.read_bytes())
    if xml.tag != 'definition':
        raise ElementFormatError('Arquivo .elmt sem <definition>')
    simbolo = SimboloNovo(
        nome=caminho.stem,
        rotulo=(xml.findtext('./names/name') or caminho.stem),
        categoria=caminho.parent.name,
        largura=float(xml.get('width', '40')),
        altura=float(xml.get('height', '40')),
        hotspot_x=float(xml.get('hotspot_x', '0')),
        hotspot_y=float(xml.get('hotspot_y', '0')),
        version=xml.get('version', '0.4'),
        link_type=xml.get('link_type', 'simple'),
        primitivas=[], terminais=[],
    )
    descricao = xml.find('description')
    if descricao is not None:
        for no in descricao:
            if no.tag == 'line':
                simbolo.primitivas.append(Primitiva(
                    'line', float(no.get('x1', 0)), float(no.get('y1', 0)),
                    float(no.get('x2', 0)), float(no.get('y2', 0))))
            elif no.tag == 'rect':
                simbolo.primitivas.append(Primitiva(
                    'rect', float(no.get('x', 0)), float(no.get('y', 0)),
                    float(no.get('width', 0)), float(no.get('height', 0))))
            elif no.tag == 'circle':
                simbolo.primitivas.append(Primitiva(
                    'circle', float(no.get('x', 0)), float(no.get('y', 0)),
                    float(no.get('diameter', 0)), 0.0))
            elif no.tag == 'terminal':
                simbolo.terminais.append(TerminalSimbolo(
                    float(no.get('x', 0)), float(no.get('y', 0)),
                    no.get('orientation', 'n'), no.get('name', '_')))
    return simbolo
