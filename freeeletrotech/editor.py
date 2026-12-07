"""Conservative QElectroTech XML editor: edits copies, never source files.

Only component placement and existing dynamic text contents are supported.
Moving a component with connected conductors is deliberately prohibited until
an electrically correct QET routing engine is available.
"""
from __future__ import annotations

from copy import deepcopy
from io import BytesIO
from math import isfinite
from pathlib import Path
import os
import xml.etree.ElementTree as ET

from .project import MAX_PROJECT_BYTES, ProjectFormatError, parse_project, terminal_world
from .qet import ElementFormatError, load_element


_MODELO_CONDUTOR = {
    'condsize': '1', 'cable': '', 'onetextperfolio': '1', 'vertical-alignment': 'AlignLeft',
    'horizrotatetext': '0', 'bicolor': 'false', 'bus': '', 'dash-size': '2', 'numsize': '5',
    'horizontal-alignment': 'AlignTop', 'function': '', 'conductor_color': '',
    'conductor_section': '', 'text_color': '#000000', 'color2': '#000000',
    'tension_protocol': '', 'displaytext': '1', 'formula': '', 'vertirotatetext': '270',
    'num': '', 'type': 'multi',
}


def _novo_uuid() -> str:
    from uuid import uuid4
    return '{' + str(uuid4()) + '}'


MODELO_PROJETO = """<?xml version="1.0" encoding="UTF-8"?>
<project title="{titulo}" version="0.90">
  <titleblocktemplates/>
  <properties/>
  <newdiagrams/>
  <diagram title="{folha}" cols="18" colsize="60" rows="9" rowsize="80" height="740"
           folio="%id" order="1" indexrev="1.0" date="" author="" plant="" locmach=""
           filename="" displaycols="true" displayrows="true" displayAt="bottom"
           titleblocktemplate="DIN A4 ISO" titleblocktemplateCollection="embedded"
           freezeNewElement="false" freezeNewConductor="false" auto_page_num=""/>
</project>
"""


class EditError(ValueError):
    """Unsupported or unsafe editing operation."""


class EditableProject:
    def __init__(self, data: bytes, source: Path | None = None):
        self._original = data
        self.source = Path(source).resolve() if source else None
        self._root = self._validated_root(data)
        self._para_interno(self._root)
        self._canonical_original = self.data
        self._original_bytes = self._canonical_original
        self._history: list[bytes] = []
        self._rotulos: list[str] = []
        self._rotulos_refazer: list[str] = []
        self._future: list[bytes] = []
        self.dirty = False

    # ---------- conversão de terminais: modelo interno <-> formato QET ----------
    # Interno: x/y do terminal relativos ao HOTSPOT (usado pelo desenho e pelos fios).
    # QET:     x/y no referencial do símbolo, recuados 4 unidades para dentro dele,
    #          com ids em base zero e apenas os atributos id/x/y/orientation.
    RECUO_TERMINAL = 4.0

    @staticmethod
    def _definicoes(root: ET.Element) -> dict:
        """basename -> {hotspot, terminais} a partir da coleção e da biblioteca."""
        from pathlib import Path as _Path
        mapa = {}
        for categoria in root.iter('category'):
            for entrada in categoria.findall('element'):
                d = entrada.find('definition')
                if d is None:
                    continue
                terminais = []
                for secao in (d.findall('./terminals/terminal'),
                              d.findall('./description/terminal')):
                    for t in secao:
                        terminais.append((float(t.get('x', '0') or 0),
                                          float(t.get('y', '0') or 0),
                                          str(t.get('orientation', 'n'))))
                mapa[entrada.get('name')] = {
                    'hotspot': (float(d.get('hotspot_x', '0') or 0),
                                float(d.get('hotspot_y', '0') or 0)),
                    'terminais': terminais,
                }
        if not mapa:
            return mapa
        # completa com a biblioteca do sistema quando o símbolo não veio embutido
        for diagram in root.findall('diagram'):
            for elemento in diagram.findall('./elements/element'):
                tipo = elemento.get('type') or ''
                nome = tipo.rsplit('/', 1)[-1]
                if nome in mapa or not tipo.startswith('embed://'):
                    continue
                caminho = _Path('/usr/share/qelectrotech/elements') / tipo[len('embed://'):]
                if not caminho.is_file():
                    continue
                try:
                    d = ET.parse(caminho).getroot()
                except (ET.ParseError, OSError):
                    continue
                terminais = []
                for secao in (d.findall('./terminals/terminal'),
                              d.findall('./description/terminal')):
                    for t in secao:
                        terminais.append((float(t.get('x', '0') or 0),
                                          float(t.get('y', '0') or 0),
                                          str(t.get('orientation', 'n'))))
                mapa[nome] = {'hotspot': (float(d.get('hotspot_x', '0') or 0),
                                          float(d.get('hotspot_y', '0') or 0)),
                              'terminais': terminais}
        return mapa

    @staticmethod
    def _recuo(orientacao: str) -> tuple[float, float]:
        """Deslocamento de 4 unidades do ponto do terminal para dentro do símbolo."""
        recuo = EditableProject.RECUO_TERMINAL
        if orientacao in ('n', '0'):
            return (0.0, recuo)
        if orientacao in ('s', '2'):
            return (0.0, -recuo)
        if orientacao in ('e', '1'):
            return (-recuo, 0.0)
        if orientacao in ('w', '3'):
            return (recuo, 0.0)
        return (0.0, 0.0)

    @classmethod
    def _para_qet(cls, root: ET.Element) -> ET.Element:
        """Cópia do projeto com os terminais no formato que o QET espera."""
        definicoes = cls._definicoes(root)
        copia = deepcopy(root)
        contador = 0
        for diagram in copia.findall('diagram'):
            mapa_ids = {}
            for elemento in diagram.findall('./elements/element'):
                nome = (elemento.get('type') or '').rsplit('/', 1)[-1]
                info = definicoes.get(nome)
                terminais = elemento.find('terminals')
                if terminais is None:
                    terminais = ET.SubElement(elemento, 'terminals')
                convertidos = []
                for indice, terminal in enumerate(list(terminais)):
                    orientacao = terminal.get('orientation', '0')
                    x = float(terminal.get('x', '0') or 0)
                    y = float(terminal.get('y', '0') or 0)
                    if info is not None:
                        hx, hy = info['hotspot']
                        definicao = info['terminais'][indice] if indice < len(info['terminais']) else None
                        if definicao is not None:
                            # o QET exige orientação NUMÉRICA na instância
                            orientacao = cls._ORIENTACAO_NUM.get(str(definicao[2]), orientacao)
                        orientacao = str(cls._ORIENTACAO_NUM.get(str(orientacao), 0))
                        dx, dy = cls._recuo(orientacao)
                        x = x + hx + dx
                        y = y + hy + dy
                    antigo = terminal.get('id')
                    if antigo:
                        mapa_ids[antigo] = str(contador)
                    convertidos.append({
                        'id': str(contador), 'x': f'{x:.9g}', 'y': f'{y:.9g}',
                        'orientation': orientacao,
                    })
                    contador += 1
                for terminal in list(terminais):
                    terminais.remove(terminal)
                for atributos in convertidos:
                    ET.SubElement(terminais, 'terminal', atributos)
            # os condutores da folha precisam apontar para os novos ids
            for condutor in diagram.findall('./conductors/conductor'):
                for campo in ('terminal1', 'terminal2'):
                    atual = condutor.get(campo)
                    if atual in mapa_ids:
                        condutor.set(campo, mapa_ids[atual])
        return copia

    @classmethod
    def _para_interno(cls, root: ET.Element) -> None:
        """Converte terminais no formato do QET para o modelo interno (in place).

        A decisão é por ARQUIVO: só converte se a maioria dos elementos estiver no
        formato do QET. Projetos antigos (hotspot-relativo, como o industrial.qet)
        ficam intocados.
        """
        definicoes = cls._definicoes(root)
        candidatos = []
        no_formato_qet = 0
        for diagram in root.findall('diagram'):
            for elemento in diagram.findall('./elements/element'):
                nome = (elemento.get('type') or '').rsplit('/', 1)[-1]
                info = definicoes.get(nome)
                terminais = elemento.find('terminals')
                if info is None or terminais is None or not list(terminais):
                    continue
                lista = list(terminais)
                if len(lista) > len(info['terminais']):
                    continue
                combina = True
                for indice, terminal in enumerate(lista):
                    def_x, def_y, orientacao = info['terminais'][indice]
                    dx, dy = cls._recuo(orientacao)
                    if (abs(float(terminal.get('x', '0') or 0) - (def_x + dx)) > 0.01 or
                            abs(float(terminal.get('y', '0') or 0) - (def_y + dy)) > 0.01):
                        combina = False
                        break
                candidatos.append((elemento, info))
                if combina:
                    no_formato_qet += 1
        if not candidatos or no_formato_qet * 2 < len(candidatos):
            return
        for elemento, info in candidatos:
            hx, hy = info['hotspot']
            for indice, terminal in enumerate(list(elemento.find('terminals'))):
                if indice >= len(info['terminais']):
                    break
                def_x, def_y, _orientacao = info['terminais'][indice]
                terminal.set('x', f'{def_x - hx:.9g}')
                terminal.set('y', f'{def_y - hy:.9g}')

    @staticmethod
    def _validated_root(data: bytes) -> ET.Element:
        parse_project(data)  # reject DTD/ENTITY, bad XML, invalid values and size
        return ET.fromstring(data.decode('utf-8-sig'))

    @classmethod
    def open(cls, path: str | Path) -> 'EditableProject':
        source = Path(path)
        if source.stat().st_size > MAX_PROJECT_BYTES:
            raise ProjectFormatError('Projeto maior que o limite de 32 MiB')
        return cls(source.read_bytes(), source)

    _SVG_NS = 'http://www.w3.org/2000/svg'

    @classmethod
    def _serialize(cls, root: ET.Element) -> bytes:
        """Serializa o QET sem herdar namespaces registrados por outras bancadas.

        O módulo de prévia SVG registra o namespace padrão no ElementTree global;
        sem este cuidado o arquivo salvo sairia com xmlns de SVG na raiz e o
        QElectroTech não o abriria.
        """
        mapa = getattr(ET, '_namespace_map', None)
        salvo = dict(mapa) if isinstance(mapa, dict) else None
        try:
            if isinstance(mapa, dict):
                # O carimbo do QET embute um <svg xmlns="...">: sem prefixo o
                # ElementTree sobe a declaração para a raiz e quebra o .qet.
                for prefix, uri in list(mapa.items()):
                    if uri == cls._SVG_NS:
                        del ET._namespace_map[prefix]
                ET._namespace_map[cls._SVG_NS] = 'svg' 
            buffer = BytesIO()
            ET.ElementTree(root).write(buffer, encoding='utf-8', xml_declaration=True)
            return cls._restore_embedded_svg(buffer.getvalue())
        finally:
            if salvo is not None:
                ET._namespace_map = salvo

    @classmethod
    def _restore_embedded_svg(cls, dados: bytes) -> bytes:
        """Devolve o SVG embutido ao formato original (xmlns local, sem prefixo)."""
        if b'xmlns:svg=' not in dados:
            return dados
        dados = dados.replace(b' xmlns:svg="' + cls._SVG_NS.encode() + b'"', b'', 1)
        dados = dados.replace(b'<svg:svg', b'<svg xmlns="' + cls._SVG_NS.encode() + b'"', 1)
        dados = dados.replace(b'</svg:svg>', b'</svg>')
        dados = dados.replace(b'<svg:', b'<').replace(b'</svg:', b'</')
        return dados

    @property
    def data(self) -> bytes:
        return self._serialize(self._root)

    @property
    def project(self):
        return parse_project(self.data)

    @property
    def undo_label(self) -> str:
        return self._rotulos[-1] if getattr(self, '_rotulos', None) else ''

    @property
    def redo_label(self) -> str:
        return self._rotulos_refazer[-1] if getattr(self, '_rotulos_refazer', None) else ''

    @property
    def can_undo(self) -> bool:
        return bool(self._history)

    @property
    def can_redo(self) -> bool:
        return bool(self._future)

    def component_position(self, sheet_index: int, component_index: int) -> tuple[float, float]:
        """Return coordinates from the editable XML (not the stale preview)."""
        element = self._element(sheet_index, component_index)
        return float(element.get('x', '0')), float(element.get('y', '0'))

    def _element(self, sheet_index: int, component_index: int) -> ET.Element:
        diagrams = self._root.findall('diagram')
        if sheet_index < 0 or sheet_index >= len(diagrams):
            raise EditError('Folha inexistente')
        components = diagrams[sheet_index].findall('./elements/element')
        if component_index < 0 or component_index >= len(components):
            raise EditError('Componente inexistente')
        return components[component_index]

    # ---------- geometria elétrica ----------
    def _diagram(self, sheet_index: int) -> ET.Element:
        diagrams = self._root.findall('diagram')
        if sheet_index < 0 or sheet_index >= len(diagrams):
            raise EditError('Folha inexistente')
        return diagrams[sheet_index]

    @staticmethod
    def _terminal_positions(diagram: ET.Element) -> dict[str, tuple[float, float]]:
        positions: dict[str, tuple[float, float]] = {}
        for component in diagram.findall('./elements/element'):
            cx = float(component.get('x', '0') or 0)
            cy = float(component.get('y', '0') or 0)
            giros = int(float(component.get('orientation', '0') or 0)) % 4
            for terminal in component.findall('./terminals/terminal'):
                lx = float(terminal.get('x', '0') or 0)
                ly = float(terminal.get('y', '0') or 0)
                for _ in range(giros):
                    lx, ly = -ly, lx
                x = cx + lx
                y = cy + ly
                for key in (terminal.get('id'), terminal.get('uuid')):
                    if key:
                        positions[key] = (x, y)
        return positions

    @staticmethod
    def _component_terminal_ids(element: ET.Element) -> set[str]:
        ids: set[str] = set()
        for terminal in element.findall('./terminals/terminal'):
            for key in ('id', 'uuid'):
                value = terminal.get(key)
                if value:
                    ids.add(value)
        return ids

    @staticmethod
    def _wire_points(wire: ET.Element,
                     positions: dict[str, tuple[float, float]]) -> list[tuple[float, float]] | None:
        start = positions.get(wire.get('terminal1', ''))
        if start is None:
            return None
        points = [start]
        x, y = start
        for segment in wire.findall('segment'):
            try:
                length = float(segment.get('length', '0') or 0)
            except ValueError:
                return None
            orientation = segment.get('orientation', '')
            if orientation == 'horizontal':
                x += length
            elif orientation == 'vertical':
                y += length
            else:
                return None
            points.append((x, y))
        end = positions.get(wire.get('terminal2', ''))
        if end is not None:
            points.append(end)
        return points

    @staticmethod
    def _simplify(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        clean: list[tuple[float, float]] = []
        for point in points:
            if not clean or abs(clean[-1][0] - point[0]) > 1e-9 or abs(clean[-1][1] - point[1]) > 1e-9:
                clean.append(point)
        changed = True
        while changed and len(clean) > 2:
            changed = False
            for i in range(1, len(clean) - 1):
                a, b, c = clean[i - 1], clean[i], clean[i + 1]
                if (abs(a[0] - b[0]) < 1e-9 and abs(b[0] - c[0]) < 1e-9) or \
                   (abs(a[1] - b[1]) < 1e-9 and abs(b[1] - c[1]) < 1e-9):
                    del clean[i]
                    changed = True
                    break
        return clean

    @staticmethod
    def _orthogonalize(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = [points[0]]
        for point in points[1:]:
            a = out[-1]
            if abs(a[0] - point[0]) > 1e-9 and abs(a[1] - point[1]) > 1e-9:
                out.append((point[0], a[1]))
            out.append(point)
        return out

    @staticmethod
    def _write_segments(wire: ET.Element, points: list[tuple[float, float]]) -> None:
        for segment in wire.findall('segment'):
            wire.remove(segment)
        index = len(wire)
        for position, child in enumerate(list(wire)):
            if child.tag == 'sequentialNumbers':
                index = position
                break
        for a, b in zip(points, points[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            if abs(dx) < 1e-9 and abs(dy) < 1e-9:
                continue
            if abs(dy) < 1e-9:
                pairs = [('horizontal', dx)]
            elif abs(dx) < 1e-9:
                pairs = [('vertical', dy)]
            else:
                pairs = [('horizontal', dx), ('vertical', dy)]
            for orientation, length in pairs:
                element = ET.Element('segment', {'orientation': orientation,
                                                 'length': f'{length:.9g}'})
                wire.insert(index, element)
                index += 1

    def _reroute_wires(self, diagram: ET.Element, element: ET.Element,
                       before: dict[int, list[tuple[float, float]]],
                       moved_two: bool) -> list[int]:
        """Reconecta os condutores ligados ao componente movido/rotacionado."""
        positions = self._terminal_positions(diagram)
        ids = self._component_terminal_ids(element)
        touched: list[int] = []
        for index, wire in enumerate(diagram.findall('./conductors/conductor')):
            t1, t2 = wire.get('terminal1', ''), wire.get('terminal2', '')
            if t1 not in ids and t2 not in ids:
                continue
            points = before.get(index)
            if not points or len(points) < 2:
                continue
            new_start = positions.get(t1)
            new_end = positions.get(t2)
            inicio_movido = t1 in ids
            fim_movido = t2 in ids
            if inicio_movido and fim_movido:
                # componente moveu os dois terminais: preserva o traçado relativo
                continue
            if fim_movido and new_end is not None:
                points = points[:-1] + [new_end]
            elif inicio_movido and new_start is not None:
                # reconstrói a partir da ponta fixa (terminal2) e inverte de volta
                inv = list(reversed(points[:-1])) + [new_start]
                points = list(reversed(inv))
            points = self._simplify(self._orthogonalize(points))
            self._write_segments(wire, points)
            touched.append(index)
        return touched

    def _capture_wires(self, diagram: ET.Element, element: ET.Element) -> dict[int, list[tuple[float, float]]]:
        positions = self._terminal_positions(diagram)
        ids = self._component_terminal_ids(element)
        before: dict[int, list[tuple[float, float]]] = {}
        for index, wire in enumerate(diagram.findall('./conductors/conductor')):
            if wire.get('terminal1', '') in ids or wire.get('terminal2', '') in ids:
                points = self._wire_points(wire, positions)
                if points:
                    before[index] = points
        return before

    def move_component(self, sheet_index: int, component_index: int,
                       x: float, y: float) -> list[int]:
        """Move o componente e reconecta os condutores ligados aos seus terminais."""
        element = self._element(sheet_index, component_index)
        if not all(isfinite(v) and abs(v) <= 20000 for v in (x, y)):
            raise EditError('Coordenadas inválidas')
        if (float(element.get('x', '0')), float(element.get('y', '0'))) == (x, y):
            return []
        diagram = self._diagram(sheet_index)
        before = self._capture_wires(diagram, element)
        self._checkpoint('Mover componente')
        element.set('x', f'{x:.9g}')
        element.set('y', f'{y:.9g}')
        return self._reroute_wires(diagram, element, before, moved_two=False)

    # ---------- seleção múltipla: mover, alinhar, distribuir ----------
    def move_components(self, sheet_index: int, indices, dx: float, dy: float) -> int:
        """Move vários componentes numa única transação de desfazer."""
        if not all(isfinite(v) and abs(v) <= 20000 for v in (dx, dy)):
            raise EditError('Deslocamento inválido')
        diagram = self._diagram(sheet_index)
        elementos = []
        for indice in sorted(set(int(i) for i in indices)):
            elemento = self._element(sheet_index, indice)
            x = float(elemento.get('x', '0') or 0) + dx
            y = float(elemento.get('y', '0') or 0) + dy
            if abs(x) > 20000 or abs(y) > 20000:
                raise EditError('O movimento sairia da área da folha')
            elementos.append((elemento, x, y))
        if not elementos:
            return 0
        self._checkpoint('Mover componente')
        for elemento, x, y in elementos:
            antes = self._capture_wires(diagram, elemento)
            elemento.set('x', f'{x:.9g}')
            elemento.set('y', f'{y:.9g}')
            self._reroute_wires(diagram, elemento, antes, moved_two=False)
        return len(elementos)

    def align_components(self, sheet_index: int, indices, modo: str) -> int:
        """Alinha à esquerda/direita/topo/base/centro (h ou v)."""
        modos = {'esquerda', 'direita', 'topo', 'base', 'centro_h', 'centro_v'}
        if modo not in modos:
            raise EditError('Modo de alinhamento inválido')
        elementos = [self._element(sheet_index, int(i)) for i in sorted(set(indices))]
        if len(elementos) < 2:
            raise EditError('Selecione pelo menos dois componentes')
        xs = [float(e.get('x', '0') or 0) for e in elementos]
        ys = [float(e.get('y', '0') or 0) for e in elementos]
        alvo_x = {'esquerda': min(xs), 'direita': max(xs),
                  'centro_h': (min(xs) + max(xs)) / 2}.get(modo)
        alvo_y = {'topo': min(ys), 'base': max(ys),
                  'centro_v': (min(ys) + max(ys)) / 2}.get(modo)
        diagram = self._diagram(sheet_index)
        self._checkpoint('Alinhar componentes')
        for elemento in elementos:
            antes = self._capture_wires(diagram, elemento)
            x = float(elemento.get('x', '0') or 0)
            y = float(elemento.get('y', '0') or 0)
            novo_x = alvo_x if alvo_x is not None else x
            novo_y = alvo_y if alvo_y is not None else y
            elemento.set('x', f'{novo_x:.9g}')
            elemento.set('y', f'{novo_y:.9g}')
            self._reroute_wires(diagram, elemento, antes, moved_two=False)
        return len(elementos)

    def distribute_components(self, sheet_index: int, indices, eixo: str = 'horizontal') -> int:
        """Distribui com espaçamento igual (horizontal ou vertical)."""
        if eixo not in ('horizontal', 'vertical'):
            raise EditError('Eixo inválido')
        elementos = [self._element(sheet_index, int(i)) for i in sorted(set(indices))]
        if len(elementos) < 3:
            raise EditError('Selecione pelo menos três componentes para distribuir')
        chave = 'x' if eixo == 'horizontal' else 'y'
        ordenados = sorted(elementos, key=lambda e: float(e.get(chave, '0') or 0))
        valores = [float(e.get(chave, '0') or 0) for e in ordenados]
        inicio, fim = valores[0], valores[-1]
        passo = (fim - inicio) / (len(ordenados) - 1)
        diagram = self._diagram(sheet_index)
        self._checkpoint('Distribuir componentes')
        for posicao, elemento in enumerate(ordenados):
            antes = self._capture_wires(diagram, elemento)
            alvo = inicio + passo * posicao
            elemento.set(chave, f'{alvo:.9g}')
            self._reroute_wires(diagram, elemento, antes, moved_two=False)
        return len(ordenados)

    def rotate_component(self, sheet_index: int, component_index: int) -> list[int]:
        """Gira o componente 90° e reconecta os condutores ligados."""
        element = self._element(sheet_index, component_index)
        try:
            current = int(element.get('orientation', '0'))
        except ValueError as exc:
            raise EditError('Orientação do componente inválida') from exc
        diagram = self._diagram(sheet_index)
        before = self._capture_wires(diagram, element)
        self._checkpoint('Girar componente')
        # O QET guarda o terminal no referencial do símbolo e aplica o giro pelo
        # atributo orientation: aqui só mudamos a orientação e refazemos os fios.
        element.set('orientation', str((current + 1) % 4))
        return self._reroute_wires(diagram, element, before, moved_two=False)

    def component_has_wires(self, sheet_index: int, component_index: int) -> bool:
        element = self._element(sheet_index, component_index)
        diagram = self._diagram(sheet_index)
        ids = self._component_terminal_ids(element)
        if not ids:
            return False
        return any(w.get('terminal1') in ids or w.get('terminal2') in ids
                   for w in diagram.findall('./conductors/conductor'))

    def component_info(self, sheet_index: int, component_index: int) -> dict:
        """Dados do componente para o painel de propriedades (somente leitura + textos)."""
        element = self._element(sheet_index, component_index)
        textos = self._text_nodes(element)
        return {
            'indice': component_index,
            'tipo': element.get('type', ''),
            'simbolo': element.get('type', '').rsplit('/', 1)[-1] or '—',
            'x': float(element.get('x', '0') or 0),
            'y': float(element.get('y', '0') or 0),
            'orientacao': int(float(element.get('orientation', '0') or 0)) % 4,
            'identificacao': (''.join(textos[0].itertext()) if textos else ''),
            'textos': [''.join(t.itertext()) for t in textos],
            'atributos': [(info.get('name', ''), ''.join(info.itertext()))
                          for info in element.findall('./elementInformations/elementInformation')],
            'tem_fios': self.component_has_wires(sheet_index, component_index),
        }

    def _text_nodes(self, element):
        return [text for field in element.findall('./dynamic_texts/dynamic_elmt_text')
                for text in [field.find('text')] if text is not None]

    def set_orientation(self, sheet_index: int, component_index: int, orientacao: int) -> None:
        """Define a rotação (0..3) e refaz os condutores ligados."""
        if int(orientacao) not in (0, 1, 2, 3):
            raise EditError('Orientação inválida (use 0, 1, 2 ou 3)')
        element = self._element(sheet_index, component_index)
        orientacao = int(orientacao) % 4
        if element.get('orientation', '0') == str(orientacao):
            return
        diagram = self._diagram(sheet_index)
        before = self._capture_wires(diagram, element)
        self._checkpoint('Orientação')
        element.set('orientation', str(orientacao))
        self._reroute_wires(diagram, element, before, moved_two=False)

    def set_position(self, sheet_index: int, component_index: int, x: float, y: float) -> None:
        if not all(isfinite(v) and abs(v) <= 20000 for v in (x, y)):
            raise EditError('Coordenadas inválidas')
        element = self._element(sheet_index, component_index)
        if abs(float(element.get('x', '0')) - x) < 1e-9 and abs(float(element.get('y', '0')) - y) < 1e-9:
            return
        self.move_component(sheet_index, component_index, x, y)

    def set_information(self, sheet_index: int, component_index: int, nome: str, valor: str) -> None:
        """Edita (ou cria) um atributo do elemento, ex.: label, function, fabricante."""
        if not nome or not isinstance(nome, str) or len(nome) > 60:
            raise EditError('Nome de atributo inválido')
        if not isinstance(valor, str) or len(valor) > 200 or any(ord(c) < 32 for c in valor):
            raise EditError('Valor de atributo inválido')
        element = self._element(sheet_index, component_index)
        informacoes = element.find('elementInformations')
        if informacoes is None:
            informacoes = ET.SubElement(element, 'elementInformations')
        alvo = None
        for info in informacoes.findall('elementInformation'):
            if (info.get('name') or '') == nome:
                alvo = info
                break
        if alvo is None:
            self._checkpoint('Editar informação')
            alvo = ET.SubElement(informacoes, 'elementInformation',
                                 {'name': nome, 'show': '1'})
            alvo.text = valor
            return
        if ''.join(alvo.itertext()) == valor:
            return
        self._checkpoint('Editar informação')
        alvo.text = valor

    def text_fields(self, sheet_index: int, component_index: int) -> list[str]:
        element = self._element(sheet_index, component_index)
        return [''.join(text.itertext()) if text is not None else ''
                for field in element.findall('./dynamic_texts/dynamic_elmt_text')
                for text in [field.find('text')]]

    def set_text(self, sheet_index: int, component_index: int,
                 field_index: int, value: str) -> None:
        element = self._element(sheet_index, component_index)
        fields = element.findall('./dynamic_texts/dynamic_elmt_text')
        if not 0 <= field_index < len(fields):
            raise EditError('Campo de texto inexistente')
        if not isinstance(value, str) or len(value) > 500 or any(
                ord(c) < 32 and c not in '\t\n' for c in value):
            raise EditError('Texto inválido ou maior que 500 caracteres')
        text = fields[field_index].find('text')
        if text is None:
            raise EditError('Campo sem nó de texto editável')
        if ''.join(text.itertext()) == value:
            return
        # Don't silently delete nested XML formatting/variables.
        if list(text):
            raise EditError('Este campo contém XML interno; edição ainda não suportada')
        self._checkpoint('Editar texto')
        text.text = value


    # ---------- inserção de símbolos da biblioteca ----------
    _ORIENTACAO_NUM = {'n': 0, 'e': 1, 's': 2, 'w': 3, '0': 0, '1': 1, '2': 2, '3': 3}

    def _collection(self, criar: bool = True) -> ET.Element | None:
        collection = self._root.find('collection')
        if collection is None and criar:
            collection = ET.SubElement(self._root, 'collection')
        return collection

    def _embedar_simbolo(self, caminho, categoria: str = 'import') -> str:
        """Embute o .elmt espelhando as pastas da biblioteca, como o QET faz.

        O QET resolve ``embed://import/<caminho>`` percorrendo as categorias
        aninhadas e grava as **pastas** com ``&`` no lugar de ``_``
        (ex.: ``200_fuses&protective_gears``). O nome do arquivo mantém o
        underscore. Sem isso o QET acha os terminais mas não desenha o símbolo.
        """
        from pathlib import Path as _Path
        caminho = _Path(caminho)
        biblioteca = _Path('/usr/share/qelectrotech/elements')
        try:
            partes = caminho.relative_to(biblioteca).parts
        except ValueError:
            partes = (caminho.name,)

        def _nome_qet(pasta: str) -> str:
            return pasta.replace('_', '&')

        collection = self._collection()
        raiz = None
        for candidato in collection.findall('category'):
            if (candidato.get('name') or '') == categoria:
                raiz = candidato
                break
        if raiz is None:
            raiz = ET.SubElement(collection, 'category', {'name': categoria})
        atual = raiz
        for pasta in partes[:-1]:
            alvo = _nome_qet(pasta)
            proximo = None
            for filho in atual.findall('category'):
                if (filho.get('name') or '') in (alvo, pasta):
                    proximo = filho
                    break
            if proximo is None:
                proximo = ET.SubElement(atual, 'category', {'name': alvo})
            atual = proximo
        nome = partes[-1]
        tipo = 'embed://' + '/'.join([categoria] + [_nome_qet(p) for p in partes[:-1]] + [nome])
        for entrada in atual.findall('element'):
            if (entrada.get('name') or '') == nome:
                return tipo
        try:
            definicao = ET.parse(caminho).getroot()
        except (ET.ParseError, OSError) as exc:
            raise ElementFormatError(f'Símbolo inválido: {caminho.name}') from exc
        if definicao.tag != 'definition':
            raise ElementFormatError('Arquivo .elmt sem <definition>')
        # Símbolos com ic="true" derrubam o carregamento do QET (0.90) quando
        # embutidos: a bancada os embute como símbolo simples.
        if definicao.get('ic') == 'true':
            definicao.attrib.pop('ic', None)
        entrada = ET.SubElement(atual, 'element', {'name': nome})
        entrada.append(definicao)
        return tipo

    @staticmethod
    def _terminais_da_definicao(caminho) -> list[dict]:
        """Terminais do .elmt com uuid/nome/tipo (formato 0.90 do QET)."""
        try:
            raiz = ET.parse(caminho).getroot()
        except (ET.ParseError, OSError):
            return []
        itens = []
        for secao in (raiz.findall('terminals/terminal'),
                      raiz.findall('description/terminal')):
            for terminal in secao:
                itens.append({
                    'x': float(terminal.get('x', '0') or 0),
                    'y': float(terminal.get('y', '0') or 0),
                    'orientation': terminal.get('orientation', 'n'),
                    'uuid': terminal.get('uuid', ''),
                    'name': terminal.get('name', ''),
                    'type': terminal.get('type', ''),
                })
        return itens

    def _proximo_id_terminal(self, diagram: ET.Element) -> int:
        """IDs de terminal começam em 1: o QET trata 0 como "sem terminal"."""
        maior = 0
        for terminal in diagram.findall('.//terminals/terminal'):
            valor = terminal.get('id', '')
            if valor.isdigit():
                maior = max(maior, int(valor))
        return maior + 1

    def add_component(self, sheet_index: int, caminho_simbolo, x: float, y: float,
                      orientation: int = 0, identificacao: str = '',
                      categoria: str = 'import') -> int:
        """Insere um símbolo da biblioteca como elemento novo do projeto."""
        elemento = load_element(caminho_simbolo)  # valida antes de alterar o projeto
        if not all(isfinite(v) and abs(v) <= 20000 for v in (x, y)):
            raise EditError('Coordenadas inválidas')
        tipo = self._embedar_simbolo(caminho_simbolo, categoria)
        diagram = self._diagram(sheet_index)
        self._checkpoint('Inserir símbolo')
        elements = diagram.find('elements')
        if elements is None:
            elements = ET.Element('elements')
            diagram.insert(0, elements)
        base_id = self._proximo_id_terminal(diagram)
        componente = ET.SubElement(elements, 'element', {
            'uuid': _novo_uuid(), 'type': tipo, 'x': f'{x:.9g}', 'y': f'{y:.9g}',
            'orientation': str(orientation % 4), 'z': '10', 'prefix': '',
            'freezeLabel': 'false',
        })
        sequenciais = ET.SubElement(componente, 'sequentialNumbers')
        for etiqueta in ('unit', 'unitFolio', 'ten', 'tenFolio', 'hundred', 'hundredFolio'):
            ET.SubElement(sequenciais, etiqueta)
        terminais = ET.SubElement(componente, 'terminals')
        definicao = self._terminais_da_definicao(caminho_simbolo)
        if not definicao:
            definicao = [{'x': t.x, 'y': t.y, 'orientation': t.orientation,
                          'uuid': '', 'name': '', 'type': ''}
                         for t in elemento.terminals]
        for indice, terminal in enumerate(definicao):
            orientacao = self._ORIENTACAO_NUM.get(str(terminal['orientation']), 0)
            atributos = {
                'x': f"{terminal['x'] - elemento.hotspot_x:.9g}",
                'y': f"{terminal['y'] - elemento.hotspot_y:.9g}",
                'name': terminal['name'] or '_', 'orientation': str(orientacao),
                'id': str(base_id + indice), 'number': '_', 'nameHidden': '0',
            }
            # UUID próprio por instância: o QET renova ao abrir, mas duplicar o
            # da definição deixa duas instâncias com o mesmo terminal (o que
            # confunde a ligação por UUID e a nossa auditoria).
            atributos['uuid'] = _novo_uuid()
            if terminal['type']:
                atributos['type'] = terminal['type']
            ET.SubElement(terminais, 'terminal', atributos)
        ET.SubElement(componente, 'inputs')
        textos = ET.SubElement(componente, 'dynamic_texts')
        if identificacao:
            texto = ET.SubElement(textos, 'dynamic_elmt_text', {
                'x': '0', 'y': '-10', 'rotation': '0', 'Halignment': 'AlignLeft',
                'Valignment': 'AlignTop', 'text_from': 'UserText', 'frame': 'false',
                'uuid': _novo_uuid(), 'font': 'Sans Serif,7,-1,5,50,0,0,0,0,0,Normal',
                'text_width': '-1', 'keep_visual_rotation': 'true',
            })
            ET.SubElement(texto, 'text').text = identificacao
        return len(elements.findall('element')) - 1

    # ---------- projeto novo ----------
    @staticmethod
    def novo_projeto(titulo: str = 'Novo projeto', folha: str = 'Folha 1') -> bytes:
        """Projeto novo a partir do modelo salvo pelo próprio QElectroTech.

        Usar o modelo do QET garante a mesma casca (titleblocktemplates,
        properties, newdiagrams e atributos do diagrama) — é o que faz o QET
        desenhar os símbolos que a bancada insere.
        """
        titulo = (titulo or 'Novo projeto').strip()[:120]
        folha = (folha or 'Folha 1').strip()[:120]
        modelo = Path(__file__).with_name('modelo_vazio.qet')
        if modelo.is_file():
            raiz = ET.parse(modelo).getroot()
            raiz.set('title', titulo)
            diagramas = raiz.findall('diagram')
            if diagramas:
                diagramas[0].set('title', folha)
                if not (diagramas[0].get('order') or '').strip():
                    diagramas[0].set('order', '1')
            return EditableProject._serialize(raiz)
        return MODELO_PROJETO.format(titulo=titulo.replace('"', "'"),
                                     folha=folha.replace('"', "'")).encode('utf-8')

    # ---------- referências cruzadas ----------
    def links_of(self, sheet_index: int, component_index: int) -> list:
        """UUIDs dos elementos vinculados (referências cruzadas)."""
        element = self._element(sheet_index, component_index)
        return [link.get('uuid') for link in element.findall('./links_uuids/link_uuid')]

    def link_elements(self, sheet_a: int, component_a: int,
                      sheet_b: int, component_b: int, group_index: int = -1) -> None:
        """Vincula dois elementos (ex.: bobina do contator ↔ contato auxiliar)."""
        a = self._element(sheet_a, component_a)
        b = self._element(sheet_b, component_b)
        uuid_a, uuid_b = a.get('uuid'), b.get('uuid')
        if not uuid_a or not uuid_b:
            raise EditError('Elemento sem UUID não pode ser vinculado')
        if uuid_a == uuid_b:
            raise EditError('Não é possível vincular um elemento a ele mesmo')
        if uuid_b in self.links_of(sheet_a, component_a):
            raise EditError('Estes elementos já estão vinculados')
        self._checkpoint('Referência cruzada')
        for elemento, alvo in ((a, uuid_b), (b, uuid_a)):
            secao = elemento.find('links_uuids')
            if secao is None:
                secao = ET.SubElement(elemento, 'links_uuids')
            novo = ET.SubElement(secao, 'link_uuid', {'uuid': alvo})
            if group_index >= 0:
                novo.set('group_index', str(group_index))

    def unlink_elements(self, sheet_index: int, component_index: int) -> int:
        """Remove todas as referências cruzadas do elemento (e dos parceiros)."""
        alvo = self._element(sheet_index, component_index)
        parceiros = self.links_of(sheet_index, component_index)
        if not parceiros:
            return 0
        self._checkpoint('Remover referência')
        for uuid_parceiro in parceiros:
            for diagram in self._root.findall('diagram'):
                for elemento in diagram.findall('./elements/element'):
                    if elemento.get('uuid') != uuid_parceiro:
                        continue
                    secao = elemento.find('links_uuids')
                    if secao is None:
                        continue
                    for link in list(secao.findall('link_uuid')):
                        if link.get('uuid') == alvo.get('uuid'):
                            secao.remove(link)
        secao = alvo.find('links_uuids')
        if secao is not None:
            alvo.remove(secao)
        return len(parceiros)

    # ---------- copiar / colar ----------
    def copy_component(self, sheet_index: int, component_index: int) -> str:
        """Devolve o XML do elemento (para colar em qualquer folha do projeto)."""
        element = self._element(sheet_index, component_index)
        return ET.tostring(element, encoding='unicode')

    def paste_component(self, sheet_index: int, xml: str, dx: float = 40.0,
                        dy: float = 40.0) -> int:
        """Cola um elemento copiado, com UUID e IDs de terminal novos."""
        try:
            original = ET.fromstring(xml)
        except ET.ParseError as exc:
            raise EditError('Conteúdo copiado inválido') from exc
        if original.tag != 'element':
            raise EditError('Conteúdo copiado não é um componente')
        diagram = self._diagram(sheet_index)
        base_id = self._proximo_id_terminal(diagram)
        self._checkpoint('Colar componente')
        novo = deepcopy(original)
        novo.set('uuid', _novo_uuid())
        novo.set('x', f'{float(novo.get("x", "0")) + dx:.9g}')
        novo.set('y', f'{float(novo.get("y", "0")) + dy:.9g}')
        for indice, terminal in enumerate(novo.findall('./terminals/terminal')):
            terminal.set('id', str(base_id + indice))
            if terminal.get('uuid'):
                terminal.set('uuid', _novo_uuid())
        for texto in novo.findall('./dynamic_texts/dynamic_elmt_text'):
            if texto.get('uuid'):
                texto.set('uuid', _novo_uuid())
        elements = diagram.find('elements')
        if elements is None:
            elements = ET.Element('elements')
            diagram.insert(0, elements)
        elements.append(novo)
        return len(elements.findall('element')) - 1

    # ---------- dados do carimbo ----------
    CAMPOS_CARIMBO = ('uhry-empresa', 'uhry-cliente', 'uhry-responsavel', 'uhry-escala')

    def properties(self) -> dict:
        secao = self._root.find('properties')
        if secao is None:
            return {}
        return {(prop.get('name') or ''): ''.join(prop.itertext())
                for prop in secao.findall('property')}

    def set_property(self, nome: str, valor: str) -> None:
        if not nome or len(nome) > 60 or not isinstance(valor, str) or len(valor) > 200:
            raise EditError('Campo de carimbo inválido')
        if any(ord(c) < 32 for c in valor):
            raise EditError('Valor com caracteres inválidos')
        secao = self._root.find('properties')
        if secao is None:
            secao = ET.Element('properties')
            self._root.insert(0, secao)
        for prop in secao.findall('property'):
            if (prop.get('name') or '') == nome:
                if ''.join(prop.itertext()) == valor:
                    return
                self._checkpoint('Alterar propriedade')
                prop.text = valor
                return
        self._checkpoint('Alterar propriedade')
        novo = ET.SubElement(secao, 'property', {'name': nome, 'show': '1'})
        novo.text = valor

    def set_titleblock(self, empresa: str = None, cliente: str = None,
                       responsavel: str = None, escala: str = None) -> None:
        """Edita o carimbo inteiro em **um** passo do histórico."""
        campos = [(nome, valor) for nome, valor in
                  (('uhry-empresa', empresa), ('uhry-cliente', cliente),
                   ('uhry-responsavel', responsavel), ('uhry-escala', escala))
                  if valor is not None]
        if not campos:
            return
        secao = self._root.find('properties')
        if secao is None:
            secao = ET.SubElement(self._root, 'properties')
        altera = False
        for nome, valor in campos:
            existente = next((p for p in secao.findall('property')
                              if (p.get('name') or '') == nome), None)
            if existente is not None and ''.join(existente.itertext()) == valor:
                continue
            altera = True
            break
        if not altera:
            return
        self._checkpoint('Editar carimbo')
        for nome, valor in campos:
            existente = next((p for p in secao.findall('property')
                              if (p.get('name') or '') == nome), None)
            if existente is not None:
                existente.text = valor
            else:
                novo = ET.SubElement(secao, 'property', {'name': nome, 'show': '1'})
                novo.text = valor

    # ---------- ponto de derivação ----------
    def _garantir_simbolo_juncao(self) -> str:
        from . import junction
        collection = self._collection()
        cat = None
        for candidato in collection.findall('category'):
            if (candidato.get('name') or '') == 'import':
                cat = candidato
                break
        if cat is None:
            cat = ET.SubElement(collection, 'category', {'name': 'import'})
        for elemento in cat.findall('element'):
            if elemento.get('name') == junction.NOME:
                return junction.TIPO
        entrada = ET.SubElement(cat, 'element', {'name': junction.NOME})
        from xml.etree import ElementTree as _ET
        entrada.append(_ET.fromstring(junction.DEFINICAO))
        return junction.TIPO

    def add_junction(self, sheet_index: int, x: float, y: float):
        """Cria um ponto de derivação e devolve (índice, {lado: id_terminal})."""
        from . import junction
        if not all(isfinite(v) and abs(v) <= 20000 for v in (x, y)):
            raise EditError('Coordenadas inválidas')
        tipo = self._garantir_simbolo_juncao()
        diagram = self._diagram(sheet_index)
        elements = diagram.find('elements')
        if elements is None:
            elements = ET.Element('elements')
            diagram.insert(0, elements)
        base_id = self._proximo_id_terminal(diagram)
        componente = ET.SubElement(elements, 'element', {
            'uuid': _novo_uuid(), 'type': tipo, 'x': f'{x:.9g}', 'y': f'{y:.9g}',
            'orientation': '0', 'z': '10', 'prefix': '', 'freezeLabel': 'false',
        })
        sequenciais = ET.SubElement(componente, 'sequentialNumbers')
        for etiqueta in ('unit', 'unitFolio', 'ten', 'tenFolio', 'hundred', 'hundredFolio'):
            ET.SubElement(sequenciais, etiqueta)
        terminais = ET.SubElement(componente, 'terminals')
        lados = ('n', 'e', 's', 'w')
        ids = {}
        for posicao, lado in enumerate(lados):
            dx, dy = junction.DESLOCAMENTOS[lado]
            identificador = str(base_id + posicao)
            ET.SubElement(terminais, 'terminal', {
                'x': f'{dx:.9g}', 'y': f'{dy:.9g}', 'name': '_',
                'orientation': str(posicao), 'id': identificador,
                'number': '_', 'nameHidden': '0',
            })
            ids[lado] = identificador
        ET.SubElement(componente, 'inputs')
        ET.SubElement(componente, 'dynamic_texts')
        return len(elements.findall('element')) - 1, ids

    def _novo_condutor(self, diagram, terminal1, terminal2, pontos) -> int:
        conductors = diagram.find('conductors')
        if conductors is None:
            conductors = ET.SubElement(diagram, 'conductors')
        atributos = dict(_MODELO_CONDUTOR)
        atributos.update({'terminal1': terminal1, 'terminal2': terminal2,
                          'x': '0', 'y': '0', 'uuid': _novo_uuid()})
        condutor = ET.SubElement(conductors, 'conductor', atributos)
        self._write_segments(condutor, self._orthogonalize(self._simplify(pontos)))
        ET.SubElement(condutor, 'sequentialNumbers')
        return len(conductors.findall('conductor')) - 1

    def add_derivation(self, sheet_index: int, conductor_index: int, ponto,
                       terminal_origem: str) -> int:
        """Cria um T: deriva do terminal para o ponto sobre um condutor existente."""
        from . import junction
        diagram = self._diagram(sheet_index)
        condutores = diagram.findall('./conductors/conductor')
        if not 0 <= conductor_index < len(condutores):
            raise EditError('Condutor inexistente')
        pontos = self.conductor_points(sheet_index, conductor_index)
        if len(pontos) < 2:
            raise EditError('Condutor sem traçado para derivar')
        px, py = float(ponto[0]), float(ponto[1])
        # ponto mais próximo sobre a polilinha
        melhor, distancia, indices = None, None, None
        for posicao, (a, b) in enumerate(zip(pontos, pontos[1:])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            comp = (dx * dx + dy * dy) ** 0.5 or 1e-9
            t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / (comp ** 2)))
            cx, cy = a[0] + t * dx, a[1] + t * dy
            d = ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5
            if distancia is None or d < distancia:
                melhor, distancia, indices = (cx, cy), d, posicao
        if melhor is None or distancia > 40:
            raise EditError('Clique mais perto do condutor para derivar')
        alvo = (round(melhor[0] / 10) * 10, round(melhor[1] / 10) * 10)
        original = condutores[conductor_index]
        terminal_a = original.get('terminal1')
        terminal_b = original.get('terminal2')
        antes = pontos[:indices + 1] + [alvo]
        depois = [alvo] + pontos[indices + 1:]
        self._checkpoint('Derivação')
        indice_juncao, ids = self.add_junction(sheet_index, alvo[0], alvo[1])
        diagram.find('conductors').remove(original)
        lado_a = junction.lado_mais_proximo(alvo, antes[-2] if len(antes) > 1 else alvo)
        lado_b = junction.lado_mais_proximo(alvo, depois[1] if len(depois) > 1 else alvo)
        self._novo_condutor(diagram, terminal_a, ids[lado_a], antes)
        self._novo_condutor(diagram, ids[lado_b], terminal_b, depois)
        posicoes = self._terminal_positions(diagram)
        origem = posicoes.get(terminal_origem)
        if origem is None:
            raise EditError('Terminal de origem inexistente')
        lado_ramo = junction.lado_mais_proximo(alvo, origem)
        if lado_ramo in (lado_a, lado_b):
            lado_ramo = {'n': 's', 's': 'n', 'e': 'w', 'w': 'e'}[lado_ramo]
        self._novo_condutor(diagram, terminal_origem, ids[lado_ramo],
                            self._rota_ortogonal(origem, alvo))
        return indice_juncao

    # ---------- folhas ----------
    def add_sheet(self, titulo: str = '') -> int:
        """Cria uma folha nova copiando a estrutura (atributos) da última folha."""
        diagramas = self._root.findall('diagram')
        if not diagramas:
            raise EditError('Projeto sem folhas para servir de modelo')
        self._checkpoint('Nova folha')
        modelo = deepcopy(diagramas[-1])
        for filho in list(modelo):
            modelo.remove(filho)
        modelo.set('title', titulo or f'Folha {len(diagramas) + 1}')
        maior = 0
        for diagrama in diagramas:
            try:
                maior = max(maior, int(diagrama.get('order', '0') or 0))
            except ValueError:
                continue
        modelo.set('order', str(max(maior, len(diagramas)) + 1))
        self._root.append(modelo)
        return len(diagramas)

    # ---------- fundo de folha (DXF) ----------
    def background(self, sheet_index: int) -> list:
        """Traços do fundo da folha (lista de listas de pontos)."""
        diagrama = self._diagram(sheet_index)
        fundo = diagrama.find('uhry_background')
        if fundo is None:
            return []
        tracos = []
        for traco in fundo.findall('traco'):
            pontos = []
            for par in (traco.get('points') or '').split():
                try:
                    x, y = par.split(',')
                    pontos.append((float(x), float(y)))
                except ValueError:
                    continue
            if len(pontos) >= 2:
                tracos.append(pontos)
        return tracos

    def set_background(self, sheet_index: int, tracos: list,
                       substituir: bool = True) -> int:
        """Grava o fundo da folha (desenho de referência) e devolve o nº de traços."""
        diagrama = self._diagram(sheet_index)
        limpos = []
        for traco in tracos or []:
            pontos = [(float(x), float(y)) for x, y in traco][:4000]
            if len(pontos) >= 2:
                limpos.append(pontos)
        if not limpos:
            raise EditError('Nenhum traço para usar como fundo')
        self._checkpoint('Importar fundo')
        if substituir:
            antigo = diagrama.find('uhry_background')
            if antigo is not None:
                diagrama.remove(antigo)
        fundo = diagrama.find('uhry_background')
        if fundo is None:
            fundo = ET.SubElement(diagrama, 'uhry_background')
        for pontos in limpos:
            ET.SubElement(fundo, 'traco', {'points': ' '.join(
                f'{x:.3f},{y:.3f}' for x, y in pontos)})
        return len(limpos)

    def background_image(self, sheet_index: int) -> dict | None:
        """Imagem de fundo da folha (dados, formato e tamanho em mm)."""
        diagrama = self._diagram(sheet_index)
        fundo = diagrama.find('uhry_background')
        if fundo is None:
            return None
        imagem = fundo.find('imagem')
        if imagem is None:
            return None
        import base64
        try:
            dados = base64.b64decode(imagem.get('dados', ''))
        except Exception:
            return None
        return {
            'dados': dados,
            'formato': imagem.get('formato', 'png'),
            'largura': float(imagem.get('largura', '0') or 0),
            'altura': float(imagem.get('altura', '0') or 0),
        }

    def set_background_image(self, sheet_index: int, dados: bytes, formato: str = 'png',
                             largura: float = 0, altura: float = 0) -> dict:
        """Grava uma imagem (planta) como fundo da folha, embutida em base64."""
        import base64
        if not dados:
            raise EditError('Imagem vazia')
        formato = (formato or 'png').lower().lstrip('.')
        if formato == 'jpg':
            formato = 'jpeg'
        if formato not in {'png', 'jpeg', 'gif', 'bmp', 'webp'}:
            raise EditError('Formato de imagem não suportado')
        diagrama = self._diagram(sheet_index)
        self._checkpoint('Imagem de fundo')
        antigo = diagrama.find('uhry_background')
        if antigo is not None:
            diagrama.remove(antigo)
        fundo = ET.SubElement(diagrama, 'uhry_background')
        imagem = ET.SubElement(fundo, 'imagem', {
            'formato': formato,
            'largura': f'{max(float(largura or 0), 1):.3f}',
            'altura': f'{max(float(altura or 0), 1):.3f}',
            'dados': base64.b64encode(dados).decode('ascii'),
        })
        return self.background_image(sheet_index) or {}

    def clear_background(self, sheet_index: int) -> bool:
        diagrama = self._diagram(sheet_index)
        fundo = diagrama.find('uhry_background')
        if fundo is None:
            return False
        self._checkpoint('Remover fundo')
        diagrama.remove(fundo)
        return True

    def move_sheet(self, sheet_index: int, destino: int) -> int:
        """Move a folha de posição (0-based) e mantém a ordem dos ``order``.

        Devolve o novo índice da folha movida.
        """
        diagramas = self._root.findall('diagram')
        if not 0 <= sheet_index < len(diagramas):
            raise EditError('Folha inexistente')
        destino = max(0, min(int(destino), len(diagramas) - 1))
        if destino == sheet_index:
            return sheet_index
        self._checkpoint('Mover folha')
        alvo = diagramas[sheet_index]
        # remove e reinsere preservando a posição relativa dos outros filhos
        posicoes = [list(self._root).index(d) for d in diagramas]
        referencia = posicoes[destino]
        self._root.remove(alvo)
        if destino < sheet_index:
            self._root.insert(referencia, alvo)
        else:
            self._root.insert(posicoes[destino] + 1, alvo)
        self.renumber_orders()
        return destino

    def renumber_orders(self) -> int:
        """Reescreve o atributo ``order`` das folhas conforme a ordem do arquivo."""
        alterados = 0
        for posicao, diagrama in enumerate(self._root.findall('diagram'), start=1):
            if diagrama.get('order') != str(posicao):
                diagrama.set('order', str(posicao))
                alterados += 1
        return alterados

    def renumber_sheets(self) -> int:
        """Renumera as folhas (``order`` 1..n) e devolve quantas mudaram."""
        diagramas = self._root.findall('diagram')
        if not diagramas:
            return 0
        mudancas = self.renumber_orders()
        if mudancas:
            self._checkpoint('Renumerar fólios')
        return mudancas

    def delete_sheet(self, sheet_index: int) -> None:
        """Exclui uma folha (o projeto precisa manter pelo menos uma)."""
        diagramas = self._root.findall('diagram')
        if len(diagramas) <= 1:
            raise EditError('O projeto precisa ter pelo menos uma folha')
        if not 0 <= sheet_index < len(diagramas):
            raise EditError('Folha inexistente')
        self._checkpoint('Excluir folha')
        self._root.remove(diagramas[sheet_index])

    def duplicate_sheet(self, sheet_index: int, titulo: str = '') -> int:
        """Duplica a folha com novos UUIDs de componente, terminal e condutor."""
        diagramas = self._root.findall('diagram')
        if not 0 <= sheet_index < len(diagramas):
            raise EditError('Folha inexistente')
        self._checkpoint('Duplicar folha')
        copia = deepcopy(diagramas[sheet_index])
        copia.set('title', titulo or f'{diagramas[sheet_index].get("title", "Folha")} (cópia)')
        try:
            copia.set('order', str(int(copia.get('order', '0') or 0) + 1))
        except ValueError:
            copia.set('order', str(len(diagramas) + 1))
        self._root.append(copia)
        for elemento in copia.findall('./elements/element'):
            elemento.set('uuid', _novo_uuid())
            for terminal in elemento.findall('./terminals/terminal'):
                if terminal.get('uuid'):
                    terminal.set('uuid', _novo_uuid())
        for condutor in copia.findall('./conductors/conductor'):
            if condutor.get('uuid'):
                condutor.set('uuid', _novo_uuid())
        return len(diagramas)

    def rename_sheet(self, sheet_index: int, titulo: str) -> None:
        if not titulo or len(titulo) > 120:
            raise EditError('Título de folha inválido')
        diagram = self._diagram(sheet_index)
        if diagram.get('title') == titulo:
            return
        self._checkpoint('Renomear folha')
        diagram.set('title', titulo)

    def text_size(self, sheet_index: int, component_index: int,
                  text_index: int = 0) -> float:
        campos = self._campos_texto(sheet_index, component_index)
        if not self._indice_texto_valido(campos, text_index):
            raise EditError('Texto inexistente')
        fonte = campos[text_index].get('font', '') or ''
        partes = fonte.split(',')
        try:
            return float(partes[1])
        except (IndexError, ValueError):
            return 7.0

    def set_text_size(self, sheet_index: int, component_index: int,
                      text_index: int = 0, tamanho: float = 7.0) -> None:
        """Ajusta o tamanho da fonte do texto escolhido (4 a 40)."""
        if not 4 <= float(tamanho) <= 40:
            raise EditError('Tamanho de fonte deve ficar entre 4 e 40')
        campos = self._campos_texto(sheet_index, component_index)
        if not self._indice_texto_valido(campos, text_index):
            raise EditError('Texto inexistente')
        campo = campos[text_index]
        fonte = campo.get('font', '') or ''
        partes = fonte.split(',')
        if len(partes) < 2:
            partes = ['Sans Serif', '7', '-1', '5', '50', '0', '0', '0', '0', '0', 'Normal']
        partes[1] = f'{float(tamanho):g}'
        if '(,,)' == campo.get('font'):
            partes = ['Sans Serif'] + partes[1:]
        nova = ','.join(partes)
        if nova == fonte:
            return
        self._checkpoint('Fonte do texto')
        campo.set('font', nova)

    def _campos_texto(self, sheet_index: int, component_index: int):
        elemento = self._element(sheet_index, component_index)
        return elemento.findall('./dynamic_texts/dynamic_elmt_text')

    @staticmethod
    def _indice_texto_valido(campos, text_index: int) -> bool:
        return 0 <= text_index < len(campos)

    def text_geometry(self, sheet_index: int, component_index: int):
        """Textos do componente com posição local e rotação."""
        element = self._element(sheet_index, component_index)
        itens = []
        for indice, campo in enumerate(element.findall('./dynamic_texts/dynamic_elmt_text')):
            texto = campo.find('text')
            conteudo = ''.join(texto.itertext()) if texto is not None else ''
            if not conteudo.strip():
                continue
            itens.append({
                'indice': indice,
                'x': float(campo.get('x', '0') or 0),
                'y': float(campo.get('y', '0') or 0),
                'rotacao': float(campo.get('rotation', '0') or 0),
                'texto': conteudo,
            })
        return itens

    def move_text(self, sheet_index: int, component_index: int, field_index: int,
                  dx: float, dy: float) -> None:
        """Move o texto; o deslocamento vem em coordenadas da folha."""
        if not all(isfinite(v) and abs(v) <= 5000 for v in (dx, dy)):
            raise EditError('Deslocamento de texto inválido')
        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return
        element = self._element(sheet_index, component_index)
        campos = element.findall('./dynamic_texts/dynamic_elmt_text')
        if not 0 <= field_index < len(campos):
            raise EditError('Texto inexistente')
        giros = int(float(element.get('orientation', '0') or 0)) % 4
        lx, ly = dx, dy
        for _ in range((4 - giros) % 4):
            lx, ly = -ly, lx
        campo = campos[field_index]
        self._checkpoint('Mover texto')
        campo.set('x', f'{float(campo.get("x", "0") or 0) + lx:.9g}')
        campo.set('y', f'{float(campo.get("y", "0") or 0) + ly:.9g}')

    def rotate_text(self, sheet_index: int, component_index: int, field_index: int) -> None:
        element = self._element(sheet_index, component_index)
        campos = element.findall('./dynamic_texts/dynamic_elmt_text')
        if not 0 <= field_index < len(campos):
            raise EditError('Texto inexistente')
        atual = float(campos[field_index].get('rotation', '0') or 0)
        self._checkpoint('Girar texto')
        campos[field_index].set('rotation', f'{(atual + 90) % 360:.9g}')

    # Prefixos por família de símbolo (nome do arquivo → prefixo)
    PREFIXOS = (
        (('disjonct', 'disj', 'mccb', 'interrupteur_general'), 'Q'),
        (('sec_fus', 'fus', 'poj_', 'fusible'), 'F'),
        (('bobine', 'relais', 'contacteur', 'com_puiss', 'contact', 'con_', 'cont'), 'K'),
        (('moteur', 'moto'), 'M'),
        (('lampara', 'voyant', 'gyrophare', 'sinal', 'carte_voyant'), 'H'),
        (('borne', '90-'), 'X'),
        (('bouton', 'poussoir', 'inter', 'switch', 'commut'), 'S'),
        (('capteur', 'fin_course', 'detect', 'pressostat'), 'B'),
        (('transformateur', 'transform', 'alim', 'source'), 'T'),
        (('resistance', 'chauff', 'therm'), 'R'),
    )

    # Símbolos que representam contatos auxiliares (extensões de outro elemento)
    EXTENSOES = ('con_', 'cont', 'contact', 'aux_contact', 'relais_aux')

    @classmethod
    def eh_extensao(cls, caminho_simbolo: str) -> bool:
        nome = (caminho_simbolo or '').rsplit('/', 1)[-1].lower()
        return any(marca in nome for marca in cls.EXTENSOES)

    @classmethod
    def prefixo_do_simbolo(cls, caminho_simbolo: str) -> str:
        nome = (caminho_simbolo or '').rsplit('/', 1)[-1].lower()
        for familias, prefixo in cls.PREFIXOS:
            if any(familia in nome for familia in familias):
                return prefixo
        return 'X'

    def renumber_components(self, sheet_index: int | None = None,
                            prefixos: dict | None = None) -> int:
        """Renumera as identificações por tipo: -Q1, -F1, -K1…

        Contatos auxiliares e outras extensões (``-K1.1``) mantêm o número do
        elemento **vinculado** por referência cruzada; sem vínculo, entram na
        sequência posicional. Ordem: folha, prefixo, Y, X.
        """
        prefixos = dict(prefixos or {})
        folhas = [f for f in self.project.sheets
                  if sheet_index is None or f.index == sheet_index]
        alvos = []
        vinculos = {}
        for folha in folhas:
            for componente in folha.components:
                rotulo = self._identificacao(folha.index, componente.index)
                sufixo = ''
                if rotulo:
                    texto = rotulo.lstrip('-')
                    if '.' in texto:
                        _, _, resto = texto.partition('.')
                        sufixo = '.' + resto
                vinculados = [l.get('uuid') for l in
                              self._element(folha.index, componente.index)
                              .findall('./links_uuids/link_uuid')]
                prefixo = prefixos.get(folha.index, {}).get(
                    componente.index) or self.prefixo_do_simbolo(componente.symbol_path)
                alvo = {
                    'folha': folha.index, 'indice': componente.index,
                    'uuid': self._element(folha.index, componente.index).get('uuid'),
                    'prefixo': prefixo, 'sufixo': sufixo,
                    'extensao': self.eh_extensao(componente.symbol_path),
                    'y': componente.y, 'x': componente.x,
                }
                alvos.append(alvo)
                vinculos[id(alvo)] = vinculados
        if not alvos:
            return 0

        # extensões (contatos auxiliares): por sufixo no rótulo ou pelo símbolo
        for alvo in alvos:
            if not alvo['sufixo'] and alvo.get('extensao'):
                alvo['sufixo'] = '.1'
        bases = [a for a in alvos if not a['sufixo']]
        bases.sort(key=lambda a: (a['folha'], a['prefixo'], a['y'], a['x']))
        contador = {}
        novo_por_uuid = {}
        for alvo in bases:
            contador[alvo['prefixo']] = contador.get(alvo['prefixo'], 0) + 1
            novo_por_uuid[alvo['uuid']] = f"-{alvo['prefixo']}{contador[alvo['prefixo']]}"

        mudancas = []
        for alvo in bases:
            novo = novo_por_uuid[alvo['uuid']]
            atual = self._identificacao(alvo['folha'], alvo['indice'])
            if atual != novo:
                mudancas.append((alvo['folha'], alvo['indice'], novo))

        # extensões (contatos): herdam o número do elemento vinculado e são
        # numeradas em sequência (K1.1, K1.2…) sem repetir
        extensoes = [a for a in alvos if a['sufixo']]
        extensoes.sort(key=lambda a: (a['folha'], a['y'], a['x']))
        usados = {}
        for alvo in extensoes:
            base = None
            for uuid_par in vinculos[id(alvo)]:
                if uuid_par in novo_por_uuid:
                    base = novo_por_uuid[uuid_par]
                    break
            if base is None:
                contador[alvo['prefixo']] = contador.get(alvo['prefixo'], 0) + 1
                base = f"-{alvo['prefixo']}{contador[alvo['prefixo']]}"
            indice_ext = usados.get(base, 0) + 1
            usados[base] = indice_ext
            novo = f'{base}.{indice_ext}'
            atual = self._identificacao(alvo['folha'], alvo['indice'])
            if atual != novo:
                mudancas.append((alvo['folha'], alvo['indice'], novo))

        if not mudancas:
            return 0
        self._checkpoint('Renumerar componentes')
        for folha, indice, novo in mudancas:
            self._gravar_identificacao(folha, indice, novo)
        return len(mudancas)

    def _identificacao(self, sheet_index: int, component_index: int) -> str:
        element = self._element(sheet_index, component_index)
        for campo in element.findall('./dynamic_texts/dynamic_elmt_text'):
            texto = campo.find('text')
            conteudo = ''.join(texto.itertext()).strip() if texto is not None else ''
            if conteudo:
                return conteudo
        return ''

    def _gravar_identificacao(self, sheet_index: int, component_index: int,
                              valor: str) -> None:
        element = self._element(sheet_index, component_index)
        textos = element.findall('./dynamic_texts/dynamic_elmt_text')
        for campo in textos:
            texto = campo.find('text')
            if texto is not None:
                texto.text = valor
                return
        self.set_identification(sheet_index, component_index, valor)

    def set_identification(self, sheet_index: int, component_index: int, valor: str) -> None:
        """Ajusta o texto de identificação (primeiro campo editável) do componente."""
        element = self._element(sheet_index, component_index)
        textos = element.findall('./dynamic_texts/dynamic_elmt_text')
        if not textos:
            self._checkpoint('Identificação')
            textos_el = element.find('dynamic_texts')
            if textos_el is None:
                textos_el = ET.SubElement(element, 'dynamic_texts')
            campo = ET.SubElement(textos_el, 'dynamic_elmt_text', {
                'x': '0', 'y': '-10', 'rotation': '0', 'Halignment': 'AlignLeft',
                'Valignment': 'AlignTop', 'text_from': 'UserText', 'frame': 'false',
                'uuid': _novo_uuid(), 'font': 'Sans Serif,7,-1,5,50,0,0,0,0,0,Normal',
                'text_width': '-1', 'keep_visual_rotation': 'true',
            })
            ET.SubElement(campo, 'text').text = valor
            return
        if not isinstance(valor, str) or len(valor) > 120:
            raise EditError('Identificação inválida')
        self._checkpoint('Identificação')
        texto = textos[0].find('text')
        if texto is None:
            texto = ET.SubElement(textos[0], 'text')
        texto.text = valor

    # ---------- condutores ----------
    def add_conductor(self, sheet_index: int, terminal_a: str, terminal_b: str) -> int:
        """Cria um condutor ortogonal entre dois terminais existentes na folha."""
        if terminal_a == terminal_b:
            raise EditError('Um condutor precisa ligar dois terminais diferentes')
        diagram = self._diagram(sheet_index)
        posicoes = self._terminal_positions(diagram)
        inicio, fim = posicoes.get(terminal_a), posicoes.get(terminal_b)
        if inicio is None or fim is None:
            raise EditError('Terminal inexistente na folha')
        for condutor in diagram.findall('./conductors/conductor'):
            pares = {condutor.get('terminal1'), condutor.get('terminal2')}
            if pares == {terminal_a, terminal_b}:
                raise EditError('Já existe um condutor entre estes terminais')
        self._checkpoint('Criar condutor')
        conductors = diagram.find('conductors')
        if conductors is None:
            conductors = ET.SubElement(diagram, 'conductors')
        atributos = dict(_MODELO_CONDUTOR)
        atributos.update({'terminal1': terminal_a, 'terminal2': terminal_b,
                          'x': '0', 'y': '0', 'uuid': _novo_uuid()})
        condutor = ET.SubElement(conductors, 'conductor', atributos)
        caminho = self._rota_ortogonal(inicio, fim)
        self._write_segments(condutor, caminho)
        ET.SubElement(condutor, 'sequentialNumbers')
        return len(conductors.findall('conductor')) - 1

    @staticmethod
    def _rota_ortogonal(inicio, fim):
        """Rota em L, saindo na horizontal e entrando na vertical."""
        x1, y1 = inicio
        x2, y2 = fim
        if abs(x1 - x2) < 1e-9 or abs(y1 - y2) < 1e-9:
            return [(x1, y1), (x2, y2)]
        return [(x1, y1), (x2, y1), (x2, y2)]

    # ---------- edição do traçado do condutor ----------
    def conductor_points(self, sheet_index: int, conductor_index: int):
        """Polilinha absoluta do condutor (origem + segmentos)."""
        diagram = self._diagram(sheet_index)
        condutores = diagram.findall('./conductors/conductor')
        if not 0 <= conductor_index < len(condutores):
            raise EditError('Condutor inexistente')
        condutor = condutores[conductor_index]
        origem = self._terminal_positions(diagram).get(condutor.get('terminal1'))
        if origem is None:
            raise EditError('Terminal de origem do condutor não encontrado')
        pontos = [origem]
        x, y = origem
        segmentos = condutor.findall('segment')
        fim = self._terminal_positions(diagram).get(condutor.get('terminal2'))
        if not segmentos:
            # condutor sem <segment>: mesmo traçado que o renderizador desenha
            if fim is None or fim == origem:
                return [origem]
            if abs(origem[0] - fim[0]) < 1e-9 or abs(origem[1] - fim[1]) < 1e-9:
                return [origem, fim]
            meio = (origem[1] + fim[1]) / 2
            return [origem, (origem[0], meio), (fim[0], meio), fim]
        for segmento in segmentos:
            comprimento = float(segmento.get('length', '0') or 0)
            orientacao = segmento.get('orientation', 'horizontal')
            if orientacao == 'horizontal':
                x += comprimento
            else:
                y += comprimento
            pontos.append((x, y))
        if fim is not None and (abs(x - fim[0]) > 0.01 or abs(y - fim[1]) > 0.01):
            if abs(x - fim[0]) > 0.01 and abs(y - fim[1]) > 0.01:
                pontos.append((fim[0], y))
            pontos.append(fim)
        return pontos

    def set_conductor_points(self, sheet_index: int, conductor_index: int, pontos) -> None:
        """Reescreve o traçado do condutor a partir de uma polilinha absoluta."""
        if len(pontos) < 2:
            raise EditError('O condutor precisa de pelo menos dois pontos')
        diagram = self._diagram(sheet_index)
        condutores = diagram.findall('./conductors/conductor')
        if not 0 <= conductor_index < len(condutores):
            raise EditError('Condutor inexistente')
        condutor = condutores[conductor_index]
        posicoes = self._terminal_positions(diagram)
        inicio = posicoes.get(condutor.get('terminal1'))
        fim = posicoes.get(condutor.get('terminal2'))
        if inicio is None or fim is None:
            raise EditError('Condutor com terminais inválidos')
        pontos = [(float(x), float(y)) for x, y in pontos]
        pontos[0] = inicio
        pontos[-1] = fim
        self._checkpoint('Editar condutor')
        self._write_segments(condutor, self._orthogonalize(self._simplify(pontos)))

    def move_conductor_point(self, sheet_index: int, conductor_index: int,
                             point_index: int, x: float, y: float) -> None:
        pontos = self.conductor_points(sheet_index, conductor_index)
        if not 0 <= point_index < len(pontos):
            raise EditError('Ponto inexistente no condutor')
        if point_index in (0, len(pontos) - 1):
            raise EditError('As pontas do condutor são fixas nos terminais')
        pontos[point_index] = (x, y)
        self.set_conductor_points(sheet_index, conductor_index, pontos)

    def insert_conductor_point(self, sheet_index: int, conductor_index: int,
                               point_index: int, x: float, y: float) -> None:
        pontos = self.conductor_points(sheet_index, conductor_index)
        if not 0 <= point_index < len(pontos) - 1:
            raise EditError('Trecho inválido para inserir ponto')
        pontos.insert(point_index + 1, (x, y))
        self.set_conductor_points(sheet_index, conductor_index, pontos)

    def remove_conductor_point(self, sheet_index: int, conductor_index: int,
                               point_index: int) -> None:
        pontos = self.conductor_points(sheet_index, conductor_index)
        if not 1 <= point_index < len(pontos) - 1:
            raise EditError('Só é possível remover pontos intermediários')
        del pontos[point_index]
        self.set_conductor_points(sheet_index, conductor_index, pontos)

    # ---------- identificação dos condutores ----------
    def conductor_number(self, sheet_index: int, conductor_index: int) -> str:
        diagram = self._diagram(sheet_index)
        condutores = diagram.findall('./conductors/conductor')
        if not 0 <= conductor_index < len(condutores):
            raise EditError('Condutor inexistente')
        return condutores[conductor_index].get('num', '') or ''

    def set_conductor_number(self, sheet_index: int, conductor_index: int, numero: str) -> None:
        numero = (numero or '').strip()
        if len(numero) > 24 or any(ord(c) < 32 for c in numero):
            raise EditError('Número de condutor inválido')
        diagram = self._diagram(sheet_index)
        condutores = diagram.findall('./conductors/conductor')
        if not 0 <= conductor_index < len(condutores):
            raise EditError('Condutor inexistente')
        condutor = condutores[conductor_index]
        if (condutor.get('num') or '') == numero:
            return
        self._checkpoint('Número do fio')
        condutor.set('num', numero)
        if numero:
            condutor.set('displaytext', '1')

    def number_conductors(self, sheet_index: int, inicio: int = 1,
                          prefixo: str = '', largura: int = 0,
                          formula: str = '') -> int:
        """Numera os condutores da folha que ainda não têm número.

        A **fórmula** aceita ``{seq}`` (sequencial), ``{seq:02}`` (com zeros),
        ``{cabo}``, ``{folio}`` (número da folha) e ``{secao}``. Sem fórmula,
        usa ``prefixo`` + ``largura``.
        """
        prefixo = (prefixo or '').strip()
        if len(prefixo) > 12 or any(ord(c) < 32 for c in prefixo):
            raise EditError('Prefixo inválido')
        largura = int(largura or 0)
        if not 0 <= largura <= 6:
            raise EditError('Largura do número deve ficar entre 0 e 6')
        formula = (formula or '').strip()
        if formula and '{seq' not in formula:
            raise EditError('A fórmula precisa conter {seq}')
        diagram = self._diagram(sheet_index)
        condutores = diagram.findall('./conductors/conductor')
        usados = {(c.get('num') or '').strip() for c in condutores}
        numero = max(int(inicio or 1), 1)
        pendentes = [c for c in condutores if not (c.get('num') or '').strip()]
        if not pendentes:
            return 0
        self._checkpoint('Numerar fios')

        def formatar(valor: int, condutor) -> str:
            if formula:
                texto = formula
                texto = texto.replace('{cabo}', condutor.get('cable', '') or '')
                texto = texto.replace('{folio}', str(sheet_index + 1))
                texto = texto.replace('{secao}', condutor.get('conductor_section', '') or '')
                import re as _re

                def _seq(match):
                    casas = int(match.group(1)) if match.group(1) else 0
                    return str(valor).rjust(casas, '0') if casas else str(valor)
                texto = _re.sub(r'\{seq(?::0?(\d+))?\}', _seq, texto)
                return texto
            texto = str(valor).rjust(largura, '0') if largura else str(valor)
            return f'{prefixo}{texto}'

        for condutor in pendentes:
            while formatar(numero, condutor) in usados:
                numero += 1
            condutor.set('num', formatar(numero, condutor))
            condutor.set('displaytext', '1')
            usados.add(formatar(numero, condutor))
            numero += 1
        return len(pendentes)

    def conductor_cable(self, sheet_index: int, conductor_index: int) -> str:
        return self._conductor(sheet_index, conductor_index).get('cable', '') or ''

    def set_conductor_cable(self, sheet_index: int, conductor_index: int, cabo: str) -> None:
        """Associa o condutor a um cabo (agrupamento por nome, como no QET)."""
        cabo = (cabo or '').strip()
        if len(cabo) > 32 or any(ord(c) < 32 for c in cabo):
            raise EditError('Identificação de cabo inválida')
        condutor = self._conductor(sheet_index, conductor_index)
        if (condutor.get('cable') or '') == cabo:
            return
        self._checkpoint('Identificar cabo')
        condutor.set('cable', cabo)

    def conductor_section(self, sheet_index: int, conductor_index: int) -> str:
        return self._conductor(sheet_index, conductor_index).get('conductor_section', '') or ''

    def set_conductor_section(self, sheet_index: int, conductor_index: int, secao: str) -> None:
        secao = (secao or '').strip()
        if len(secao) > 16 or any(ord(c) < 32 for c in secao):
            raise EditError('Seção inválida (ex.: 1.5, 2.5, 4)')
        condutor = self._conductor(sheet_index, conductor_index)
        if (condutor.get('conductor_section') or '') == secao:
            return
        self._checkpoint('Seção do condutor')
        condutor.set('conductor_section', secao)

    def renumber_cables(self, prefixo: str = 'W', inicio: int = 1) -> int:
        """Renomeia os cabos em sequência (W1, W2…) mantendo os agrupamentos.

        A ordem segue a primeira aparição do cabo no projeto (folha, depois
        posição do condutor no arquivo) — como a renumeração de componentes.
        """
        prefixo = (prefixo or 'W').strip()
        if len(prefixo) > 8 or any(ord(c) < 32 for c in prefixo):
            raise EditError('Prefixo de cabo inválido')
        ordem: list[str] = []
        for diagrama in self._root.findall('diagram'):
            for condutor in diagrama.findall('./conductors/conductor'):
                nome = (condutor.get('cable') or '').strip()
                if nome and nome not in ordem:
                    ordem.append(nome)
        if not ordem:
            return 0
        mapa = {}
        numero = max(int(inicio or 1), 1)
        for nome in ordem:
            novo = f'{prefixo}{numero}'
            while novo in mapa.values() and novo != nome:
                numero += 1
                novo = f'{prefixo}{numero}'
            mapa[nome] = novo
            numero += 1
        if all(nome == novo for nome, novo in mapa.items()):
            return 0
        self._checkpoint('Renumerar cabos')
        for diagrama in self._root.findall('diagram'):
            for condutor in diagrama.findall('./conductors/conductor'):
                nome = (condutor.get('cable') or '').strip()
                if nome in mapa:
                    condutor.set('cable', mapa[nome])
        return len(mapa)

    def cable_summary(self) -> list:
        """Lista de cabos do projeto: nome, fios, seção, cor e pontas."""
        from .project import terminal_world
        cabos = {}
        for folha in self.project.sheets:
            terminais = {}
            for componente in folha.components:
                for terminal in componente.terminals:
                    for alias in terminal.aliases:
                        terminais[alias] = terminal_world(componente, terminal)
            for fio in folha.conductors:
                atributos = dict(fio.attributes)
                cabo = (atributos.get('cable', '') or '').strip()
                if not cabo:
                    continue
                registro = cabos.setdefault(cabo, {
                    'cabo': cabo, 'fios': [], 'secoes': set(), 'cores': set()})
                secao = atributos.get('conductor_section', '') or ''
                cor = atributos.get('conductor_color', '') or ''
                registro['fios'].append({
                    'folha': folha.index, 'fio': fio.label, 'secao': secao, 'cor': cor,
                    'de': fio.terminal1, 'para': fio.terminal2,
                })
                if secao:
                    registro['secoes'].add(secao)
                if cor:
                    registro['cores'].add(cor)
        resultado = []
        for nome in sorted(cabos):
            registro = cabos[nome]
            resultado.append({
                'cabo': nome,
                'fios': len(registro['fios']),
                'secoes': sorted(registro['secoes']),
                'cores': sorted(registro['cores']),
                'detalhe': registro['fios'],
            })
        return resultado

    def _conductor(self, sheet_index: int, conductor_index: int):
        condutores = self._diagram(sheet_index).findall('./conductors/conductor')
        if not 0 <= conductor_index < len(condutores):
            raise EditError('Condutor inexistente')
        return condutores[conductor_index]

    def delete_conductor(self, sheet_index: int, conductor_index: int) -> None:
        diagram = self._diagram(sheet_index)
        condutores = diagram.findall('./conductors/conductor')
        if not 0 <= conductor_index < len(condutores):
            raise EditError('Condutor inexistente')
        self._checkpoint('Excluir condutor')
        diagram.find('conductors').remove(condutores[conductor_index])

    def delete_component(self, sheet_index: int, component_index: int,
                         remover_fios: bool = True) -> list[int]:
        """Remove o componente e, opcionalmente, os condutores ligados a ele."""
        element = self._element(sheet_index, component_index)
        diagram = self._diagram(sheet_index)
        ids = self._component_terminal_ids(element)
        removidos: list[int] = []
        if remover_fios:
            for posicao, condutor in enumerate(list(diagram.findall('./conductors/conductor'))):
                if condutor.get('terminal1') in ids or condutor.get('terminal2') in ids:
                    removidos.append(posicao)
            for posicao in sorted(removidos, reverse=True):
                condutores = diagram.findall('./conductors/conductor')
                diagram.find('conductors').remove(condutores[posicao])
        self._checkpoint('Excluir componente')
        diagram.find('elements').remove(element)
        return removidos

    def duplicate_component(self, sheet_index: int, component_index: int,
                            dx: float, dy: float) -> int:
        """Duplica o componente com novos UUIDs e novos IDs de terminal."""
        element = self._element(sheet_index, component_index)
        diagram = self._diagram(sheet_index)
        base_id = self._proximo_id_terminal(diagram)
        self._checkpoint('Duplicar componente')
        copia = deepcopy(element)
        copia.set('uuid', _novo_uuid())
        copia.set('x', f'{float(element.get("x", "0")) + dx:.9g}')
        copia.set('y', f'{float(element.get("y", "0")) + dy:.9g}')
        for indice, terminal in enumerate(copia.findall('./terminals/terminal')):
            terminal.set('id', str(base_id + indice))
            if terminal.get('uuid'):
                terminal.set('uuid', _novo_uuid())
        for texto in copia.findall('./dynamic_texts/dynamic_elmt_text'):
            if texto.get('uuid'):
                texto.set('uuid', _novo_uuid())
        diagram.find('elements').append(copia)
        return len(diagram.findall('./elements/element')) - 1

    # ---------- verificação elétrica ----------
    def identificacoes(self) -> dict:
        """Mapa (folha, componente) -> texto de identificação, lido do XML."""
        mapa = {}
        for indice_folha, diagram in enumerate(self._root.findall('diagram')):
            for indice, elemento in enumerate(diagram.findall('./elements/element')):
                textos = [text for field in elemento.findall('./dynamic_texts/dynamic_elmt_text')
                          for text in [field.find('text')] if text is not None]
                mapa[(indice_folha, indice)] = (
                    ''.join(textos[0].itertext()).strip() if textos else '')
        return mapa

    def simbolos_disponiveis(self) -> set:
        """Tipos `embed://` realmente presentes no projeto ou na biblioteca."""
        tipos = set()
        collection = self._root.find('collection')
        if collection is not None:
            for categoria in collection.findall('category'):
                nome_categoria = categoria.get('name') or ''
                for elemento in categoria.findall('element'):
                    tipos.add(f"embed://{nome_categoria}/{elemento.get('name', '')}")
        for diagram in self._root.findall('diagram'):
            for elemento in diagram.findall('./elements/element'):
                tipo = elemento.get('type') or ''
                if tipo.startswith('embed://'):
                    tipos.add(tipo)
        return tipos

    def electrical_report(self, sheet_index: int | None = None):
        from .inspection import inspecionar
        return inspecionar(self.project, sheet_index, self.identificacoes(),
                           self.simbolos_disponiveis())

    def _checkpoint(self, rotulo: str = '') -> None:
        self._future.clear()
        self._rotulos.append(rotulo or 'Alteração')
        self._history.append(self.data)
        if len(self._history) > 50:
            self._history.pop(0)
            if self._rotulos:
                self._rotulos.pop(0)
        self.dirty = True

    def _restaurar(self, conteudo: bytes) -> None:
        """Troca o estado atual sem revalidar o XML (histórico já validado)."""
        import xml.etree.ElementTree as ET

        self._root = ET.fromstring(conteudo)

    def undo(self) -> None:
        if not self._history:
            raise EditError('Nada para desfazer')
        atual = self.data  # serializa com o mesmo cuidado do salvamento
        alvo = self._history.pop()
        rotulo = self._rotulos.pop() if self._rotulos else 'Alteração'
        self._rotulos_refazer.append(rotulo)
        self._restaurar(alvo)
        self._future.append(atual)
        self.dirty = alvo != getattr(self, '_original_bytes', None)

    def redo(self) -> None:
        if not self._future:
            raise EditError('Nada para refazer')
        atual = self.data
        alvo = self._future.pop()
        self._restaurar(alvo)
        rotulo = self._rotulos_refazer.pop() if self._rotulos_refazer else 'Alteração'
        self._rotulos.append(rotulo)
        self._history.append(atual)
        if len(self._history) > 50:
            self._history.pop(0)
        self.dirty = alvo != getattr(self, '_original_bytes', None)

    def save(self, backup: bool = True) -> Path:
        """Grava **sobre** o arquivo do projeto (com cópia de segurança opcional)."""
        alvo = getattr(self, 'path', None) or self.source
        if alvo is None:
            raise EditError('Projeto ainda não tem arquivo — use Salvar cópia')
        alvo = Path(alvo)
        conteudo = self._serialize(self._para_qet(self._root))
        self._validated_root(conteudo)
        if backup and alvo.exists():
            copia = alvo.with_name(alvo.name + '.bak')
            try:
                copia.write_bytes(alvo.read_bytes())
            except OSError:
                pass
        temporario = alvo.with_name(alvo.name + '.tmp')
        temporario.write_bytes(conteudo)
        temporario.replace(alvo)
        self.path = alvo
        self.source = alvo
        return alvo

    def save_copy(self, destination: str | Path) -> Path:
        """Create a *new* QET file exclusively; never overwrite any existing file."""
        target = Path(destination).expanduser().resolve()
        if target.suffix.lower() != '.qet':
            raise EditError('A cópia deve ter extensão .qet')
        if self.source and target == self.source:
            raise EditError('Não é permitido sobrescrever o projeto original')
        content = self._serialize(self._para_qet(self._root))
        self._validated_root(content)
        # x mode prevents overwriting existing files, including symlinks.
        with target.open('xb') as output:
            output.write(content)
        self.path = target
        return target
