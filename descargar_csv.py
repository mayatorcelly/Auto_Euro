#!/usr/bin/env python3
"""Descarga el CSV histórico de Euromillions (formato National Lottery UK) a draw-history.csv."""
import sys
import urllib.request

URL = "https://www.national-lottery.co.uk/results/euromillions/draw-history/csv"
DESTINO = "draw-history.csv"

req = urllib.request.Request(URL, headers={
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0 Safari/537.36",
    "Accept": "text/csv,*/*",
})
try:
    datos = urllib.request.urlopen(req, timeout=60).read()
except Exception as e:
    sys.exit(f"No se pudo descargar el CSV: {e}")

if b"DrawDate" not in datos[:500] or b"Lucky Star 1" not in datos[:500]:
    sys.exit("La descarga no parece el CSV esperado (¿bloqueo o cambio de formato?).")

open(DESTINO, "wb").write(datos)
print(f"CSV descargado: {len(datos)} bytes")
