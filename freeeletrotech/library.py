"""Biblioteca de símbolos do QElectroTech usada pela bancada.

Indexa os arquivos ``.elmt`` da biblioteca do sistema sob demanda (sem carregar
todos os símbolos em memória) e oferece busca por nome e prévia SVG usando o
mesmo renderizador do editor.
"""
from __future__ import annotations

from dataclasses import dataclass
import unicodedata
from pathlib import Path
import xml.etree.ElementTree as ET

from .qet import ElementFormatError, load_element
from .svg import render_preview

# Onde a biblioteca do QElectroTech pode estar, na ordem em que é procurada.
# A lista cobre instalação por pacote, Flatpak (host em /run/host), AppImage e
# uma pasta escolhida pelo usuário na variável FREELETROTECH_BIBLIOTECA.
def bibliotecas_possiveis() -> list[Path]:
    import os
    candidatos = []
    escolhida = os.environ.get('FREELETROTECH_BIBLIOTECA', '').strip()
    if escolhida:
        candidatos.append(Path(escolhida).expanduser())
    # a biblioteca do sistema primeiro; a coleção do usuário é o último recurso
    candidatos.extend([
        Path('/usr/share/qelectrotech/elements'),
        Path('/usr/local/share/qelectrotech/elements'),
        Path('/run/host/usr/share/qelectrotech/elements'),   # FreeCAD em Flatpak
        Path('/app/share/qelectrotech/elements'),            # QET em Flatpak
        Path('/snap/qelectrotech/current/usr/share/qelectrotech/elements'),
        Path.home() / '.local' / 'share' / 'qelectrotech' / 'elements',
    ])
    return candidatos


def biblioteca_encontrada() -> Path | None:
    for caminho in bibliotecas_possiveis():
        if caminho.is_dir() and any(caminho.glob('*')):
            return caminho
    return None


BIBLIOTECA_PADRAO = biblioteca_encontrada() or Path('/usr/share/qelectrotech/elements')

# Termos em português → equivalentes usados na biblioteca (fr/en)
SINONIMOS = {
    'contator': ('contacteur', 'contactor'),
    'disjuntor': ('disjoncteur', 'breaker'),
    'motor': ('moteur', 'motor'),
    'lampada': ('lampe', 'lamp'),
    'sinaleiro': ('lampe', 'voyant', 'lamp'),
    'rele': ('relais', 'relay'),
    'borne': ('borne', 'terminal'),
    'botoeira': ('bouton', 'button'),
    'fusivel': ('fusible', 'fuse'),
    'terra': ('terre', 'earth', 'ground'),
    'transformador': ('transformateur', 'transformer'),
    'seccionadora': ('sectionneur', 'switch'),
}
MAX_SIMBOLO_BYTES = 512 * 1024


@dataclass(frozen=True)
class Simbolo:
    caminho: Path
    categoria: str
    nome: str
    rotulo: str

    @property
    def tipo_embed(self) -> str:
        return 'embed://' + str(self.caminho.relative_to(BIBLIOTECA_PADRAO)) if \
            self.caminho.is_relative_to(BIBLIOTECA_PADRAO) else 'embed://' + self.caminho.name


def _rotulo(caminho: Path) -> str:
    """Lê os nomes traduzidos sem carregar a geometria inteira."""
    try:
        if caminho.stat().st_size > MAX_SIMBOLO_BYTES:
            return caminho.stem
        arvore = ET.parse(caminho)
    except (ET.ParseError, OSError):
        return caminho.stem
    nomes = {}
    for nome in arvore.getroot().findall('./names/name'):
        texto = (nome.text or '').strip()
        if texto:
            nomes[nome.get('lang', '')] = texto
    for idioma in ('pt', 'pt_BR', 'en', 'fr', 'es'):
        if idioma in nomes:
            return nomes[idioma]
    return next(iter(nomes.values()), caminho.stem)


class Biblioteca:
    """Índice leve da biblioteca; a geometria só é lida ao inserir/pré-visualizar."""

    def __init__(self, raiz: Path | str | None = None, incluir_usuario: bool = True):
        self.raiz = Path(raiz) if raiz else BIBLIOTECA_PADRAO
        self.incluir_usuario = incluir_usuario
        self._indice: list[Simbolo] | None = None

    @property
    def raizes(self) -> list[Path]:
        """Coleções lidas: a do usuário (símbolos criados aqui) vem primeiro."""
        raizes = []
        if self.incluir_usuario:
            raizes.append(Path.home() / '.local' / 'share' / 'qelectrotech' / 'elements')
        raizes.append(self.raiz)
        return [r for i, r in enumerate(raizes) if r.is_dir() and r not in raizes[:i]]

    # ---------- índice ----------
    def _montar(self) -> list[Simbolo]:
        itens: list[Simbolo] = []
        vistos = set()
        for raiz in self.raizes:
            for caminho in sorted(raiz.rglob('*.elmt')):
                if caminho in vistos:
                    continue
                vistos.add(caminho)
                try:
                    relativo = caminho.relative_to(raiz)
                except ValueError:
                    relativo = Path(caminho.name)
                categoria = relativo.parent.as_posix()
                itens.append(Simbolo(caminho=caminho, categoria=categoria,
                                     nome=caminho.stem, rotulo=_rotulo(caminho)))
        return itens

    def recarregar(self) -> None:
        """Descarta o índice para reler a biblioteca (após criar um símbolo)."""
        self._indice = None

    @property
    def simbolos(self) -> list[Simbolo]:
        if self._indice is None:
            self._indice = self._montar()
        return self._indice

    def recarregar(self) -> None:
        self._indice = None

    # ---------- consultas ----------
    def categorias(self, profundidade: int = 2) -> list[str]:
        """Categorias navegáveis (dois primeiros níveis, ex.: 10_electric/10_allpole)."""
        vistas = set()
        for simbolo in self.simbolos:
            partes = [p for p in simbolo.categoria.split('/') if p][:profundidade]
            if partes:
                vistas.add('/'.join(partes))
        return sorted(vistas)

    @staticmethod
    def _normalizar(texto: str) -> str:
        sem_acento = unicodedata.normalize('NFKD', texto or '')
        return ''.join(c for c in sem_acento if not unicodedata.combining(c)).lower()

    def pesquisar(self, termo: str, limite: int = 200) -> list[Simbolo]:
        """Busca por nome/categoria; aceita termos em português via sinônimos."""
        termo = self._normalizar((termo or '').strip())
        if not termo:
            return self.simbolos[:limite]
        partes = [p for p in termo.split() if p]
        traducoes: list[str] = []
        for chave, equivalentes in SINONIMOS.items():
            if chave in termo:
                traducoes.extend(self._normalizar(t) for t in equivalentes)
        achados: list[Simbolo] = []
        for simbolo in self.simbolos:
            alvo = self._normalizar(f'{simbolo.rotulo} {simbolo.nome}')
            caminho = self._normalizar(simbolo.categoria)
            if all(p in alvo or p in caminho for p in partes):
                achados.append(simbolo)
            elif traducoes and any(t in alvo for t in traducoes):
                achados.append(simbolo)
            if len(achados) >= limite:
                break
        return achados

    def por_categoria(self, categoria: str, limite: int = 500) -> list[Simbolo]:
        prefixo = (categoria or '').rstrip('/')
        if not prefixo:
            return self.simbolos[:limite]
        return [s for s in self.simbolos
                if s.categoria == prefixo or s.categoria.startswith(prefixo + '/')][:limite]

    # ---------- variantes ----------
    CORES = ('azul', 'verde', 'vermelha', 'vermelho', 'amarela', 'amarelo',
             'branca', 'branco', 'laranja', 'violeta', 'rosa', 'cinza')
    ESTADOS = (('_no_ref', 'NA'), ('_nc_ref', 'NF'), ('_na', 'NA'), ('_nf', 'NF'),
               ('_no', 'NA'), ('_nc', 'NF'),
               ('normalmente_aberto', 'NA'), ('normalmente_fechado', 'NF'))

    @classmethod
    def _chave_variante(cls, nome_arquivo: str):
        """Agrupa símbolos irmãos (lâmpada azul/verde, contato NA/NF…).

        Devolve ``(chave, rótulo)``: símbolos com a mesma chave são variantes
        entre si e o rótulo é o que os diferencia (cor ou estado).
        """
        base = nome_arquivo[:-5] if nome_arquivo.endswith('.elmt') else nome_arquivo
        base = base.lower()
        for cor in cls.CORES:
            if base.endswith('-' + cor) or base.endswith('_' + cor):
                return base[:-(len(cor) + 1)], cor.capitalize()
        for sufixo, rotulo in cls.ESTADOS:
            if base.endswith(sufixo):
                return base[:-len(sufixo)], rotulo
        return base, ''

    def variantes(self, simbolo: Simbolo) -> list:
        """Lista ``(rótulo, Simbolo)`` com o próprio símbolo e seus irmãos."""
        chave, _ = self._chave_variante(simbolo.caminho.name)
        grupo = []
        for outro in self.simbolos:
            if outro.caminho.parent != simbolo.caminho.parent:
                continue
            if self._chave_variante(outro.caminho.name)[0] != chave:
                continue
            grupo.append(outro)
        if len(grupo) <= 1:
            return []
        grupo.sort(key=lambda s: self._chave_variante(s.caminho.name)[1])
        rotulos = [self._chave_variante(s.caminho.name)[1] for s in grupo]
        if '' in rotulos:
            # símbolo base sem sufixo: nomeia pelo oposto dos irmãos
            if 'NF' in rotulos:
                rotulos[rotulos.index('')] = 'NA'
            elif 'NA' in rotulos:
                rotulos[rotulos.index('')] = 'NF'
            else:
                rotulos[rotulos.index('')] = 'Padrão'
        return list(zip(rotulos, grupo))

    # ---------- geometria ----------
    def elemento(self, simbolo: Simbolo):
        return load_element(simbolo.caminho)

    def previa_svg(self, simbolo: Simbolo, mostrar_terminais: bool = False) -> str:
        elemento = self.elemento(simbolo)
        return render_preview(elemento, show_terminals=mostrar_terminais).svg
