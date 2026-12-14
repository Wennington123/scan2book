#!/usr/bin/env python3
"""Aplica os patches de um capítulo, depois de `clean`/`reparar`.

Um patch é aplicado ao `.md` já limpo e precisa sobreviver a um novo `text`,
por isso é um arquivo versionado e não uma edição no texto.

    python3 scripts/patches.py out/03-cap1.md patches_cap1.py

O módulo de patches define `aplicar(texto) -> texto`. O jeito simples:

    PATCHES = [
        ("Inclu-#* siva", "Inclusiva"),
        ("## 3 Diretrizes, programas e livros didáticos a partir de: tima",
         "## 3 Diretrizes, programas e livros didáticos a partir de uma"),
    ]

    def aplicar(texto):
        for velho, novo in PATCHES:
            texto = texto.replace(velho, novo)
        return texto

Este runner usa `aplicar` se existir; senão, aplica a lista `PATCHES` e avisa
quais trechos não foram encontrados (sinal de que o texto mudou e o patch
envelheceu).
"""
import importlib.util
import os
import re
import sys


def carrega(path):
    spec = importlib.util.spec_from_file_location("patches", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(md_path, patch_path):
    mod = carrega(patch_path)
    texto = open(md_path, encoding="utf-8").read()
    if hasattr(mod, "aplicar"):
        novo = mod.aplicar(texto)
        if novo == texto:
            print("   nenhuma mudança (já aplicado?)")
        open(md_path, "w", encoding="utf-8").write(novo)
        print(f"{md_path}: patches de {os.path.basename(patch_path)} aplicados")
        return
    faltando = []
    for velho, novo in getattr(mod, "PATCHES", []):
        if velho in texto:
            texto = texto.replace(velho, novo)
        elif novo in texto:
            pass  # já aplicado
        else:
            faltando.append(velho)
    open(md_path, "w", encoding="utf-8").write(texto)
    print(f"{md_path}: {len(getattr(mod, 'PATCHES', [])) - len(faltando)} patches ok")
    for velho in faltando:
        print(f"   NÃO ENCONTRADO: {velho[:70]!r}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
