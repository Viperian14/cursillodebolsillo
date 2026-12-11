#!/usr/bin/env bash
# Sube a main los cambios de actuales.json (si los hay). Solo hace commit cuando ha entrado un dato nuevo
# (o un aviso de Telegram, que se apunta dentro de actuales.json). Con argumentos, sube esos archivos (sonda).
git config user.name "CdB bot"
git config user.email "actions@users.noreply.github.com"
archivos="${*:-actuales.json}"
for f in $archivos; do [ -e "$f" ] && git add -A "$f"; done; true
if git diff --cached --quiet; then
  echo "Sin cambios"
else
  git commit -q -m "Datos reales automáticos"
  git pull -q --rebase origin main || true
  git push -q origin HEAD:main || echo "No se pudo subir; se reintenta en la siguiente vuelta"
fi
