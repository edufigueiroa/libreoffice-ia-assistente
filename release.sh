#!/usr/bin/env bash
# Uso: ./release.sh 1.2.0  -> atualiza VERSION, gera o build, faz commit, cria a tag e envia.
# O GitHub Actions (release.yml) gera o .oxt e publica a Release.
set -euo pipefail
cd "$(dirname "$0")"
V="${1:?informe a versão, ex.: ./release.sh 1.2.0}"
[[ "$V" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "versão inválida: $V"; exit 1; }
git diff --quiet && git diff --cached --quiet || { echo "há alterações não commitadas"; exit 1; }
grep -q "^## $V" CHANGELOG.md || { echo "adicione a seção '## $V' no CHANGELOG.md antes"; exit 1; }
echo "$V" > VERSION
python3 build.py
git add VERSION update.xml src/description.xml
git commit -m "Versão $V"
git tag -a "v$V" -m "Versão $V"
git push origin HEAD "v$V"
echo "Tag v$V enviada. Acompanhe: gh run watch"
