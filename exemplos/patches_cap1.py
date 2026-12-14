# Exemplo de patches de um capítulo — copie para a raiz do projeto como
# patches_cap1.py e rode:  python3 scripts/patches.py out/02-cap1.md patches_cap1.py
#
# Regra de ouro: patch é para o que o OCR vai errar de novo se o capítulo for
# reprocessado. Correção de frase única, que você já conferiu na imagem, pode
# ficar só no .md.

# (trecho exato no .md, substituto)
PATCHES = [
    # título de seção que o OCR quebrou em duas linhas
    ("## 3 Diretrizes, programas e livros didáticos a partir de: tima nova orientação\n"
     "para o Ensino Religioso",
     "## 3 Diretrizes, programas e livros didáticos a partir de uma nova orientação\n"
     "para o Ensino Religioso"),

    # palavra partida pela lombada
    ("Inclu-#* siva", "Inclusiva"),

    # citação que o OCR colou no meio do parágrafo
    ("como Junqueira (2002, p. O Ensino Religioso",
     "como Junqueira (2002, p. 29), que\n\n> O Ensino Religioso"),
]

# Regex, quando o trecho varia (rodam antes dos PATCHES)
REGEX = [
    (r"(e Resolução CEB/CNE)\s*\n", r"\1 n. 4/2010).\n"),
]


def aplicar(texto):
    import re
    for pat, rep in REGEX:
        texto = re.sub(pat, rep, texto)
    for velho, novo in PATCHES:
        if velho in texto:
            texto = texto.replace(velho, novo)
        elif novo not in texto:
            print(f"   NÃO ENCONTRADO: {velho[:60]!r}")
    return texto
