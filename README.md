# scan2book

![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-yellow)
![Skill de agente](https://img.shields.io/badge/formato-agent%20skill-6e56cf)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)

**Skill de agente** que transforma livro escaneado em página dupla (PDF sem
camada de texto) em EPUB e PDF legíveis — com o texto conferido contra as
imagens, não apenas "passado pelo OCR".

Serve para qualquer agente que leia `SKILL.md` (Claude Code, OpenCode, Codex,
Cursor, agentes próprios). O repositório é a ferramenta e o método: nenhum
livro digitalizado é distribuído aqui.

## O que a skill faz

Um scan de livro aberto é o pior caso para OCR: a sombra da lombada come as
primeiras letras, o tesseract intercala as duas colunas e o resultado parece
certo enquanto troca palavras invisivelmente (`daime` → `andaime`). A skill
ataca isso na ordem em que os problemas aparecem:

- corta a folha na **dobra detectada**, não no meio geométrico;
- **normaliza a iluminação** antes do OCR;
- roda o tesseract **em meia-página**, uma thread por processo;
- reconstrói parágrafo, título e hífen a partir do **TSV com coordenadas**;
- limpa ruído em duas camadas: genérica (código) e por livro (`regras.toml`);
- repara palavra truncada por **frequência de dicionário**, mostrando cada
  troca para revisão;
- monta EPUB (capa, sumário em 2 níveis) e PDF em LaTeX (capa, sumário,
  tabelas) com `pandoc` + `tectonic`;
- **verifica** cada capítulo contra a imagem antes de entregar.

```
PDF escaneado (2 páginas por folha)
      │
      ├─ render ......... pdftoppm 300 dpi, escala de cinza
      ├─ dobra .......... perfil de tinta → coluna da lombada
      ├─ ocr ............ meia-página + normalização de luz + TSV
      ├─ text ........... parágrafos, títulos, hífens, marcador de página
      ├─ clean .......... ruído de scan + regras do livro
      ├─ reparar ........ palavra truncada → dicionário de frequência
      ├─ revisão ........ imagem × texto, capítulo por capítulo
      └─ montar ......... livro.md · EPUB (pandoc) · PDF (tectonic)
```

## Instalação

### Claude Code / OpenCode (skill de usuário)

```bash
git clone https://github.com/Wennington123/scan2book.git

# Claude Code
ln -s "$PWD/scan2book" ~/.claude/skills/scan2book

# OpenCode
ln -s "$PWD/scan2book" ~/.config/opencode/skills/scan2book
```

### Skill de projeto

Copie (ou faça um submodule de) o diretório para dentro do projeto, em
`.claude/skills/scan2book/` ou `.opencode/skills/scan2book/`. O agente passa a
enxergar a skill só naquele repositório.

### Outros agentes

O contrato é um arquivo: coloque `SKILL.md` no prompt de sistema ou no
diretório que o seu agente varre. Os `scripts/` são autocontidos e só precisam
de Python — nenhum framework.

Confira as dependências:

```bash
python3 scripts/scan2book.py doctor
```

## Uso

A skill é acionada por pedido em linguagem natural. Exemplos que disparam:

> "OCRiza esse livro escaneado e me dá um EPUB para o Kindle."
>
> "Esse PDF não tem texto, não consigo copiar nada — resolve?"
>
> "Transforma o scan do livro em PDF paginado, com as referências."

O agente então executa o fluxo do [`SKILL.md`](SKILL.md): inventário do PDF,
mapa de páginas, rasterização, OCR, limpeza, reparo, revisão contra as imagens,
montagem e verificação — parando por capítulo para revisão.

### Linha de comando (sem agente)

O fluxo também roda à mão, de dentro do diretório do livro:

```bash
mkdir -p ~/livros/meu-livro && cd ~/livros/meu-livro
python3 ~/scan2book/scripts/scan2book.py init     # cria livro.toml
# edite livro.toml: pdf, paginas, idioma, [[bloco]] com o spec de páginas

python3 ~/scan2book/scripts/scan2book.py render --workers 4
python3 ~/scan2book/scripts/scan2book.py ocr
python3 ~/scan2book/scripts/scan2book.py text
python3 ~/scan2book/scripts/scan2book.py clean
venv/bin/python ~/scan2book/scripts/reparar.py out/03-cap1.md --dry

cp capa.jpg build/
python3 ~/scan2book/scripts/montar.py all
```

O `spec` de cada bloco é o mapa de metades: `4R` = metade direita da página 4
do PDF, `9L` = metade esquerda, `6` = as duas.

## Requisitos

| Ferramenta | Para quê |
|---|---|
| Python 3.11+ (usa `tomllib`) | os scripts |
| tesseract 5 + modelo do idioma | OCR |
| poppler (`pdftoppm`, `pdfunite`, `pdfinfo`) | rasterizar e unir PDF |
| aspell + dicionário do idioma | validar palavra e hífen |
| pandoc 3 | EPUB e LaTeX |
| tectonic | compilar o PDF |
| Pillow, NumPy | imagem |
| wordfreq (venv) | reparo estatístico |
| epubcheck (opcional) | validar o EPUB |

```bash
# Arch
sudo pacman -S tesseract tesseract-data-por poppler aspell aspell-pt pandoc \
               python-pillow python-numpy

# Debian/Ubuntu
sudo apt install tesseract-ocr tesseract-ocr-por poppler-utils aspell \
                 aspell-pt-br pandoc python3-pil python3-numpy

python3 -m venv venv && venv/bin/pip install -r requirements.txt
```

## Estrutura

```
SKILL.md                 instruções que o agente segue (o contrato)
scripts/
  scan2book.py           init · render · ocr · text · clean · status · doctor
  montar.py              book · epub · pdf · all
  limpar.py              regras genéricas de limpeza
  reparar.py             reparo por frequência de dicionário
  patches.py             aplica patches de capítulo
assets/header.tex        ajustes de LaTeX (tabelas, microtipografia)
exemplos/                livro.toml, regras.toml, patches_cap1.py
references/
  procedimento.md        o método completo e o porquê de cada decisão
  armadilhas.md          sintoma → causa → solução (casos reais)
```

## Resultados

Caso real que originou a skill: *O Ensino Religioso na BNCC* (Vozes, 2020),
109 páginas de PDF com duas páginas de livro cada.

| Métrica | Resultado |
|---|---|
| Palavras | 46.683 |
| EPUB | 574 KB · `epubcheck`: 0 erros, 0 advertências |
| PDF | 113 páginas · 900 KB · Letter |
| Tabelas reais (não imagem) | 6 |
| Tempo | ~2 h, dominado pela revisão manual |

## Contribuição

Issues e PRs são bem-vindos. Foco útil: suporte a mais idiomas (o mapa
`ASPELL` em `scripts/limpar.py` e `scripts/reparar.py` é o ponto de entrada),
dobra em livros de margem estreita, e OCR de tabela.

Antes de abrir PR, rode a skill num livro curto e traga a contagem de palavras
e de suspeitas antes/depois. **Não envie** páginas escaneadas nem texto
integral de obra protegida.

## Licença

[MIT](LICENSE) — use, modifique e redistribua. O texto que você digitalizar
continua sendo do autor e da editora: a licença vale para a ferramenta, não
para o resultado.
