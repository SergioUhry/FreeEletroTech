"""Exportação de projetos QET: PDF vetorial das folhas e lista de componentes.

As funções aqui são usadas tanto pela interface do FreeCAD quanto pela linha de
comando, para que o resultado seja idêntico nos dois caminhos.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from .project import parse_project

SVG_NS = "http://www.w3.org/2000/svg"


class ExportError(ValueError):
    """Falha controlada na exportação."""


def _ferramenta(nome: str) -> str:
    caminho = shutil.which(nome)
    if not caminho:
        raise ExportError(f"Ferramenta necessária não encontrada: {nome}")
    return caminho


def _escalar_svg(svg: str, escala: float) -> str:
    """Muda o tamanho físico do SVG (o desenho acompanha), sem tocar no viewBox."""
    fator = float(escala or 1.0)
    if abs(fator - 1.0) < 1e-9:
        return svg
    import re

    def _trocar(match):
        valor = float(match.group(2)) * fator
        return f'{match.group(1)}="{valor:.4f}{match.group(3) or ""}"'

    return re.sub(r'\b(width|height)="([0-9.]+)([a-z]{2})?"', _trocar, svg, count=2)


def interpretar_folhas(texto: str, total: int) -> list[int]:
    """Converte ``"1-3,5"`` (1-based, como o usuário lê) em índices 0-based."""
    texto = (texto or '').strip()
    if not texto or texto.lower() in {'todas', '*'}: 
        return list(range(total))
    indices = []
    for parte in texto.replace(';', ',').split(','):
        parte = parte.strip()
        if not parte:
            continue
        if '-' in parte:
            inicio, _, fim = parte.partition('-')
            try:
                a, b = int(inicio), int(fim)
            except ValueError as exc:
                raise ExportError(f'Intervalo inválido: {parte}') from exc
            if a > b:
                a, b = b, a
            indices.extend(range(a - 1, b))
        else:
            try:
                indices.append(int(parte) - 1)
            except ValueError as exc:
                raise ExportError(f'Folha inválida: {parte}') from exc
    vistos, unicos = set(), []
    for indice in indices:
        if not 0 <= indice < total:
            raise ExportError(f'Folha fora do intervalo: {indice + 1}')
        if indice not in vistos:
            vistos.add(indice)
            unicos.append(indice)
    if not unicos:
        raise ExportError('Nenhuma folha selecionada')
    return unicos


def exportar_pdf(previewer, destino: str | Path, indices: list[int] | None = None,
                 escala: float = 1.0) -> Path:
    """Renderiza as folhas em SVG e monta um PDF vetorial único.

    ``previewer`` precisa expor ``project`` (com ``sheets``) e ``render_sheet``.
    O destino nunca é sobrescrito.
    """
    inkscape = _ferramenta("inkscape")
    unir = _ferramenta("pdfunite")
    alvo = Path(destino).expanduser()
    if alvo.suffix.lower() != ".pdf":
        raise ExportError("A saída deve ter extensão .pdf")
    if alvo.exists():
        raise ExportError(f"Já existe um arquivo em {alvo}")
    total = len(previewer.project.sheets)
    selecionadas = list(range(total)) if indices is None else list(indices)
    if not selecionadas:
        raise ExportError("Nenhuma folha selecionada")
    for indice in selecionadas:
        if not 0 <= indice < total:
            raise ExportError(f"Folha fora do intervalo: {indice}")

    with tempfile.TemporaryDirectory() as pasta:
        temporarios: list[str] = []
        for indice in selecionadas:
            folha = previewer.render_sheet(indice, grade=False)  # grade é auxílio de tela
            svg_path = Path(pasta) / f"folha_{indice:03d}.svg"
            svg_path.write_text(_escalar_svg(folha.svg, escala), encoding="utf-8")
            pdf_path = Path(pasta) / f"folha_{indice:03d}.pdf"
            subprocess.run([inkscape, str(svg_path), "--export-type=pdf",
                            f"--export-filename={pdf_path}"],
                           check=True, capture_output=True)
            temporarios.append(str(pdf_path))
        juntado = Path(pasta) / "projeto.pdf"
        subprocess.run([unir, *temporarios, str(juntado)],
                       check=True, capture_output=True)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        with alvo.open("xb") as saida:
            saida.write(juntado.read_bytes())
    return alvo


def exportar_relatorio(previewer, destino: str | Path, editor=None) -> tuple[Path, int]:
    """Relatório HTML autocontido: capa, folhas em SVG, materiais, cabos e verificação."""
    from html import escape

    alvo = Path(destino).expanduser()
    if alvo.suffix.lower() not in {".html", ".htm"}:
        raise ExportError("A saída deve ter extensão .html")
    if alvo.exists():
        raise ExportError(f"Já existe um arquivo em {alvo}")
    projeto = previewer.project
    carimbo = {}
    if editor is not None:
        for chave, valor in editor.properties().items():
            carimbo[chave] = valor

    def tabela(cabecalho, linhas):
        saida = ['<table><thead><tr>']
        saida += [f'<th>{escape(str(c))}</th>' for c in cabecalho]
        saida.append('</tr></thead><tbody>')
        for linha in linhas:
            saida.append('<tr>' + ''.join(
                f'<td>{escape(str(valor))}</td>' for valor in linha) + '</tr>')
        saida.append('</tbody></table>')
        return ''.join(saida)

    partes = ["""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Relatório do projeto</title>
<style>
 body{font-family:system-ui,sans-serif;margin:24px;color:#111827}
 h1{font-size:22px;margin:0 0 4px} h2{font-size:16px;margin:24px 0 8px;border-bottom:1px solid #cbd5e1;padding-bottom:4px}
 .sub{color:#6b7280;font-size:13px;margin-bottom:16px}
 table{border-collapse:collapse;font-size:12px;margin:8px 0}
 th,td{border:1px solid #cbd5e1;padding:4px 8px;text-align:left}
 th{background:#f1f5f9}
 .folha{border:1px solid #cbd5e1;margin:12px 0;padding:8px}
 .folha svg{max-width:100%;height:auto}
 .erro{color:#b91c1c;font-weight:600} .aviso{color:#b45309} .info{color:#1d4ed8}
 .resumo span{margin-right:16px}
</style></head><body>"""]
    titulo = escape(projeto.title or 'Projeto')
    partes.append(f'<h1>{titulo}</h1>')
    partes.append(f'<div class="sub">{len(projeto.sheets)} folha(s) · '
                  f'gerado em {__import__("datetime").date.today().isoformat()}</div>')
    rotulos_carimbo = {
        'uhry-empresa': 'Empresa', 'uhry-cliente': 'Cliente',
        'uhry-responsavel': 'Responsável', 'uhry-escala': 'Escala',
    }
    if carimbo:
        linhas = [(rotulos_carimbo[chave], valor) for chave, valor in sorted(carimbo.items())
                  if chave in rotulos_carimbo and str(valor).strip()]
        if linhas:
            partes.append('<h2>Carimbo</h2>')
            partes.append(tabela(['Campo', 'Valor'], linhas))

    problemas = editor.electrical_report() if editor is not None else []
    contagem = {}
    for problema in problemas:
        contagem[problema.severidade] = contagem.get(problema.severidade, 0) + 1
    partes.append('<h2>Verificação</h2><div class="resumo">')
    for severidade in ('erro', 'aviso', 'info'):
        partes.append(f'<span class="{severidade}">{severidade}: {contagem.get(severidade, 0)}</span>')
    partes.append('</div>')
    if problemas:
        partes.append(tabela(['Severidade', 'Folha', 'Descrição'],
                             [(p.severidade, p.folha_titulo, p.descricao)
                              for p in problemas[:200]]))

    partes.append('<h2>Folhas</h2>')
    for indice in range(len(projeto.sheets)):
        folha = projeto.sheets[indice]
        svg = previewer.render_sheet(indice, grade=False).svg
        partes.append(f'<div class="folha"><div class="sub">{indice + 1:02d} — '
                      f'{escape(folha.title or "Sem título")}</div>{svg}</div>')

    partes.append('<h2>Materiais</h2>')
    por_simbolo = {}
    for folha in projeto.sheets:
        for componente in folha.components:
            simbolo = componente.symbol_path.rsplit('/', 1)[-1]
            rotulo = ''
            if editor is not None:
                rotulo = editor._identificacao(folha.index, componente.index)
            por_simbolo.setdefault(simbolo, []).append(rotulo)
    linhas = [(simbolo, ', '.join(sorted(r for r in rotulos if r)) or '—', len(rotulos))
              for simbolo, rotulos in sorted(por_simbolo.items())]
    partes.append(tabela(['Símbolo', 'Identificações', 'Qtd'], linhas))

    cabos = editor.cable_summary() if editor is not None else []
    if cabos:
        partes.append('<h2>Cabos</h2>')
        partes.append(tabela(['Cabo', 'Fios', 'Seções', 'Cores'],
                             [(c['cabo'], c['fios'], ', '.join(c['secoes']) or '—',
                               ', '.join(c['cores']) or '—') for c in cabos]))

    fios = [(folha.index + 1, fio.label or '—', dict(fio.attributes).get('cable', '') or '—',
             dict(fio.attributes).get('conductor_section', '') or '—')
            for folha in projeto.sheets for fio in folha.conductors]
    if fios:
        partes.append('<h2>Condutores</h2>')
        partes.append(tabela(['Folha', 'Número', 'Cabo', 'Seção'], fios))

    partes.append('</body></html>')
    alvo.write_text(''.join(partes), encoding='utf-8')
    return alvo, len(fios)


def exportar_materiais(dados: bytes, destino: str | Path, editor=None) -> tuple[Path, int]:
    """CSV consolidado: componentes, cabos e condutores numa só lista de material."""
    alvo = Path(destino).expanduser()
    if alvo.suffix.lower() != ".csv":
        raise ExportError("A saída deve ter extensão .csv")
    if alvo.exists():
        raise ExportError(f"Já existe um arquivo em {alvo}")
    projeto = parse_project(dados)
    root = ET.fromstring(dados.decode("utf-8-sig"))
    identificacoes = {}
    for sheet_index, diagram in enumerate(root.findall("diagram")):
        for component_index, element in enumerate(diagram.findall("./elements/element")):
            rotulo = ""
            for campo in element.findall("./dynamic_texts/dynamic_elmt_text"):
                texto = campo.find("text")
                conteudo = "".join(texto.itertext()).strip() if texto is not None else ""
                if conteudo:
                    rotulo = conteudo
                    break
            identificacoes[(sheet_index, component_index)] = rotulo

    linhas = 0
    with alvo.open("x", encoding="utf-8", newline="") as saida:
        saida.write("tipo;item;descricao;quantidade;unidade;folha\n")
        # componentes agrupados por símbolo
        por_simbolo = {}
        for folha in projeto.sheets:
            for componente in folha.components:
                simbolo = componente.symbol_path.rsplit("/", 1)[-1]
                por_simbolo.setdefault(simbolo, []).append(
                    (identificacoes.get((folha.index, componente.index), ""), folha.index))
        for simbolo in sorted(por_simbolo):
            itens = por_simbolo[simbolo]
            rotulos = ",".join(sorted({r for r, _ in itens if r}))
            saida.write(f"componente;{simbolo};{rotulos};{len(itens)};un;\n")
            linhas += 1
        # cabos
        resumo = editor.cable_summary() if editor is not None else []
        for cabo in resumo:
            secoes = ",".join(cabo["secoes"]) or "-"
            saida.write(f"cabo;{cabo['cabo']};secao {secoes};{cabo['fios']};fios;\n")
            linhas += 1
        # condutores
        total_fios = sum(len(folha.conductors) for folha in projeto.sheets)
        numerados = sum(1 for folha in projeto.sheets for fio in folha.conductors if fio.label)
        saida.write(f"condutor;total;numerados {numerados} de {total_fios};{total_fios};un;\n")
        linhas += 1
    return alvo, linhas


def exportar_cabos(previewer, destino: str | Path, editor=None) -> tuple[Path, int]:
    """Gera CSV da lista de cabos: cabo, folha, fio, seção, cor, de, para."""
    alvo = Path(destino).expanduser()
    if alvo.suffix.lower() != ".csv":
        raise ExportError("A saída deve ter extensão .csv")
    if alvo.exists():
        raise ExportError(f"Já existe um arquivo em {alvo}")
    resumo = editor.cable_summary() if editor is not None else []
    linhas = 0
    with alvo.open("x", encoding="utf-8", newline="") as saida:
        saida.write("cabo;folha;fio;secao;cor;de;para\n")
        for cabo in resumo:
            for fio in cabo["detalhe"]:
                saida.write(
                    f"{cabo['cabo']};{fio['folha'] + 1};{fio['fio']};{fio['secao']};"
                    f"{fio['cor']};{fio['de']};{fio['para']}\n")
                linhas += 1
    return alvo, linhas


def exportar_lista(dados: bytes, destino: str | Path) -> tuple[Path, int]:
    """Gera CSV com folha, índice, símbolo e identificação de cada componente."""
    alvo = Path(destino).expanduser()
    if alvo.suffix.lower() != ".csv":
        raise ExportError("A saída deve ter extensão .csv")
    if alvo.exists():
        raise ExportError(f"Já existe um arquivo em {alvo}")
    projeto = parse_project(dados)  # valida o conteúdo antes de escrever
    root = ET.fromstring(dados.decode("utf-8-sig"))
    linhas = 0
    with alvo.open("x", encoding="utf-8", newline="") as saida:
        saida.write("folha;indice;simbolo;identificacao\n")
        for sheet_index, diagram in enumerate(root.findall("diagram")):
            for component_index, element in enumerate(diagram.findall("./elements/element")):
                simbolo = (element.get("type", "") or "").rsplit("/", 1)[-1]
                identificacao = ""
                for campo in element.findall("./dynamic_texts/dynamic_elmt_text"):
                    texto = campo.find("text")
                    conteudo = "".join(texto.itertext()).strip() if texto is not None else ""
                    if conteudo:
                        identificacao = conteudo.replace(";", ",")
                        break
                saida.write(f"{sheet_index + 1};{component_index + 1};{simbolo};{identificacao}\n")
                linhas += 1
    return alvo, linhas
