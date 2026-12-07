"""Layout que quebra linha — usado nas barras de botões do painel.

Com o dock estreito (a folha é retangular e o desenho precisa de largura), os
botões passam para a linha de baixo em vez de serem cortados.
"""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets


class FlowLayout(QtWidgets.QLayout):
    def __init__(self, parent=None, margem: int = 0, espaco_h: int = 4,
                 espaco_v: int = 3):
        super().__init__(parent)
        self._itens: list = []
        self._espaco_h = espaco_h
        self._espaco_v = espaco_v
        self.setContentsMargins(margem, margem, margem, margem)

    # ---------- API exigida pelo QLayout ----------
    def addItem(self, item):
        self._itens.append(item)

    def count(self):
        return len(self._itens)

    def itemAt(self, indice):
        if 0 <= indice < len(self._itens):
            return self._itens[indice]
        return None

    def takeAt(self, indice):
        if 0 <= indice < len(self._itens):
            return self._itens.pop(indice)
        return None

    def expandingDirections(self):
        return QtCore.Qt.Orientations(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, largura):
        return self._organizar(QtCore.QRect(0, 0, largura, 0), medir=True)

    def setGeometry(self, retangulo):
        super().setGeometry(retangulo)
        self._organizar(retangulo, medir=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        tamanho = QtCore.QSize()
        for item in self._itens:
            tamanho = tamanho.expandedTo(item.minimumSize())
        margens = self.contentsMargins()
        return tamanho + QtCore.QSize(margens.left() + margens.right(),
                                      margens.top() + margens.bottom())

    # ---------- organização ----------
    def _organizar(self, retangulo, medir: bool) -> int:
        margens = self.contentsMargins()
        area = retangulo.adjusted(margens.left(), margens.top(),
                                  -margens.right(), -margens.bottom())
        x, y = area.x(), area.y()
        altura_linha = 0
        for item in self._itens:
            dica = item.sizeHint()
            largura_necessaria = dica.width()
            if x + largura_necessaria > area.right() and altura_linha > 0:
                x = area.x()
                y += altura_linha + self._espaco_v
                altura_linha = 0
            if item.widget() is not None and getattr(item.widget(), 'isHidden', lambda: False)():
                continue
            if not medir:
                item.setGeometry(QtCore.QRect(QtCore.QPoint(x, y), dica))
            x += largura_necessaria + self._espaco_h
            altura_linha = max(altura_linha, dica.height())
        return y + altura_linha - area.y()
