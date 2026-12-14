#!/usr/bin/env python3
"""Monta o livro acabado: markdown único, EPUB e PDF.

    scripts/montar.py book            # build/livro.md e build/livro-pdf.md
    scripts/montar.py epub            # build/<título>.epub (capa + sumário)
    scripts/montar.py pdf             # build/<título>.pdf (LaTeX via tectonic)
    scripts/montar.py all             # tudo, mais epubcheck se existir

O EPUB usa o pandoc direto. O PDF passa pelo pandoc + tectonic (XeTeX): o
LaTeX precisa que as imagens tenham **caminho absoluto** (o tectonic compila
num diretório temporário) e a página de capa é montada à parte, como PDF, e
unida com pdfunite. Isso evita a briga de `\\includegraphics` com
`keepaspectratio` em página cheia.
"""
import os
import re
import shutil
import subprocess
import sys
import tomllib

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(RAIZ, "assets")

LANG = {
    "por": ("pt-BR", "portuguese"),
    "eng": ("en-US", "english"),
    "spa": ("es-ES", "spanish"),
    "fra": ("fr-FR", "french"),
    "deu": ("de-DE", "ngerman"),
    "ita": ("it-IT", "italian"),
}


class Projeto:
    def __init__(self, cfg_path="livro.toml"):
        self.cfg_path = os.path.abspath(cfg_path)
        with open(self.cfg_path, "rb") as f:
            self.cfg = tomllib.load(f)
        self.raiz = os.path.dirname(self.cfg_path)
        self.livro = self.cfg["livro"]
        self.blocos = self.cfg.get("bloco", [])
        self.dir_out = os.path.join(self.raiz, "out")
        self.dir_build = os.path.join(self.raiz, "build")
        os.makedirs(self.dir_build, exist_ok=True)
        self.titulo = self.livro.get("titulo", "livro")
        self.slug = re.sub(r"[^\w\- ]", "", self.titulo).strip()
        self.idioma = self.livro.get("idioma", "por")

    def capitulos(self):
        partes = []
        for i, b in enumerate(self.blocos, 1):
            path = os.path.join(self.dir_out, f"{i:02d}-{b['nome']}.md")
            if not os.path.exists(path):
                print(f"AVISO: falta {path}")
                continue
            texto = open(path, encoding="utf-8").read().strip()
            partes.append(texto)
        return partes


def _normaliza_md(texto):
    """Pandoc é chato com cabeçalho sem linha em branco antes/depois."""
    texto = texto.replace("<br>", "<br/>")
    texto = re.sub(r"(?m)^([^\n#][^\n]*)\n(#{1,4} )", r"\1\n\n\2", texto)
    texto = re.sub(r"(?m)^(#{1,4} [^\n]+)\n(?=[^\n#])", r"\1\n\n", texto)
    return texto


def _imagens_latex(texto, base):
    """Markdown de imagem → LaTeX cru, com caminho absoluto, sem flutuar."""
    def repl(m):
        alt, alvo, attrs = m.group(1), m.group(2), m.group(3) or ""
        if re.match(r"^https?://", alvo):
            return m.group(0)
        caminho = alvo if os.path.isabs(alvo) else os.path.abspath(os.path.join(base, alvo))
        w = re.search(r"width\s*=\s*([\d.]+)\s*%", attrs)
        frac = f"{float(w.group(1)) / 100:.2f}" if w else "0.9"
        return (f"\\begin{{center}}\\includegraphics[width={frac}\\textwidth]"
                f"{{{caminho}}}\\end{{center}}")
    return re.sub(r"(?m)^!\[([^\]]*)\]\(([^)]+)\)(\{[^}]*\})?$", repl, texto)


def book(proj):
    partes = proj.capitulos()
    if not partes:
        raise SystemExit("nenhum capítulo em out/ — rode 'text' primeiro")
    livro = _normaliza_md("\n\n".join(partes) + "\n")
    md = os.path.join(proj.dir_build, "livro.md")
    open(md, "w", encoding="utf-8").write(livro)

    # versão do PDF: sem os comentários de página, imagens em LaTeX
    pdf = re.sub(r"<!--.*?-->", "", livro)
    pdf = re.sub(r"\n{3,}", "\n\n", pdf)
    pdf = _imagens_latex(pdf, proj.dir_build)
    open(os.path.join(proj.dir_build, "livro-pdf.md"), "w", encoding="utf-8").write(pdf)
    palavras = len(re.findall(r"[A-Za-zÀ-ÿ]{2,}", livro))
    print(f"book: {md} · {palavras} palavras · {len(partes)} capítulos")
    return md


def _pandoc_cmd(proj):
    lang, babel = LANG.get(proj.idioma, ("pt-BR", "portuguese"))
    return ["pandoc",
            "--metadata", f"title={proj.titulo}",
            "--metadata", f"subtitle={proj.livro.get('subtitulo', '')}",
            "--metadata", f"author={proj.livro.get('autores', '')}",
            "--metadata", f"lang={lang}",
            "-V", f"lang={lang}", "-V", f"babel-lang={babel}"]


def epub(proj):
    book(proj)
    md = os.path.join(proj.dir_build, "livro.md")
    saida = os.path.join(proj.dir_build, f"{proj.slug}.epub")
    capa = os.path.join(proj.dir_build, "capa.jpg")
    cmd = _pandoc_cmd(proj) + [
        md, "-o", saida, "--toc", "--toc-depth=2", "--split-level=1",
        "--metadata", f"publisher={proj.livro.get('editora', '')}",
        "--metadata", f"date={proj.livro.get('ano', '')}"]
    if os.path.exists(capa):
        cmd += ["--epub-cover-image", capa]
    print("epub: " + " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=proj.dir_build)
    if shutil.which("epubcheck"):
        r = subprocess.run(["epubcheck", saida], capture_output=True, text=True)
        resumo = [l for l in (r.stdout + r.stderr).splitlines()
                  if "Mensagens" in l or "Messages" in l or "erro" in l.lower()]
        print("epubcheck: " + (" · ".join(resumo[-2:]) if resumo else f"código {r.returncode}"))
    print(f"epub: {saida} ({os.path.getsize(saida) // 1024} KB)")


def _capa_pdf(proj, largura=1700, altura=2200):
    """Página de capa em PDF: imagem centralizada numa folha Letter."""
    from PIL import Image
    origem = os.path.join(proj.dir_build, "capa.jpg")
    if not os.path.exists(origem):
        return None
    folha = Image.new("RGB", (largura, altura), "white")
    img = Image.open(origem).convert("RGB")
    img.thumbnail((largura, altura))
    folha.paste(img, ((largura - img.size[0]) // 2, (altura - img.size[1]) // 2))
    saida = os.path.join(proj.dir_build, "capa-pagina.pdf")
    folha.save(saida, "PDF", resolution=200)
    return saida


def pdf(proj):
    book(proj)
    md = os.path.join(proj.dir_build, "livro-pdf.md")
    corpo = os.path.join(proj.dir_build, "corpo.pdf")
    final = os.path.join(proj.dir_build, f"{proj.slug}.pdf")
    header = os.path.join(TEMPLATES, "header.tex")
    papel = proj.cfg.get("layout", {}).get("papel", "letter")
    cmd = _pandoc_cmd(proj) + [
        md, "-o", corpo, "--pdf-engine=tectonic", "--toc", "--toc-depth=2",
        "--top-level-division=chapter",
        "-V", "documentclass=book", "-V", "mainfont=Liberation Serif",
        "-V", "fontsize=11pt", "-V", "geometry:margin=2.5cm",
        "-V", f"geometry:paper={papel}paper",
        "--include-in-header", header]
    print("pdf: pandoc + tectonic …")
    subprocess.run(cmd, check=True, cwd=proj.dir_build)

    capa = _capa_pdf(proj)
    if capa:
        subprocess.run(["pdfunite", capa, corpo, final], check=True)
    else:
        shutil.copy(corpo, final)
    print(f"pdf: {final} ({os.path.getsize(final) // 1024} KB)")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    proj = Projeto("livro.toml")
    if cmd == "book":
        book(proj)
    elif cmd == "epub":
        epub(proj)
    elif cmd == "pdf":
        pdf(proj)
    elif cmd == "all":
        epub(proj)
        pdf(proj)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
