# -*- coding: utf-8 -*-
"""
EXAMEN DE GRADUACIÓN + MEDIDA DE SUERTE
---------------------------------------
1) Examen: cada bot opera con su skill ACTUAL durante 4 meses que ningún bot vio nunca
   (15-jul-2026 al 13-nov-2026), con $10,000 virtuales. Así se ve si su skill sirve fuera
   del periodo donde la aprendió o si solo "se aprendió el examen de memoria".
2) Suerte: 200 "monos" con skills armadas al azar operan los mismos periodos. Para cada bot se
   calcula a qué % de los monos le gana. Ganarle al 50% = suerte. Ganarle al 90%+ = habilidad probable.

Uso:  python examen.py            -> examina la arena en vivo  (examen.html)
      python examen.py --prueba   -> examina la arena de prueba (prueba_examen.html)
"""
import json, os, random, sys, time
from datetime import datetime
import arena as A

EXAMEN_INI = int(datetime(2026, 7, 15, 0, 0, tzinfo=A.MERIDA).timestamp() * 1000)
EXAMEN_FIN = int(datetime(2026, 11, 13, 23, 0, tzinfo=A.MERIDA).timestamp() * 1000)
CALENTAMIENTO_H = 700          # horas previas para que los indicadores tengan historia
N_MONOS = 200
CACHE_DATOS = os.path.join(A.CARPETA, "examen_datos.json")
CACHE_MONOS = os.path.join(A.CARPETA, "examen_monos.json")

# ---------------------------- DATOS HISTÓRICOS (se bajan una sola vez) ----------------------------
def datos_examen():
    if os.path.exists(CACHE_DATOS):
        with open(CACHE_DATOS, encoding="utf-8") as f: D = json.load(f)
        if set(A.MONEDAS) <= set(D): return D
    ini = EXAMEN_INI - CALENTAMIENTO_H * A.HORA_MS
    series = {s: A.bajar_rango_binance(s, ini, EXAMEN_FIN) for s in A.CRIPTO}
    reloj = sorted(set.intersection(*[set(v[0] for v in series[s]) for s in A.CRIPTO]))
    ini_bolsa = ini - 120 * 24 * A.HORA_MS
    for s in A.MONEDAS:
        if s not in A.CRIPTO:
            series[s] = [v for v in A.bajar_yahoo(s, ini_bolsa, EXAMEN_FIN + 2 * A.HORA_MS) if v[0] <= reloj[-1]]
    D = A.construir_D(series, reloj)
    with open(CACHE_DATOS, "w", encoding="utf-8") as f: json.dump(D, f)
    return D

# ---------------------------- SIMULACIÓN ----------------------------
def simular(tipo, nombre, genoma, D, i0, i1):
    """Corre una skill (o un bot fijo) con $10,000 desde i0 hasta i1. Devuelve la curva de dinero."""
    b = A.bot_nuevo(nombre, tipo, 0, D["t"][i0], genoma)
    curva = []
    for k in range(i0, i1 + 1):
        t = D["t"][k]; precios = A.precios_en(D, k)
        if tipo == "evolutivo": A.paso_evolutivo(b, D, k, t, precios)
        else: A.paso_fijo(b, D, k, t, precios)
        curva.append((t, A.valor(b, precios)))
    return curva, len(b["operaciones"])

def resumen(curva):
    eqs = [A.CAPITAL] + [e for _, e in curva]
    pico, caida = eqs[0], 0.0
    for x in eqs: pico = max(pico, x); caida = max(caida, 1 - x / pico)
    return eqs[-1] / A.CAPITAL - 1, caida

def por_mes(curva):
    """Rendimiento de cada uno de los 4 bloques de ~30 días del examen."""
    n = len(curva); bloques = []
    for j in range(4):
        a, b = j * n // 4, (j + 1) * n // 4 - 1
        inicio = curva[a - 1][1] if a > 0 else A.CAPITAL
        bloques.append(curva[b][1] / inicio - 1)
    return bloques

def monos(D, i0, i1, clave):
    """200 skills al azar en el periodo. Se guardan para no recalcular el examen (que no cambia)."""
    cache = {}
    if os.path.exists(CACHE_MONOS):
        with open(CACHE_MONOS, encoding="utf-8") as f: cache = json.load(f)
    if clave in cache: return cache[clave]
    rets = []
    for m in range(N_MONOS):
        g = A.genoma_aleatorio(random.Random("mono-%d" % m))
        curva, _ = simular("evolutivo", "mono", g, D, i0, i1)
        rets.append(resumen(curva)[0])
    cache[clave] = rets
    if clave.startswith("examen"):        # solo el examen se guarda (el periodo en vivo cambia cada hora)
        with open(CACHE_MONOS, "w", encoding="utf-8") as f: json.dump(cache, f)
    return rets

def percentil(valor, lista):
    return sum(1 for x in lista if x < valor) / len(lista) if lista else None

# ---------------------------- EXAMEN COMPLETO ----------------------------
def examinar(estado, D_vivo, archivo):
    """El examen califica la skill como funcionaría con dinero real: SIN las multas por no operar."""
    A.MULTAS_ACTIVAS = False
    try: return _examinar(estado, D_vivo, archivo)
    finally: A.MULTAS_ACTIVAS = True

def _examinar(estado, D_vivo, archivo):
    t0 = time.time()
    DX = datos_examen()
    i0 = next(k for k, t in enumerate(DX["t"]) if t >= EXAMEN_INI); i1 = len(DX["t"]) - 1
    monos_ex = monos(DX, i0, i1, "examen-%d-%d" % (EXAMEN_INI, EXAMEN_FIN))

    # Periodo en vivo: monos desde el inicio de la arena hasta la última hora procesada
    j0 = next((k for k, t in enumerate(D_vivo["t"]) if t >= estado["inicio"]), None)
    j1 = max((k for k, t in enumerate(D_vivo["t"]) if t <= estado["ultima"]), default=None)
    horas_vivo = (j1 - j0 + 1) if j0 is not None and j1 is not None and j1 >= j0 else 0
    monos_vivo = monos(D_vivo, j0, j1, "vivo") if horas_vivo >= 24 else []

    holder_ex, _ = simular("fijo", "Holder", None, DX, i0, i1)
    holder_ret = resumen(holder_ex)[0]
    spy_ret = resumen(simular("fijo", "Solo S&P", None, DX, i0, i1)[0])[0]
    filas = []
    for n in estado["orden"]:
        b = estado["bots"][n]
        if b["muerto"]: continue
        curva, ops = simular(b["tipo"], n, b["genoma"], DX, i0, i1)
        ret, caida = resumen(curva)
        pct_ex = percentil(ret, monos_ex)
        ret_vivo = (b["curva"][-1][1] + b.get("multas", 0.0) + b.get("comida", 0.0)) / A.CAPITAL - 1 if b["curva"] else 0.0   # sin multas
        pct_vivo = percentil(ret_vivo, monos_vivo) if monos_vivo and b["nacio"] == estado["inicio"] else None
        if b["tipo"] == "evolutivo" and ops < 10: veredicto = "No aprueba"   # casi no operó: no hay nada que evaluar
        elif pct_ex >= 0.90 and ret > max(holder_ret, spy_ret) and caida <= 0.35: veredicto = "Candidato"
        elif pct_ex >= 0.75: veredicto = "Prometedor"
        else: veredicto = "No aprueba"
        filas.append({"nombre": n, "tipo": b["tipo"], "asiento": b["asiento"], "generacion": b["generacion"],
                      "skill": A.describir(b["genoma"]) if b["genoma"] else b["desc"],
                      "ret": ret, "caida": caida, "ops": ops, "meses": por_mes(curva), "pct_ex": pct_ex,
                      "ret_vivo": ret_vivo, "pct_vivo": pct_vivo, "veredicto": veredicto,
                      "curva": [[t, round(e, 2)] for t, e in curva[::6]]})
    filas.sort(key=lambda f: f["pct_ex"], reverse=True)
    datos = {"generado": int(time.time() * 1000), "examen_ini": EXAMEN_INI, "examen_fin": EXAMEN_FIN,
             "holder_ret": holder_ret, "spy_ret": spy_ret, "monos_ex": monos_ex, "monos_vivo": monos_vivo, "horas_vivo": horas_vivo,
             "filas": filas, "prueba": estado.get("prueba", False), "capital": A.CAPITAL,
             "monos_p50": sorted(monos_ex)[len(monos_ex) // 2], "monos_p90": sorted(monos_ex)[int(len(monos_ex) * 0.9)]}
    plantilla = open(os.path.join(A.CARPETA, "plantilla_examen.html"), encoding="utf-8").read()
    with open(os.path.join(A.CARPETA, archivo), "w", encoding="utf-8") as f:
        f.write(plantilla.replace("__DATOS__", json.dumps(datos, ensure_ascii=False)))
    return filas, time.time() - t0

def main():
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    prueba = "--prueba" in sys.argv
    with open(os.path.join(A.CARPETA, "prueba_estado.json" if prueba else "arena_estado.json"), encoding="utf-8") as f:
        estado = json.load(f)
    filas, seg = examinar(estado, A.preparar_datos(), "prueba_examen.html" if prueba else "examen.html")
    print("Examen listo en %.0f s" % seg)
    for f in filas:
        print("  %-14s %-10s examen %+7.2f%%  caída %5.1f%%  le gana al %3.0f%% de los monos" % (
            f["nombre"], f["veredicto"], f["ret"] * 100, f["caida"] * 100, f["pct_ex"] * 100))

if __name__ == "__main__":
    main()
