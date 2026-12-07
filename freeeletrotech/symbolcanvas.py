"""Tela de desenho do símbolo (QGraphicsView) para o editor de biblioteca.

Coordenadas iguais às do `.elmt`: X para a direita, Y para baixo (o mesmo
referencial do `hotspot` e dos terminais). A grade ajuda a posicionar.
"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .symbols import Primitiva, TerminalSimbolo

CORES = {
    'fundo': '#ffffff', 'grade': '#dbe3ee', 'eixo': '#94a3b8',
    'primitiva': '#111827', 'terminal': '#1d4ed8', 'selecao': '#dc2626',
    'hotspot': '#ea580c',
}


class CanvasSimbolo(QtWidgets.QGraphicsView):
    """Desenho do símbolo com ferramentas de linha, retângulo, círculo e terminal."""

    mudou = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cena = QtWidgets.QGraphicsScene(self)
        self.setScene(self.cena)
        self.setRenderHint(QtGui.QPainter.Antialiasing)
        self.setBackgroundBrush(QtGui.QColor(CORES['fundo']))
        self.setMinimumHeight(260)
        self.setDragMode(QtWidgets.QGraphicsView.NoDrag)
        self.simbolo = None
        self.ferramenta = 'selecionar'
        self.grade = 2.5
        self.escala = 3.0            # 1 unidade do símbolo = 3 px na tela
        self._inicio = None
        self._arrastando = None
        self._selecionado = None     # ('terminal'|'primitiva', índice)

    # ---------- estado ----------
    def definir_simbolo(self, simbolo) -> None:
        self.simbolo = simbolo
        self.atualizar()

    def definir_ferramenta(self, ferramenta: str) -> None:
        self.ferramenta = ferramenta
        self.setCursor(QtCore.Qt.CrossCursor if ferramenta != 'selecionar'
                       else QtCore.Qt.ArrowCursor)

    def _ajustar(self, valor: float) -> float:
        return round(valor / self.grade) * self.grade

    def _mundo(self, ponto: QtCore.QPointF) -> tuple[float, float]:
        return (self._ajustar(ponto.x() / self.escala),
                self._ajustar(ponto.y() / self.escala))

    # ---------- desenho ----------
    def atualizar(self) -> None:
        self.cena.clear()
        if self.simbolo is None:
            return
        largura = self.simbolo.largura * self.escala
        altura = self.simbolo.altura * self.escala
        self.cena.setSceneRect(-largura, -altura, largura * 2, altura * 2)
        self._desenhar_grade(largura, altura)
        self._desenhar_primitivas()
        self._desenhar_terminais()
        self._desenhar_hotspot()
        self.fitInView(self.cena.sceneRect().adjusted(-20, -20, 20, 20),
                       QtCore.Qt.KeepAspectRatio)

    def _desenhar_grade(self, largura: float, altura: float) -> None:
        caneta = QtGui.QPen(QtGui.QColor(CORES['grade']), 0.6)
        passo = self.grade * self.escala
        if passo < 4:
            passo *= 2
        limite_x = int(largura) + 1
        limite_y = int(altura) + 1
        for i in range(-limite_x, limite_x, int(passo)):
            self.cena.addLine(i, -altura, i, altura, caneta)
        for j in range(-limite_y, altura and int(altura) + 1, int(passo)):
            self.cena.addLine(-largura, j, largura, j, caneta)
        eixo = QtGui.QPen(QtGui.QColor(CORES['eixo']), 1.2)
        self.cena.addLine(0, -altura, 0, altura, eixo)
        self.cena.addLine(-largura, 0, largura, 0, eixo)

    def _caneta(self, selecionado: bool = False) -> QtGui.QPen:
        cor = CORES['selecao'] if selecionado else CORES['primitiva']
        return QtGui.QPen(QtGui.QColor(cor), 1.6)

    def _desenhar_primitivas(self) -> None:
        e = self.escala
        for indice, primitiva in enumerate(self.simbolo.primitivas):
            selecionada = self._selecionado == ('primitiva', indice)
            caneta = self._caneta(selecionada)
            if primitiva.tipo == 'line':
                self.cena.addLine(primitiva.x * e, primitiva.y * e,
                                  primitiva.x2 * e, primitiva.y2 * e, caneta)
            elif primitiva.tipo == 'rect':
                self.cena.addRect(primitiva.x * e, primitiva.y * e,
                                  primitiva.x2 * e, primitiva.y2 * e, caneta)
            elif primitiva.tipo == 'circle':
                raio = abs(primitiva.x2) * e / 2
                self.cena.addEllipse(primitiva.x * e - raio, primitiva.y * e - raio,
                                     2 * raio, 2 * raio, caneta)
            elif primitiva.tipo == 'polygon':
                pontos = [QtCore.QPointF(primitiva.x * e, primitiva.y * e),
                          QtCore.QPointF(primitiva.x2 * e, primitiva.y * e),
                          QtCore.QPointF(primitiva.x2 * e, primitiva.y2 * e)]
                self.cena.addPolygon(QtGui.QPolygonF(pontos), caneta)

    def _desenhar_terminais(self) -> None:
        e = self.escala
        for indice, terminal in enumerate(self.simbolo.terminais):
            selecionado = self._selecionado == ('terminal', indice)
            cor = QtGui.QColor(CORES['selecao'] if selecionado else CORES['terminal'])
            tamanho = 7
            item = self.cena.addRect(terminal.x * e - tamanho / 2,
                                     terminal.y * e - tamanho / 2,
                                     tamanho, tamanho,
                                     QtGui.QPen(cor, 1.4),
                                     QtGui.QBrush(QtGui.QColor('#dbeafe')))
            item.setData(0, ('terminal', indice))
            rotulo = self.cena.addText(terminal.orientacao)
            rotulo.setDefaultTextColor(cor)
            rotulo.setPos(terminal.x * e + 5, terminal.y * e - 14)
            rotulo.setScale(0.8)

    def _desenhar_hotspot(self) -> None:
        e = self.escala
        x, y = self.simbolo.hotspot_x * e, self.simbolo.hotspot_y * e
        self.cena.addEllipse(x - 3, y - 3, 6, 6,
                             QtGui.QPen(QtGui.QColor(CORES['hotspot']), 1.2))

    # ---------- interação ----------
    def mousePressEvent(self, evento):
        if self.simbolo is None:
            return super().mousePressEvent(evento)
        ponto = self._mundo(self.mapToScene(evento.position().toPoint()))
        if evento.button() == QtCore.Qt.RightButton:
            self.definir_ferramenta('selecionar')
            return
        if self.ferramenta == 'terminal':
            self.simbolo.terminais.append(TerminalSimbolo(ponto[0], ponto[1], 'n'))
            self._selecionado = ('terminal', len(self.simbolo.terminais) - 1)
            self.atualizar()
            self.mudou.emit()
            return
        if self.ferramenta in {'linha', 'retangulo', 'circulo'}:
            if self._inicio is None:
                self._inicio = ponto
            else:
                self._criar_primitiva(self._inicio, ponto)
                self._inicio = None
            return
        # selecionar/mover terminal
        alvo = self._terminal_em(ponto)
        self._selecionado = ('terminal', alvo) if alvo is not None else None
        self._arrastando = alvo
        self.atualizar()

    def mouseMoveEvent(self, evento):
        if self._arrastando is not None and self.simbolo is not None:
            ponto = self._mundo(self.mapToScene(evento.position().toPoint()))
            terminal = self.simbolo.terminais[self._arrastando]
            terminal.x, terminal.y = ponto
            self.atualizar()
            self.mudou.emit()
            return
        super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento):
        if self._arrastando is not None:
            self._arrastando = None
            self.mudou.emit()
        super().mouseReleaseEvent(evento)

    def _terminal_em(self, ponto) -> int | None:
        limite = max(3.0, self.grade)
        for indice, terminal in enumerate(self.simbolo.terminais):
            if (abs(terminal.x - ponto[0]) <= limite
                    and abs(terminal.y - ponto[1]) <= limite):
                return indice
        return None

    def _criar_primitiva(self, inicio, fim) -> None:
        x1, y1 = inicio
        x2, y2 = fim
        if self.ferramenta == 'linha':
            self.simbolo.primitivas.append(Primitiva('line', x1, y1, x2, y2))
        elif self.ferramenta == 'retangulo':
            self.simbolo.primitivas.append(
                Primitiva('rect', min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
        elif self.ferramenta == 'circulo':
            diametro = max(abs(x2 - x1), abs(y2 - y1))
            self.simbolo.primitivas.append(Primitiva('circle', x1, y1, diametro, 0))
        self.atualizar()
        self.mudou.emit()

    def remover_selecionado(self) -> bool:
        if self._selecionado is None or self.simbolo is None:
            return False
        tipo, indice = self._selecionado
        lista = self.simbolo.terminais if tipo == 'terminal' else self.simbolo.primitivas
        if not 0 <= indice < len(lista):
            return False
        del lista[indice]
        self._selecionado = None
        self.atualizar()
        self.mudou.emit()
        return True
