# FreeEletroTech

Bancada de **desenho elétrico** para o FreeCAD, compatível com o formato do
[QElectroTech](https://qelectrotech.org/) (`.qet` e `.elmt`): desenhe o esquemático no
FreeCAD e abra/entregue o mesmo projeto no QElectroTech — e vice-versa.

Aplicada a projetos industriais, painéis de comando e refrigeração comercial: planta baixa
com o elétrico por cima, unifilar, comando e força, lista de material e cabos.

## Recursos

| Área | O que faz |
|---|---|
| **Biblioteca** | Busca na biblioteca do QElectroTech (8.000+ símbolos), miniaturas, variantes (cor de sinaleiro, NA/NF), favoritos, coleção do usuário e **editor gráfico de símbolos** (`.elmt`) |
| **Desenho** | Inserir símbolo, condutores com derivação, mover/rotacionar, copiar/colar/duplicar, seleção múltipla, alinhar, distribuir, grade de 1 a 20 mm e **snap a terminais** |
| **Fundo de folha** | Planta vinda de **TechDraw** (projetada), **PDF**, **imagem** ou **DXF** — desenhe o elétrico por cima |
| **Identificação** | Numeração de fios com fórmula (`{cabo}-{seq:02}`, `{folio}.{seq}`), cabos com seção, renumeração por tipo (-Q, -F, -K…) e referências cruzadas |
| **Folhas** | Nova/renomear/duplicar/excluir, mover (▲▼) e renumerar fólios, carimbo editável |
| **Verificação** | Terminal livre, condutor duplicado/curto, cabo incompleto, símbolo ausente |
| **Entrega** | PDF (por intervalo e escala), DXF para QCAD, prancha TechDraw para impressão, relatório HTML autocontido, CSV de materiais e de cabos, projeto `.qet` |
| **Edição** | Desfazer/refazer com nome da operação, salvar sobre o arquivo com `.bak`, comparar duas versões do projeto |

## Instalação

```bash
git clone https://github.com/SergioUhry/FreeEletroTech.git \
  ~/.local/share/FreeCAD/Mod/FreeEletroTech
```

Reinicie o FreeCAD e escolha a bancada **FreeEletroTech** no seletor de bancadas.
O painel abre em *Exibir → Painéis → FreeEletroTech*.

Requisitos: FreeCAD 1.0 ou superior com PySide6; QElectroTech instalado (a biblioteca de
símbolos é lida de `/usr/share/qelectrotech/elements`). Nenhuma biblioteca Python extra.

## Uso rápido

1. **Novo projeto** (ou **Abrir .qet…**, ou arraste um `.qet` para a área de desenho).
2. **Fundo de folha** → traga a planta (TechDraw/PDF/imagem/DXF).
3. Escolha um símbolo na biblioteca e clique na folha; **Condutor** liga dois terminais.
4. **Verificar projeto** para achar terminais livres e curtos.
5. **Numerar fios**, **Renumerar cabos**, **Vincular** contatos à bobina.
6. **Exportar**: PDF, DXF, relatório HTML, lista de materiais e prancha.

## Compatibilidade com o QElectroTech

Os arquivos produzidos abrem no QElectroTech **sem erros de condutor/terminal** e os símbolos
são desenhados. As causas raiz encontradas no código do QET estão documentadas no
[CHANGELOG](CHANGELOG.md): orientação de terminal numérica, pastas da coleção com `&`,
casca do projeto e o atributo `ic`.

## Desenvolvimento

```bash
# testes unitários (Python puro)
python3 -m unittest discover -s tests

# teste gráfico (precisa do FreeCAD, roda offscreen)
QT_QPA_PLATFORM=offscreen freecadcmd tests_gui/test_drag_offscreen.py
# resultado em /tmp/guitest_diag.txt, evidências em tests_gui/evidencias/
```

Testes que dependem de Qt ou do TechDraw são **ignorados** sob Python puro e rodam dentro do
FreeCAD. Estado atual: 168 testes, 12 deles dependentes do FreeCAD.

**Atenção:** nunca deixe cópias da bancada dentro de `Mod/` (backups, `-copia`, etc.) — o
FreeCAD registra cada pasta como bancada e o `import freeeletrotech` pode carregar a cópia
antiga. Guarde backups fora de `Mod/`.

## Licença

GPL-2.0-or-later (mesma família do QElectroTech, cuja biblioteca de símbolos é usada).
Veja [LICENSE](LICENSE).
