#!/usr/bin/env bash
# Sube a main los cambios de actuales.json / telegram_resultados.json / sonda.json (si los hay).
git config user.name "CdB bot"
git config user.email "actions@users.noreply.github.com"
for f in actuales.json telegram_resultados.json sonda.json sonda_fuentes.json sonda_investing.html sonda_ff.html; do [ -e "$f" ] && git add -A "$f"; done; true
if git diff --cached --quiet; then
  echo "Sin cambios"
else
  git commit -q -m "Datos reales automáticos"
  git pull -q --rebase origin main || true
  git push -q origin HEAD:main || echo "No se pudo subir; se reintenta en la siguiente vuelta"
fi
