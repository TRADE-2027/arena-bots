# -*- coding: utf-8 -*-
"""
LABORATORIO 2  -  ¿Alguna regla sencilla logra 0.1% diario en promedio (~29% al año)?
--------------------------------------------------------------------------------------
Diferencia con el Laboratorio 1: aquí NO hay búsqueda ni evolución. Las 12 reglas se declararon
antes de correr nada, con parámetros de libro (promedio de 200 días, impulso de 12 meses). Así no hay
nada que "memorizar" del pasado y casi no hay castigo por probar muchas cosas.

Dos partes:
  1. HISTORIA 2005-hoy: cómo le fue a cada regla (evidencia, no prueba: los años 2022-hoy ya se vieron).
  2. EN VIVO desde el 1 de enero de 2027: la prueba de verdad, con datos que todavía no existían.
     GitHub la actualiza una vez al día.

Uso:  python laboratorio2.py            -> genera laboratorio2.html
      python laboratorio2.py --si-toca  -> solo corre si la última versión tiene más de 12 horas
"""
import json, math, os, sys, time
from datetime import datetime, timezone
import laboratorio as L

CARPETA = os.path.dirname(os.path.abspath(__file__))
META_DIA = 0.001                                   # 0.1% por día de bolsa
META_ANUAL = (1 + META_DIA) ** 252 - 1             # ~28.6% al año
VIVO_DESDE = "2027-01-01"
EXTRA = {"IWN": "valor en empresas chicas", "IWD": "valor en empresas grandes", "RSP": "S&P 500 con pesos iguales"}
L.NOMBRES.update(EXTRA)
L.TODOS = sorted(set(L.TODOS + list(EXTRA)))
L.CACHE = os.path.join(CARPETA, "lab2_datos.json")
COSTO2 = 0.0002          # sin comisión (cuenta de Patrick); solo el diferencial de precio de ETFs muy líquidos
SECTORES = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]

def regla(activos, apal=1.0, filtro=0, mira=252, top=1, absoluto=False, refugio="efectivo", cada=5, vol_obj=None):
    return {"activos": activos, "mira": mira, "top": top, "absoluto": absoluto, "filtro": filtro,
            "refugio": refugio, "cada": cada, "apal": apal, "vol_obj": vol_obj}

# Las 12 reglas, declaradas ANTES de ver resultados. "freno" = salirse a efectivo si el S&P cae bajo su promedio de 200 días.
REGLAS = [
    ("S&P 500 comprar y aguantar", "Referencia", "La vara a vencer.", regla(["SPY"], cada=21)),
    ("S&P 500 1.5x con freno", "Apalancamiento con freno", "50% más de exposición; se sale en tendencia bajista.", regla(["SPY"], 1.5, 200)),
    ("S&P 500 2x con freno", "Apalancamiento con freno", "Doble exposición; se sale en tendencia bajista.", regla(["SPY"], 2.0, 200)),
    ("S&P 500 3x con freno", "Apalancamiento con freno", "Triple exposición; se sale en tendencia bajista.", regla(["SPY"], 3.0, 200)),
    ("Nasdaq 100 2x con freno", "Apalancamiento con freno", "Ojo: el Nasdaq se elige sabiendo que fue el ganador.", regla(["QQQ"], 2.0, 200)),
    ("S&P 500 con volatilidad objetivo 20%", "Apalancamiento con freno", "Sube la exposición cuando el mercado está tranquilo (hasta 3x) y la baja cuando está nervioso.", regla(["SPY"], 3.0, 200, vol_obj=0.20)),
    ("Valor en empresas chicas", "Factores", "Empresas chicas y baratas: el factor con más historia académica.", regla(["IWN"], cada=21)),
    ("Valor en empresas grandes 1.5x con freno", "Factores", "Empresas grandes y baratas, con apalancamiento moderado.", regla(["IWD"], 1.5, 200)),
    ("S&P pesos iguales 2x con freno", "Factores", "Las 500 empresas con el mismo peso (más inclinado a chicas y baratas).", regla(["RSP"], 2.0, 200)),
    ("Impulso de sectores 1.5x con freno", "Factores", "Los 3 sectores que más subieron en 12 meses, 1.5x.", regla(SECTORES, 1.5, 200, top=3, cada=21)),
    ("Impulso de sectores 2x con freno", "Factores", "Los 3 sectores que más subieron en 12 meses, 2x.", regla(SECTORES, 2.0, 200, top=3, cada=21)),
    ("Impulso dual 2x", "Combinadas", "El mejor entre S&P y países desarrollados si le gana al efectivo; si no, bonos. 2x.", regla(["SPY", "EFA"], 2.0, absoluto=True, refugio="IEF", cada=21)),
]

def ventanas(r, sp, n):
    """Fracción de ventanas de n años en que la regla: (a) llega a la meta, (b) le gana al S&P."""
    meta = gana = tot = 0; dias = 252 * n
    for k in range(0, len(r) - dias, 21):
        a = L.anual(r[k:k+dias]); tot += 1; meta += a >= META_ANUAL; gana += a > L.anual(sp[k:k+dias])
    return (meta / tot, gana / tot) if tot else (None, None)

def por_anio(r, fechas):
    out = {}
    for x, f in zip(r, fechas): out[f[:4]] = out.get(f[:4], 1.0) * (1 + x)
    return {a: v - 1 for a, v in out.items()}

def recuperacion(r):
    """Días hábiles más largos bajo agua (desde un máximo hasta volver a superarlo)."""
    v, pico, desde, peor = 1.0, 1.0, 0, 0
    for k, x in enumerate(r):
        v *= 1 + x
        if v >= pico: pico, desde = v, k
        else: peor = max(peor, k - desde)
    return peor

def correr():
    t0 = time.time()
    X = L.preparar(L.datos()); F = X["f"]
    idx = lambda fecha: next((k for k, d in enumerate(F) if d >= fecha), None)
    i0, iF = X["i0"], X["iF"]
    spy = L.spy_rets(X, i0, iF); fechas = F[i0:iF+1]
    cortes = [("2005–2016", "2005-01-01", "2017-01-01"), ("2017–2021", "2017-01-01", "2022-01-01"), ("2022–hoy", "2022-01-01", "2100-01-01")]
    filas, srs = [], []
    for nombre, familia, nota, g in REGLAS:
        r, giro = L.simular(g, X, i0, iF, costo=COSTO2)
        m = L.resumen(r, spy); dif = L.ldif(r, spy); srs.append(L.momentos(dif)[0])
        anios = por_anio(r, fechas); anios_spy = por_anio(spy, fechas)
        completos = [a for a in anios if a not in (fechas[0][:4], fechas[-1][:4])]
        sub = []
        for et, a_, b_ in cortes:
            ia = idx(a_) - i0; ib = (idx(b_) or iF + 1) - i0
            sub.append({"periodo": et, "cagr": L.anual(r[ia:ib]), "spy": L.anual(spy[ia:ib])})
        v5m, v5g = ventanas(r, spy, 5)
        curva, v = [], 1.0
        for k, x in enumerate(r):
            v *= 1 + x
            if k % 5 == 0 or k == len(r) - 1: curva.append(round(v * 10000, 1))
        filas.append({"nombre": nombre, "familia": familia, "nota": nota, "desc": L.describir(g), "g": g, "m": m,
            "dia": (1 + m["cagr"]) ** (1 / 252) - 1, "peor_anio": min(anios[a] for a in completos),
            "peor_anio_n": min(completos, key=lambda a: anios[a]),
            "anios_meta": sum(anios[a] >= META_ANUAL for a in completos), "anios_gana": sum(anios[a] > anios_spy[a] for a in completos),
            "n_anios": len(completos), "v5_meta": v5m, "v5_gana": v5g, "bajo_agua": recuperacion(r), "sub": sub, "curva": curva,
            "anios": {a: round(anios[a], 4) for a in completos}, "psr": L.psr(dif)})
    for f, sr in zip(filas, srs): f["dsr"] = L.dsr(L.ldif(L.simular(f["g"], X, i0, iF, costo=COSTO2)[0], spy), srs)[0]
    # ---------- EN VIVO desde 2027 ----------
    iv = idx(VIVO_DESDE); vivo = {"desde": VIVO_DESDE, "dias": 0, "reglas": []}
    if iv is not None and iv <= iF:
        spv = L.spy_rets(X, iv, iF); vivo["dias"] = len(spv); vivo["spy"] = L.anual(spv) if len(spv) > 20 else None
        vivo["spy_total"] = math.prod(1 + x for x in spv) - 1; vivo["ultimo"] = F[iF]
        for nombre, _, _, g in REGLAS:
            r, _ = L.simular(g, X, iv, iF, costo=COSTO2); tot = math.prod(1 + x for x in r) - 1
            vivo["reglas"].append({"nombre": nombre, "total": tot, "dia": (1 + tot) ** (1 / len(r)) - 1, "caida": L.caida_max(r)})
    datos = {"generado": datetime.now(timezone.utc).isoformat(), "ini": fechas[0], "fin": fechas[-1], "meta_dia": META_DIA,
             "meta_anual": META_ANUAL, "reglas": filas, "fechas_curva": [fechas[k] for k in range(0, len(fechas), 5)] + ([fechas[-1]] if (len(fechas) - 1) % 5 else []),
             "vivo": vivo, "segundos": round(time.time() - t0)}
    pl = open(os.path.join(CARPETA, "plantilla_laboratorio2.html"), encoding="utf-8").read()
    with open(os.path.join(CARPETA, "laboratorio2.html"), "w", encoding="utf-8") as f:
        f.write(pl.replace("__DATOS__", json.dumps(datos, ensure_ascii=False)))
    with open(os.path.join(CARPETA, "lab2_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"generado": time.time(), "ultimo_dato": fechas[-1]}, f)
    for x in filas:
        print("%-42s %6.1f%%/año (%.3f%%/día) caída %3.0f%% | ventaja vs S&P %+5.1f%% | Sharpe deflactado %3.0f%% | años en meta %d/%d"
              % (x["nombre"], x["m"]["cagr"]*100, x["dia"]*100, x["m"]["caida"]*100, x["m"]["exceso"]*100, x["dsr"]*100, x["anios_meta"], x["n_anios"]))
    print("Listo en %.0f s" % (time.time() - t0))

if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    if "--si-toca" in sys.argv:
        try:
            if time.time() - json.load(open(os.path.join(CARPETA, "lab2_meta.json")))["generado"] < 12 * 3600:
                print("Laboratorio 2: actualizado hace menos de 12 horas."); sys.exit(0)
        except (OSError, ValueError, KeyError): pass
    correr()
