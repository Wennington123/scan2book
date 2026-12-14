# scan2book

![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-yellow)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

Livro escaneado em página dupla → texto revisável, EPUB e PDF — com qualidade
de leitura, não só "texto que dá para entender".

O repositório é **só a ferramenta e o método**: nenhum livro digitalizado é
distribuído aqui.

---

## Descrição

Scans de livro aberto (duas páginas por folha de PDF, sem camada de texto) são
o pior caso para OCR: a sombra da lombada come as primeiras letras das
palavras, o tesseract intercala as duas colunas e o resultado é um texto que
"parece" certo e está cheio de trocas invisíveis (`daime` → `andaime`).

Este pipeline ataca cada um desses problemas na ordem em que eles aparecem:

- corta a folha na **dobra detectada**, não no meio geométrico;
- **normaliza a iluminação** antes de OCRizar (a mudança que mais reduz erro);
- roda o tesseract **em meia-página**, uma thread por processo;
- reconstrói parágrafo, título e hífen a partir do **TSV com coordenadas**;
- limpa ruído em duas camadas: regras genéricas no código, regras do livro em
  `regras.toml`;
- repara palavras truncadas pela sombra com **frequência de dicionário** — e
  mostra cada troca para você conferir;
- monta EPUB (capa, sumário em dois níveis) e PDF em LaTeX (capa, sumário,
  tabelas) com `pandoc` + `tectonic`.

Feito para quem quer **ler** o livro no Kindle/KOReader sem tropeçar em erro a
cada parágrafo, e para quem precisa do PDF paginado com as referências no
lugar.

## Como funciona

```
PDF escaneado (2 páginas por folha)
      │
      ├─ render ......... pdftoppm 300 dpi, escala de cinza
      │
      ├─ dobra .......... perfil de tinta → coluna da lombada
      │
      ├─ ocr ............ meia-página + normalização de luz + tesseract TSV
      │
      ├─ text ........... parágrafos, títulos, hífens, comentário de página
      │
      ├─ clean .......... ruído de scan + regras.toml do livro
      │
      ├─ reparar ........ palavra truncada → dicionário de frequência
      │
      └─ montar ......... livro.md · EPUB (pandoc) · PDF (tectonic)
```

Exemplo do que muda entre "OCR cru" e o texto depois da normalização de luz:

| Antes | Depois |
|---|---|
| `igiosos` | `religiosos` |
| `ligião` | `religião` |
| `gera!` | `geral` |
| `Infanti!` | `Infantil` |
| `Ensino Relígioso` | `Ensino Religioso` |
| `ReligioSo` | `Religioso` |

## Sumário

- [Descrição](#descrição)
- [Como funciona](#como-funciona)
- [Pré-requisitos](#pré-requisitos)
- [Instalação](#instalação)
- [Uso](#uso)
  - [1. Configurar o livro](#1-configurar-o-livro)
  - [2. Rasterizar](#2-rasterizar)
  - [3. OCR](#3-ocr)
  - [4. Montar o texto](#4-montar-o-texto)
  - [5. Limpar](#5-limpar)
  - [6. Reparar palavras truncadas](#6-reparar-palavras-truncadas)
  - [7. Revisar à mão](#7-revisar-à-mão)
  - [8. Gerar EPUB e PDF](#8-gerar-epub-e-pdf)
- [Resultados](#resultados)
- [Documentação](#documentação)
- [Contribuição](#contribuição)
- [Licença](#licença)

## Pré-requisitos

Testado em Linux com Python 3.14; o código exige **3.11+** (usa `tomllib`).

| Ferramenta | Versão usada | Para quê |
|---|---|---|
| [tesseract](https://github.com/tesseract-ocr/tesseract) + `tesseract-data-por` | 5.5.5 | OCR |
| [poppler](https://poppler.freedesktop.org/) (`pdftoppm`, `pdfunite`, `pdfinfo`) | 26.11 | rasterizar e unir PDF |
| [aspell](https://aspell.net/) + dicionário `pt_BR` | 0.60 | validar palavras e hífens |
| [pandoc](https://pandoc.org/) | 3.11 | EPUB e LaTeX |
| [tectonic](https://tectonic-typesetting.github.io/) | 0.15 | compilar o PDF |
| Python + Pillow, NumPy | 3.13 / 13.0 / 2.5 | imagem |
| [wordfreq](https://github.com/rspeer/wordfreq) | 3.1 | reparo por frequência |
| [epubcheck](https://github.com/w3c/epubcheck) | 5.x | validar o EPUB (opcional) |

Arch Linux:

```bash
sudo pacman -S tesseract tesseract-data-por poppler aspell aspell-pt pandoc \
               python-pillow python-numpy
sudo pacman -S --needed tectonic      # ou: cargo install tectonic
```

Debian/Ubuntu:

```bash
sudo apt install tesseract-ocr tesseract-ocr-por poppler-utils aspell \
                 aspell-pt-br pandoc python3-pil python3-numpy
# tectonic: baixe o binário em https://github.com/tectonic-typesetting/tectonic/releases
```

Confira tudo de uma vez:

```bash
./scan2book.py doctor
```

## Instalação

```bash
git clone https://github.com/Wennington123/scan2book.git
cd scan2book

python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

O `scan2book.py` roda no Python do sistema (Pillow e NumPy bastam). O `wordfreq`
só é usado por `tools/reparar.py`, que deve ser chamado pelo Python do venv:

```bash
venv/bin/python tools/reparar.py out/03-cap2.md
```

## Uso

### 1. Configurar o livro

Crie o projeto onde quiser (o `livro.toml` define o diretório de trabalho):

```bash
mkdir ~/livros/meu-livro && cd ~/livros/meu-livro
python3 ~/scan2book/scan2book.py init
```

Edite `livro.toml`:

```toml
[livro]
titulo  = "Título do Livro"
pdf     = "~/Downloads/Titulo do Livro.pdf"
paginas = 109
dpi     = 300
idioma  = "por"

[layout]
corte_dobra = 18   # px descartados à direita da dobra
dobra       = 0    # 0 = detectar sozinho

[[bloco]]
nome   = "prefacio"
titulo = "Prefácio"
spec   = "4R,6,7,8,9L"
```

O `spec` é o mapa de páginas:

```
4R   → metade direita da página 4 do PDF
9L   → metade esquerda
6    → as duas metades, esquerda e depois direita
```

A ordem dos `[[bloco]]` é a ordem do livro. Um bloco = um capítulo (`#`); os
subtítulos (`##`) vêm da detecção de título do passo `text`. Veja
[`exemplos/livro.toml`](exemplos/livro.toml) para um livro inteiro.

### 2. Rasterizar

```bash
python3 ~/scan2book/scan2book.py render --workers 4
```

109 páginas em ~2 minutos, 300 dpi, escala de cinza. Só precisa rodar uma vez.

### 3. OCR

```bash
python3 ~/scan2book/scan2book.py ocr           # todos os blocos
python3 ~/scan2book/scan2book.py ocr cap1 cap2 # só alguns
```

Cada metade vira um `.tsv`. O que já existe é pulado — pode parar e retomar.
A barra de progresso é reescrita em `progress.txt`, dá para acompanhar de
outro terminal:

```bash
watch -n1 cat progress.txt
```

### 4. Montar o texto

```bash
python3 ~/scan2book/scan2book.py text cap1
# out/03-cap1.md · 3743 palavras · 84 suspeitas
```

Cada capítulo sai como `out/NN-nome.md`, com comentários invisíveis de origem:

```markdown
<!-- PDF 80L · f. 156 -->

Ainda segundo Reis (2016), o Brasil é um país de pluralismo cristão. …
```

No EPUB/PDF o comentário desaparece; no `.md` ele é o seu atalho para voltar à
imagem da página quando desconfiar de uma palavra.

### 5. Limpar

```bash
cp ~/scan2book/exemplos/regras.toml .
python3 ~/scan2book/scan2book.py clean cap1
```

Roda as regras genéricas e as do seu `regras.toml`. O original fica em
`out/03-cap1.md.raw`. A saída lista as formas que o aspell não conhece — é a
sua fila de trabalho.

### 6. Reparar palavras truncadas

```bash
venv/bin/python ~/scan2book/tools/reparar.py out/03-cap1.md --dry
venv/bin/python ~/scan2book/tools/reparar.py out/03-cap1.md
```

Sempre rode com `--dry` primeiro e leia a lista. O reparo acerta muito e erra
pouco — mas erra: no projeto original transformou `santo daime` em
`santo andaime`. O que estiver errado se corrige no `.md`.

### 7. Revisar à mão

Não tem como fugir. Abra a imagem da página (`pages/p-080.png`) ao lado do
`.md` e leia. Nesta etapa entram:

- título de capítulo conferido no **sumário impresso**;
- tabelas transcritas à mão (OCR de tabela com célula vazia é inútil);
- gráfico sem rótulo de dados recortado da página e embutido como figura:

  ```markdown
  ![](fig-cap7-tabela1.png){width=88%}
  ```

- correções que precisam sobreviver a um novo `text`: guarde em um
  `patches_capN.py` com pares `(trecho, substituto)` e aplique com
  `tools/patches.py` — o modelo está em
  [`exemplos/patches_cap1.py`](exemplos/patches_cap1.py).

### 8. Gerar EPUB e PDF

```bash
cp capa.jpg build/                      # opcional, mas a capa é a capa
python3 ~/scan2book/montar.py all
```

Saídas em `build/`:

```
livro.md          markdown único (com os comentários de página)
livro-pdf.md      versão para o LaTeX, sem comentários
<Título>.epub     capa + sumário de 2 níveis
<Título>.pdf      Letter, sumário, tabelas, capa
```

O EPUB passa pelo `epubcheck` automaticamente, se ele estiver instalado.

## Resultados

O caso real que originou o projeto: *O Ensino Religioso na BNCC* (Vozes,
2020), 109 páginas de PDF com duas páginas de livro cada.

| Métrica | Resultado |
|---|---|
| Palavras | 46.683 |
| EPUB | 574 KB · `epubcheck`: 0 erros, 0 advertências |
| PDF | 113 páginas · 900 KB · Letter |
| Tabelas reais (não imagem) | 6 |
| Tempo de OCR | segundos por capítulo |
| Tempo de revisão manual | ~2 h (9 capítulos + prefácio) |

## Documentação

- [`docs/PROCEDIMENTO.md`](docs/PROCEDIMENTO.md) — o método passo a passo, com
  as decisões e o porquê de cada uma.
- [`docs/ARMADILHAS.md`](docs/ARMADILHAS.md) — tabela de sintoma → causa →
  solução, para reconhecer o problema rápido.

## Contribuição

Issues e pull requests são bem-vindos, principalmente:

- suporte a outros idiomas (o mapa `ASPELL` em `tools/limpar.py` e
  `tools/reparar.py` é o ponto de entrada);
- detecção de dobra em livros com margem muito estreita;
- OCR de tabela (hoje é trabalho manual, por decisão de qualidade).

Antes de abrir PR, rode o pipeline em um livro curto e cole no PR a contagem de
palavras e de suspeitas do aspell antes/depois.

**Não envie** páginas escaneadas nem texto integral de obra protegida.

## Licença

[MIT](LICENSE) — use, modifique e redistribua o código. O texto que você
digitalizar continua sendo do autor e da editora: a licença vale para a
ferramenta, não para o resultado.
