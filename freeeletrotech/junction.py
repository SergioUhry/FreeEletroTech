"""Ponto de derivação (junção) compatível com o formato QET.

O QElectroTech não guarda um nó de junção no arquivo: ele desenha o ponto onde
condutores se encontram. Para manter o arquivo 100% dentro do formato (todo
condutor ligado a terminais reais), a derivação é feita com um **elemento de
junção** — um símbolo pequeno de 4 terminais que é embutido no projeto como
qualquer outro símbolo da biblioteca.
"""
from __future__ import annotations

NOME = 'uhry_junction.elmt'
TIPO = f'embed://import/{NOME}'
LADO = 8.0
CENTRO = LADO / 2

DEFINICAO = f'''<definition type="element" version="0.80" link_type="simple"
            width="{LADO:g}" height="{LADO:g}" hotspot_x="{CENTRO:g}" hotspot_y="{CENTRO:g}">
  <uuid uuid="{{6f1c7c2e-6f2c-4a53-9d0a-1b8f0e0c0a11}}"/>
  <names><name lang="pt">Ponto de derivação</name><name lang="en">Junction</name></names>
  <kindInformations/>
  <elementInformations/>
  <informations>Ponto de derivação da FreeEletroTech</informations>
  <description>
    <circle x="{CENTRO:g}" y="{CENTRO:g}" diameter="3" antialias="true"
            style="line-style:normal;line-weight:normal;filling:black;color:black"/>
  </description>
  <terminals>
    <terminal x="{CENTRO:g}" y="0" orientation="n"/>
    <terminal x="{LADO:g}" y="{CENTRO:g}" orientation="e"/>
    <terminal x="{CENTRO:g}" y="{LADO:g}" orientation="s"/>
    <terminal x="0" y="{CENTRO:g}" orientation="w"/>
  </terminals>
</definition>'''

# terminais na ordem acima: 0=norte, 1=leste, 2=sul, 3=oeste
DESLOCAMENTOS = {'n': (0.0, -CENTRO), 'e': (CENTRO, 0.0),
                 's': (0.0, CENTRO), 'w': (-CENTRO, 0.0)}


def lado_mais_proximo(origem, ponto):
    """Qual terminal da junção fica do lado de onde o fio vem."""
    dx = ponto[0] - origem[0]
    dy = ponto[1] - origem[1]
    if abs(dx) >= abs(dy):
        return 'e' if dx > 0 else 'w'
    return 's' if dy > 0 else 'n'
