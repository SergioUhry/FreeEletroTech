"""Read QElectroTech .qet projects and validate their *local* wire topology.

This is a read-only interchange model, not a complete electrical simulator.
The project format has legacy numeric terminal IDs and newer UUID references;
both are represented as strings and are scoped to a single diagram.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path
import re
import xml.etree.ElementTree as ET


MAX_PROJECT_BYTES = 32 * 1024 * 1024
_XML_DECLARATIONS = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.I)
_ATTRS = tuple[tuple[str, str], ...]


class ProjectFormatError(ValueError):
    """Invalid QET project document or unsupported unsafe XML input."""


def _number(value: str | None, description: str) -> float:
    if value is None or not value.strip():
        raise ProjectFormatError(f"Campo obrigatório ausente: {description}")
    try:
        result = float(value)
    except ValueError as exc:
        raise ProjectFormatError(f"Valor numérico inválido ({description}): {value!r}") from exc
    if not isfinite(result):
        raise ProjectFormatError(f"Valor numérico não finito ({description})")
    return result


@dataclass(frozen=True)
class TerminalInstance:
    id: str
    aliases: tuple[str, ...]
    component_index: int
    component_uuid: str
    local_x: float
    local_y: float
    orientation: str
    attributes: _ATTRS


@dataclass(frozen=True)
class ComponentInstance:
    index: int
    uuid: str
    symbol_path: str
    x: float
    y: float
    orientation: str
    terminals: tuple[TerminalInstance, ...]
    linked_uuids: tuple[str, ...]
    attributes: _ATTRS
    textos: tuple[str, ...] = ()


@dataclass(frozen=True)
class Segment:
    orientation: str
    length: float
    attributes: _ATTRS


@dataclass(frozen=True)
class ConductorInstance:
    index: int
    terminal1: str
    terminal2: str
    kind: str
    label: str
    segments: tuple[Segment, ...]
    attributes: _ATTRS


@dataclass(frozen=True)
class IntegrityIssue:
    sheet_index: int
    code: str
    detail: str


@dataclass(frozen=True)
class Sheet:
    index: int
    title: str
    order: str
    uuid: str
    components: tuple[ComponentInstance, ...]
    conductors: tuple[ConductorInstance, ...]
    other_sections: tuple[str, ...]
    attributes: _ATTRS

    @property
    def terminals(self) -> tuple[TerminalInstance, ...]:
        return tuple(t for component in self.components for t in component.terminals)

    def integrity_issues(self) -> tuple[IntegrityIssue, ...]:
        """Check local endpoint references without guessing cross-folio links."""
        ids = [alias for t in self.terminals for alias in t.aliases]
        duplicate_ids = sorted(key for key, count in Counter(ids).items() if count > 1)
        issues = [
            IntegrityIssue(self.index, "duplicate_terminal_id", terminal_id)
            for terminal_id in duplicate_ids
        ]
        known_ids = set(ids)
        for terminal in self.terminals:
            if not terminal.id:
                issues.append(IntegrityIssue(
                    self.index, "missing_terminal_id",
                    f"Componente {terminal.component_index}"))
        for wire in self.conductors:
            for field, terminal_id in (("terminal1", wire.terminal1), ("terminal2", wire.terminal2)):
                if not terminal_id or terminal_id not in known_ids:
                    issues.append(IntegrityIssue(
                        self.index, "unresolved_wire_endpoint",
                        f"Condutor {wire.index}, {field}={terminal_id!r}"))
        return tuple(issues)

    def connected_nets(self) -> tuple[frozenset[str], ...]:
        """Connected terminal groups via explicit wires, within this sheet only.

        It does not connect graphical crossings, conductive labels, references
        between sheets or QET report elements. Those require separate rules.
        """
        canonical = {alias: terminal.id for terminal in self.terminals
                     for alias in terminal.aliases if terminal.id}
        valid = set(canonical.values())
        parent = {t: t for t in valid}

        def find(item: str) -> str:
            while parent[item] != item:
                parent[item] = parent[parent[item]]
                item = parent[item]
            return item

        for wire in self.conductors:
            if wire.terminal1 in canonical and wire.terminal2 in canonical:
                a, b = find(canonical[wire.terminal1]), find(canonical[wire.terminal2])
                parent[b] = a

        groups: defaultdict[str, set[str]] = defaultdict(set)
        for wire in self.conductors:
            for terminal_id in (wire.terminal1, wire.terminal2):
                if terminal_id in canonical:
                    normalized_id = canonical[terminal_id]
                    groups[find(normalized_id)].add(normalized_id)

        return tuple(sorted(
            (frozenset(group) for group in groups.values() if group),
            key=lambda group: (min(group), len(group)),
        ))


@dataclass(frozen=True)
class Project:
    title: str
    version: str
    sheets: tuple[Sheet, ...]
    embedded_symbols: int
    attributes: _ATTRS
    properties: dict = field(default_factory=dict)

    def integrity_issues(self) -> tuple[IntegrityIssue, ...]:
        return tuple(issue for sheet in self.sheets for issue in sheet.integrity_issues())

    def audit(self) -> dict:
        issues = self.integrity_issues()
        terminals = sum(len(sheet.terminals) for sheet in self.sheets)
        conductors = sum(len(sheet.conductors) for sheet in self.sheets)
        components = sum(len(sheet.components) for sheet in self.sheets)
        segments = sum(len(wire.segments) for sheet in self.sheets for wire in sheet.conductors)
        return {
            "titulo": self.title,
            "versao_qet": self.version,
            "folhas": len(self.sheets),
            "componentes": components,
            "terminais": terminals,
            "condutores": conductors,
            "pontas_de_condutores": conductors * 2,
            "segmentos_de_condutores": segments,
            "simbolos_embutidos": self.embedded_symbols,
            "conexoes_locais_validas": not issues,
            "problemas_por_tipo": dict(sorted(Counter(issue.code for issue in issues).items())),
            "primeiros_problemas": [vars(issue) for issue in issues[:20]],
            "primeiras_folhas": [{"indice": page.index, "titulo": page.title,
                                 "componentes": len(page.components),
                                 "condutores": len(page.conductors)}
                                for page in self.sheets[:8]],
        }


RECUO_TERMINAL = 4.0


def definicoes_de_simbolos(root) -> dict:
    """basename -> {hotspot, terminais} das definições embutidas no projeto."""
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
    return mapa


def _recuo(orientacao: str) -> tuple[float, float]:
    if orientacao in ('n', '0'):
        return (0.0, RECUO_TERMINAL)
    if orientacao in ('s', '2'):
        return (0.0, -RECUO_TERMINAL)
    if orientacao in ('e', '1'):
        return (-RECUO_TERMINAL, 0.0)
    if orientacao in ('w', '3'):
        return (RECUO_TERMINAL, 0.0)
    return (0.0, 0.0)


def normalizar_terminais(root) -> None:
    """Converte terminais no formato do QET para o referencial do hotspot.

    A decisão é por arquivo: sem definições suficientes, nada é alterado.
    """
    definicoes = definicoes_de_simbolos(root)
    if not definicoes:
        return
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
                dx, dy = _recuo(orientacao)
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
            def_x, def_y, _o = info['terminais'][indice]
            terminal.set('x', f'{def_x - hx:.9g}')
            terminal.set('y', f'{def_y - hy:.9g}')


def terminal_world(component, terminal) -> tuple[float, float]:
    """Posição absoluta do terminal, aplicando a rotação do componente.

    O QET guarda as coordenadas do terminal no referencial do símbolo e gira o
    conjunto pelo atributo ``orientation`` — o mesmo giro precisa ser aplicado aqui.
    """
    angulo = int(float(getattr(component, "orientation", 0) or 0)) % 4
    lx, ly = terminal.local_x, terminal.local_y
    for _ in range(angulo):
        lx, ly = -ly, lx
    return (component.x + lx, component.y + ly)


def parse_project(data: bytes | str) -> Project:
    if isinstance(data, str):
        data = data.encode("utf-8")
    if not isinstance(data, bytes):
        raise TypeError("Projeto deve ser XML codificado em bytes ou texto")
    if len(data) > MAX_PROJECT_BYTES:
        raise ProjectFormatError("Projeto excede o limite de leitura de 32 MiB")
    if b"\x00" in data or _XML_DECLARATIONS.search(data):
        raise ProjectFormatError("Projeto contém XML inseguro ou fora do padrão UTF-8")
    try:
        root = ET.fromstring(data.decode("utf-8-sig"))
    except (ET.ParseError, UnicodeError) as exc:
        raise ProjectFormatError(f"XML do projeto inválido: {exc}") from exc
    if root.tag != "project":
        raise ProjectFormatError("A raiz do projeto deve ser <project>")

    sheets: list[Sheet] = []
    for sheet_index, diagram in enumerate(root.findall("diagram")):
        components: list[ComponentInstance] = []
        for component_index, xml_component in enumerate(diagram.findall("./elements/element")):
            uuid = xml_component.get("uuid", "")
            terminals: list[TerminalInstance] = []
            for xml_terminal in xml_component.findall("./terminals/terminal"):
                aliases = tuple(dict.fromkeys(
                    key for key in (xml_terminal.get("uuid", ""), xml_terminal.get("id", ""))
                    if key
                ))
                terminals.append(TerminalInstance(
                    id=aliases[0] if aliases else "",
                    aliases=aliases,
                    component_index=component_index,
                    component_uuid=uuid,
                    local_x=_number(xml_terminal.get("x"), "terminal.x"),
                    local_y=_number(xml_terminal.get("y"), "terminal.y"),
                    orientation=xml_terminal.get("orientation", ""),
                    attributes=tuple(xml_terminal.attrib.items()),
                ))
            links = tuple(
                entry.get("uuid", "") for entry in xml_component.findall("./links_uuids/link_uuid")
                if entry.get("uuid")
            )
            components.append(ComponentInstance(
                index=component_index,
                uuid=uuid,
                symbol_path=xml_component.get("type", ""),
                x=_number(xml_component.get("x"), "element.x"),
                y=_number(xml_component.get("y"), "element.y"),
                orientation=xml_component.get("orientation", "0"),
                terminals=tuple(terminals),
                linked_uuids=links,
                attributes=tuple(xml_component.attrib.items()),
                textos=tuple(
                    ''.join(texto.itertext()).strip()
                    for campo in xml_component.findall("./dynamic_texts/dynamic_elmt_text")
                    for texto in [campo.find("text")] if texto is not None
                    if ''.join(texto.itertext()).strip()),
            ))
        conductors: list[ConductorInstance] = []
        for wire_index, xml_wire in enumerate(diagram.findall("./conductors/conductor")):
            segments = tuple(Segment(
                orientation=segment.get("orientation", ""),
                length=_number(segment.get("length"), "conductor.segment.length"),
                attributes=tuple(segment.attrib.items()),
            ) for segment in xml_wire.findall("segment"))
            conductors.append(ConductorInstance(
                index=wire_index,
                terminal1=xml_wire.get("terminal1", ""),
                terminal2=xml_wire.get("terminal2", ""),
                kind=xml_wire.get("type", ""),
                label=xml_wire.get("num", ""),
                segments=segments,
                attributes=tuple(xml_wire.attrib.items()),
            ))
        sheets.append(Sheet(
            index=sheet_index,
            title=diagram.get("title", ""),
            order=diagram.get("order", ""),
            uuid=diagram.get("uuid", ""),
            components=tuple(components),
            conductors=tuple(conductors),
            other_sections=tuple(child.tag for child in diagram
                                 if child.tag not in {"elements", "conductors"}),
            attributes=tuple(diagram.attrib.items()),
        ))

    normalizar_terminais(root)
    propriedades = {}
    for secao in root.findall("properties"):
        for prop in secao.findall("property"):
            nome = (prop.get("name") or "").strip()
            if nome:
                propriedades[nome] = "".join(prop.itertext())
    return Project(
        title=root.get("title", ""),
        version=root.get("version", ""),
        sheets=tuple(sheets),
        embedded_symbols=sum(1 for _ in root.iter("definition")),
        attributes=tuple(root.attrib.items()),
        properties=propriedades,
    )


def load_project(path: str | Path) -> Project:
    source = Path(path)
    if source.stat().st_size > MAX_PROJECT_BYTES:
        raise ProjectFormatError("Projeto excede o limite de leitura de 32 MiB")
    return parse_project(source.read_bytes())

