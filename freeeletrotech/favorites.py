"""Favoritos da biblioteca: símbolos marcados pelo usuário, guardados em disco."""
from __future__ import annotations

import json
from pathlib import Path

ARQUIVO = Path.home() / '.local' / 'share' / 'FreeEletroTech' / 'favoritos.json'


class Favoritos:
    """Conjunto de caminhos favoritos com gravação tolerante a falhas."""

    def __init__(self, arquivo: Path | str | None = None):
        self.arquivo = Path(arquivo) if arquivo else ARQUIVO
        self._itens: set[str] = set()
        self.carregar()

    def carregar(self) -> None:
        try:
            dados = json.loads(self.arquivo.read_text(encoding='utf-8'))
        except (OSError, ValueError, TypeError):
            self._itens = set()
            return
        if isinstance(dados, list):
            self._itens = {str(item) for item in dados}

    def salvar(self) -> None:
        try:
            self.arquivo.parent.mkdir(parents=True, exist_ok=True)
            self.arquivo.write_text(
                json.dumps(sorted(self._itens), ensure_ascii=False, indent=1),
                encoding='utf-8')
        except OSError:
            pass   # favorito é conveniência: não pode derrubar o painel

    # ---------- consulta ----------
    def __contains__(self, caminho) -> bool:
        return str(caminho) in self._itens

    def __len__(self) -> int:
        return len(self._itens)

    def caminhos(self) -> list[str]:
        return sorted(self._itens)

    # ---------- edição ----------
    def alternar(self, caminho) -> bool:
        """Marca/desmarca e devolve ``True`` se ficou favorito."""
        chave = str(caminho)
        if chave in self._itens:
            self._itens.discard(chave)
            favorito = False
        else:
            self._itens.add(chave)
            favorito = True
        self.salvar()
        return favorito

    def limpar(self) -> None:
        self._itens.clear()
        self.salvar()
