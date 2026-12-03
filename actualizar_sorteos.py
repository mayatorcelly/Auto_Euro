#!/usr/bin/env python3
"""
Actualiza un historial de sorteos en .ods con los sorteos de un .csv descargado
(Euromillions o Lotto; el tipo se detecta solo por las columnas del CSV).

Solo usa la librería estándar de Python (3.8 o superior).

Uso:
    python actualizar_sorteos.py                       -> abre ventanas para elegir los archivos
    python actualizar_sorteos.py CSV ODS               -> añade los sorteos que faltan
    python actualizar_sorteos.py CSV ODS --corregir    -> además corrige filas con fecha o
                                                          bolas extra distintas a las del CSV
    python actualizar_sorteos.py CSV ODS --limpiar-duplicados
                                                       -> además elimina filas totalmente repetidas
    python actualizar_sorteos.py CSV ODS --ordenar     -> además ordena todo por fecha (conserva el
                                                          orden de las dos rondas del Lotto)
    python actualizar_sorteos.py CSV ODS --simular     -> solo muestra qué haría, sin guardar

Antes de modificar el ODS se guarda una copia de seguridad (<nombre>.backup.ods).
"""
import argparse
import csv
import re
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------- tipos de sorteo
TIPOS = {
    # nombre: (columnas de bolas principales, columnas extra)
    "Euromillions": (["Ball 1", "Ball 2", "Ball 3", "Ball 4", "Ball 5"],
                     ["Lucky Star 1", "Lucky Star 2"]),
    "Lotto": (["Ball 1", "Ball 2", "Ball 3", "Ball 4", "Ball 5", "Ball 6"],
              ["Bonus Ball"]),
}


def detectar_tipo(cabeceras):
    if "Lucky Star 1" in cabeceras:
        return "Euromillions"
    if "Bonus Ball" in cabeceras and "Ball 6" in cabeceras:
        return "Lotto"
    raise SystemExit("No reconozco el tipo de CSV (no encuentro 'Lucky Star 1' ni 'Bonus Ball').")


# ---------------------------------------------------------------- CSV
def leer_csv(ruta):
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        lector = csv.DictReader(f)
        tipo = detectar_tipo(lector.fieldnames)
        principales, extras = TIPOS[tipo]
        sorteos = []
        for fila in lector:
            if not (fila.get("DrawDate") or "").strip():
                continue
            fecha = datetime.strptime(fila["DrawDate"].strip(), "%d-%b-%Y").strftime("%Y-%m-%d")
            sorteos.append({
                "fecha": fecha,
                "ronda": int(fila.get("Round") or 1),
                "main": tuple(int(fila[c]) for c in principales),
                "extra": tuple(int(fila[c]) for c in extras),
            })
    sorteos.sort(key=lambda s: (s["fecha"], s["ronda"]))
    return tipo, sorteos


# ---------------------------------------------------------------- ODS (XML como texto)
RE_FILA = re.compile(r"<table:table-row\b.*?</table:table-row>", re.S)
RE_CELDA = re.compile(r"<table:table-cell\b[^>]*?(?:/>|>.*?</table:table-cell>)", re.S)
RE_FILA_VACIA = re.compile(
    r'<table:table-row\b[^>]*table:number-rows-repeated="(\d+)"[^>]*>'
    r'<table:table-cell\b[^>]*/></table:table-row>')


def normalizar_fecha(celda):
    m = re.search(r'office:date-value="(\d{4}-\d{2}-\d{2})', celda)
    if m:
        return m.group(1)
    t = re.search(r"<text:p>(.*?)</text:p>", celda, re.S)
    t = t.group(1).strip() if t else ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(t[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def valor_numero(celda):
    m = re.search(r'office:value="([^"]+)"', celda)
    return int(float(m.group(1))) if m else None


def parsear_fila(xml, n_main):
    celdas = RE_CELDA.findall(xml)
    fecha = normalizar_fecha(celdas[0])
    nums = [valor_numero(c) for c in celdas[1:]]
    if fecha is None or any(n is None for n in nums):
        return None
    return {"xml": xml, "fecha": fecha,
            "main": tuple(nums[:n_main]), "extra": tuple(nums[n_main:])}


def construir_fila(plantilla_xml, fecha, numeros):
    """Crea una fila con el mismo estilo y tipo de celda de fecha que la plantilla."""
    estilo = re.search(r'table:style-name="([^"]+)"', plantilla_xml)
    estilo = f' table:style-name="{estilo.group(1)}"' if estilo else ""
    primera = RE_CELDA.findall(plantilla_xml)[0]
    if 'office:value-type="date"' in primera:
        celda_fecha = (f'<table:table-cell office:value-type="date" office:date-value="{fecha}">'
                       f"<text:p>{fecha}</text:p></table:table-cell>")
    else:
        celda_fecha = (f'<table:table-cell office:value-type="string">'
                       f"<text:p>{fecha}</text:p></table:table-cell>")
    celdas = "".join(
        f'<table:table-cell office:value-type="float" office:value="{n}"><text:p>{n}</text:p></table:table-cell>'
        for n in numeros)
    return f"<table:table-row{estilo}>{celda_fecha}{celdas}</table:table-row>"


# ---------------------------------------------------------------- proceso principal
def actualizar(ruta_csv, ruta_ods, corregir=False, limpiar=False, simular=False, ordenar=False):
    tipo, sorteos = leer_csv(ruta_csv)
    n_main = len(TIPOS[tipo][0])
    print(f"Tipo detectado: {tipo} | sorteos en el CSV: {len(sorteos)}")

    with zipfile.ZipFile(ruta_ods) as z:
        contenido = z.read("content.xml").decode("utf-8")

    m_vacia = RE_FILA_VACIA.search(contenido)
    if not m_vacia:
        raise SystemExit("No encuentro el final de los datos en el ODS (estructura inesperada).")
    inicio = contenido.find("<table:table-row")
    bloque = contenido[inicio:m_vacia.start()]
    filas_xml = RE_FILA.findall(bloque)
    if "".join(filas_xml) != bloque:
        raise SystemExit("Estructura del ODS no soportada (filas con contenido inesperado).")

    cabecera, datos_xml = filas_xml[0], filas_xml[1:]
    filas = []
    for x in datos_xml:
        p = parsear_fila(x, n_main)
        if p is None:
            raise SystemExit("Hay una fila del ODS que no puedo interpretar; revísala a mano.")
        filas.append(p)
    plantilla = datos_xml[-1]

    por_main = {}
    for f in filas:
        por_main.setdefault(f["main"], []).append(f)

    nuevos, avisos, corregidos = [], [], 0
    for s in sorteos:
        coincidentes = por_main.get(s["main"])
        if not coincidentes:
            nuevos.append(s)
            continue
        for f in coincidentes:
            if f["fecha"] == s["fecha"] and f["extra"] == s["extra"]:
                continue
            motivo = []
            if f["fecha"] != s["fecha"]:
                motivo.append(f"fecha {f['fecha']} -> {s['fecha']}")
            if f["extra"] != s["extra"]:
                motivo.append(f"extra {list(f['extra'])} -> {list(s['extra'])}")
            if corregir:
                f["fecha"], f["extra"] = s["fecha"], s["extra"]
                f["xml"] = construir_fila(plantilla, s["fecha"], s["main"] + s["extra"])
                corregidos += 1
                avisos.append(f"CORREGIDA fila {s['main']}: " + "; ".join(motivo))
            else:
                avisos.append(f"DIFERENTE (usa --corregir) {s['main']}: " + "; ".join(motivo))

    for s in nuevos:
        filas.append({"xml": construir_fila(plantilla, s["fecha"], s["main"] + s["extra"]),
                      "fecha": s["fecha"], "main": s["main"], "extra": s["extra"]})

    eliminadas = 0
    if limpiar:
        vistos, unicas = set(), []
        for f in filas:
            clave = (f["fecha"], f["main"], f["extra"])
            if clave in vistos:
                eliminadas += 1
                continue
            vistos.add(clave)
            unicas.append(f)
        filas = unicas

    reordenadas = 0
    if ordenar:
        antes = [f["xml"] for f in filas]
        filas.sort(key=lambda f: f["fecha"])  # orden estable: respeta ronda 1 / ronda 2
        reordenadas = sum(1 for a, b in zip(antes, (f["xml"] for f in filas)) if a != b)

    # ---- informe
    print(f"\nSorteos nuevos añadidos : {len(nuevos)}")
    for s in nuevos:
        r = f" (ronda {s['ronda']})" if tipo == "Lotto" else ""
        print(f"   {s['fecha']}{r}: {list(s['main'])} + {list(s['extra'])}")
    print(f"Filas corregidas        : {corregidos}")
    print(f"Filas duplicadas quitadas: {eliminadas}")
    if ordenar:
        print(f"Filas movidas al ordenar : {reordenadas}")
    for a in avisos:
        print("  *", a)
    if not limpiar:
        claves = [(f["fecha"], f["main"], f["extra"]) for f in filas]
        dup = len(claves) - len(set(claves))
        if dup:
            print(f"AVISO: el ODS contiene {dup} filas totalmente repetidas (usa --limpiar-duplicados).")

    if simular:
        print("\nModo simulación: no se ha guardado nada.")
        return
    if not nuevos and not corregidos and not eliminadas and not reordenadas:
        print("\nNo hay nada que cambiar; el ODS no se ha modificado.")
        return

    # ---- guardar
    total_vacias = int(m_vacia.group(1))
    delta = len(filas) - len(datos_xml)
    nuevo_total = total_vacias - delta
    if nuevo_total < 0:
        raise SystemExit("La hoja no tiene filas libres suficientes.")
    fila_vacia = m_vacia.group(0).replace(
        f'table:number-rows-repeated="{total_vacias}"', f'table:number-rows-repeated="{nuevo_total}"')
    if nuevo_total == 0:
        fila_vacia = ""
    nuevo_contenido = (contenido[:inicio] + cabecera + "".join(f["xml"] for f in filas)
                       + fila_vacia + contenido[m_vacia.end():])

    ruta_ods = Path(ruta_ods)
    copia = ruta_ods.with_name(ruta_ods.stem + ".backup.ods")
    shutil.copy2(ruta_ods, copia)
    temporal = ruta_ods.with_name(ruta_ods.stem + ".tmp.ods")
    with zipfile.ZipFile(copia) as zin, zipfile.ZipFile(temporal, "w") as zout:
        for info in zin.infolist():
            datos = zin.read(info.filename)
            if info.filename == "content.xml":
                datos = nuevo_contenido.encode("utf-8")
            zout.writestr(info, datos, compress_type=info.compress_type)
    temporal.replace(ruta_ods)
    print(f"\nGuardado: {ruta_ods}\nCopia de seguridad: {copia}")


def elegir_archivos():
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox
    except ImportError:
        raise SystemExit("Indica las rutas: python actualizar_sorteos.py CSV ODS")
    root = tk.Tk()
    root.withdraw()
    csv_ = filedialog.askopenfilename(title="1/2 - Elige el CSV descargado",
                                      filetypes=[("CSV", "*.csv")])
    if not csv_:
        raise SystemExit("Cancelado.")
    ods = filedialog.askopenfilename(title="2/2 - Elige el ODS a actualizar",
                                     filetypes=[("OpenDocument", "*.ods")])
    if not ods:
        raise SystemExit("Cancelado.")
    corregir = messagebox.askyesno("Corregir", "¿Corregir también filas con fecha o bolas extra distintas a las del CSV?")
    limpiar = messagebox.askyesno("Duplicados", "¿Eliminar filas totalmente repetidas?")
    ordenar = messagebox.askyesno("Ordenar", "¿Ordenar todas las filas por fecha?")
    return csv_, ods, corregir, limpiar, ordenar


def main():
    ap = argparse.ArgumentParser(description="Añade al ODS los sorteos nuevos de un CSV.")
    ap.add_argument("csv", nargs="?")
    ap.add_argument("ods", nargs="?")
    ap.add_argument("--corregir", action="store_true")
    ap.add_argument("--limpiar-duplicados", action="store_true")
    ap.add_argument("--ordenar", action="store_true")
    ap.add_argument("--simular", action="store_true")
    a = ap.parse_args()
    if a.csv and a.ods:
        actualizar(a.csv, a.ods, a.corregir, a.limpiar_duplicados, a.simular, a.ordenar)
    elif not a.csv and not a.ods:
        csv_, ods, corregir, limpiar, ordenar = elegir_archivos()
        actualizar(csv_, ods, corregir, limpiar, False, ordenar)
        if sys.platform.startswith("win"):
            input("\nPulsa Intro para cerrar...")
    else:
        ap.error("indica los dos archivos (CSV y ODS) o ninguno")


if __name__ == "__main__":
    main()
