# FreeEletroTech

Bancada de desenho elétrico para o FreeCAD, com leitura e gravação no formato do
[QElectroTech](https://qelectrotech.org/) (`.qet` e `.elmt`).

Desenvolvi esta bancada para o meu trabalho com painéis de comando, instalações prediais e
refrigeração comercial. O QElectroTech tem uma biblioteca de símbolos muito boa, mas o
desenho em si é lento para planta baixa e para o dia a dia de obra; o FreeCAD resolve a
parte geométrica e a impressão. A ideia foi juntar as duas coisas sem perder o arquivo:
o mesmo projeto pode ser aberto no QElectroTech, e os arquivos que o QElectroTech gera
podem ser abertos aqui.

## Telas

![Painel da bancada](docs/painel.png)

*Painel: biblioteca, variante do símbolo, ferramentas de desenho, edição e verificação.
O painel é redimensionável e pode ser ancorado à esquerda, à direita ou embaixo;
as barras de botões quebram linha quando ele fica estreito.*

![Planta com o elétrico por cima](docs/planta.png)

*Planta baixa vinda do TechDraw usada como fundo, com as luminárias e o carimbo.*

![Relatório em HTML](docs/relatorio.png)

*Relatório gerado com as folhas, a verificação, a lista de material e os cabos.*

![O mesmo projeto aberto no QElectroTech](docs/qet.png)

*O `.qet` gravado pela bancada aberto no QElectroTech 0.9.*

## O que a bancada faz

**Biblioteca**
Lê a biblioteca instalada do QElectroTech (`/usr/share/qelectrotech/elements`) e a coleção
do usuário. Tem busca por nome e por sinônimo em português, prévia do símbolo, variantes
(cor de sinaleiro, contato NA/NF), favoritos e um editor para criar ou alterar símbolos
`.elmt` — com tabela de primitivas e terminais, ou desenhando direto na tela.

**Desenho**
Inserção de símbolo por clique ou arraste, condutores com ponto de derivação, mover,
girar, copiar, colar, duplicar, seleção múltipla, alinhar, distribuir, grade de 1 a 20 mm
e encaixe nos terminais.

**Planta como fundo**
A folha aceita um desenho de referência em quatro formatos: vista de página do TechDraw
(projetada na direção da vista), PDF, imagem (PNG/JPG) ou DXF. O fundo fica em cinza
tracejado, atrás dos símbolos, e é gravado dentro do próprio `.qet`.

**Identificação**
Numeração de condutores com fórmula (`{seq}`, `{cabo}-{seq:02}`, `{folio}.{seq}`), cabos
com seção, renumeração de componentes por família (-Q, -F, -K, -M, -H…) e referências
cruzadas entre bobina e contatos auxiliares.

**Folhas e carimbo**
Nova folha, renomear, duplicar, excluir, mover a ordem e renumerar os fólios. Carimbo com
empresa, cliente, responsável e escala.

**Verificação e revisão**
Aponta terminal sem condutor, condutor duplicado ou curto, cabo com um único fio, cabo sem
seção e símbolo ausente. Compara duas versões do projeto (componentes, condutores, cabos e
folhas) casando os elementos por UUID.

**Entrega**
PDF vetorial (por intervalo de folhas e com escala de impressão), DXF para QCAD/LibreCAD,
prancha do TechDraw para impressão direta, relatório HTML autocontido, CSV de material e de
cabos, e o próprio `.qet`.

## Requisitos

- FreeCAD 1.0 ou superior, com PySide6 — testado na **1.1.3** e na **26.3** (última estável)
- QElectroTech instalado (a bancada usa a biblioteca de símbolos dele)
- Nenhuma biblioteca Python adicional

A biblioteca é procurada em `/usr/share`, `/usr/local/share`, `/run/host/usr/share`
(FreeCAD em Flatpak), `/app/share` (QElectroTech em Flatpak), snap e, por último, na coleção
do usuário. Para usar outro caminho, defina `FREELETROTECH_BIBLIOTECA`.

## Instalação

```bash
cd ~/.local/share/FreeCAD/Mod
git clone https://github.com/SergioUhry/FreeEletroTech.git
```

Reinicie o FreeCAD e selecione a bancada **FreeEletroTech**. O painel abre em
*Exibir → Painéis → FreeEletroTech*.

Se preferir, baixe o `.zip` da última versão na página de releases e descompacte em
`~/.local/share/FreeCAD/Mod/`.

## Uso

1. **Novo projeto** ou **Abrir .qet…** (também é possível arrastar um `.qet` para a área de desenho).
2. **Fundo de folha** → escolha a planta (TechDraw, PDF, imagem ou DXF).
3. Selecione um símbolo na biblioteca e clique na folha. **Condutor** liga dois terminais;
   clique com o botão direito ou `Esc` encerra a operação.
4. **Verificar projeto** para conferir a ligação antes de entregar.
5. **Numerar fios** e **Renumerar cabos** organizam a identificação; **Vincular** cria a
   referência cruzada entre a bobina e os contatos auxiliares.
6. **Exportar** gera o PDF, o DXF, o relatório, as listas ou a prancha.

## Compatibilidade com o QElectroTech

Os arquivos gravados pela bancada abrem no QElectroTech sem erro de terminal ou de condutor,
e os símbolos são desenhados. Os pontos que precisei acertar para isso estão documentados no
[CHANGELOG](CHANGELOG.md) — orientação do terminal em número, coleção espelhando as pastas da
biblioteca, a estrutura do projeto e o atributo `ic` dos símbolos.

Duas ressalvas:

- O **fundo de folha** é um recurso da bancada. O QElectroTech ignora o elemento que o guarda,
  então no QElectroTech aparece apenas a parte elétrica.
- Símbolos com `ic="true"` são gravados sem esse atributo, porque o QElectroTech 0.9 falha ao
  abrir o arquivo quando ele está presente.

## Testes

```bash
# testes unitários (Python puro)
python3 -m unittest discover -s tests

# teste de interface (roda offscreen, precisa do FreeCAD)
QT_QPA_PLATFORM=offscreen freecadcmd tests_gui/test_drag_offscreen.py
```

O teste de interface abre um projeto do QElectroTech, insere símbolos, liga condutores,
arrasta, desfaz, aplica carimbo, cria referências cruzadas, numera fios, move folhas e exporta.
O resultado fica em `/tmp/guitest_diag.txt`.

Os testes que dependem de Qt ou do TechDraw são ignorados quando rodam fora do FreeCAD.

## Limitações conhecidas

- Modelos 3D com muitos recortes, usados como fundo pelo TechDraw, projetam todas as arestas e
  o desenho fica carregado; para planta baixa o resultado é limpo, mas para peças complexas a
  imagem ou o PDF rendem melhor.
- A numeração de condutores é própria da bancada; o QElectroTech mostra os números gravados, mas
  não reconhece a fórmula.
- Não há edição da biblioteca instalada do sistema, apenas da coleção do usuário.

## Licença

GPL-2.0-or-later. Veja [LICENSE](LICENSE).
