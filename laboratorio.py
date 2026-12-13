# -*- coding: utf-8 -*-
"""
LABORATORIO SERIO  -  ¿Existe una estrategia que le gane al S&P 500 a largo plazo?
--------------------------------------------------------------------------------
Dinero simulado, precios reales diarios (Yahoo Finance, con dividendos) desde 2005.

Protocolo (para no engañarnos):
  1. ENTRENAMIENTO 2005-2016: una búsqueda evolutiva prueba miles de estrategias. Solo ve estos años.
  2. VALIDACIÓN 2017-2021: los 30 mejores del entrenamiento se miden aquí; se eligen finalistas y el CAMPEÓN.
  3. PRUEBAS DE ROBUSTEZ sobre 2005-2021: comisiones al doble, ejecutar un día tarde, parámetros vecinos,
     ventanas de 3 años, subperiodos y quitarle su activo favorito.
  4. SHARPE DEFLACTADO: castiga haber probado miles de estrategias (Bailey y López de Prado, 2014).
  5. EXAMEN FINAL 2022-hoy: SOLO después de declarar al campeón. Se usa una sola vez y no se vuelve a ajustar nada.

Uso:  python laboratorio.py      -> genera laboratorio.html
"""
import copy, json, math, os, random, statistics, sys, time
from datetime import datetime, timezone, timedelta
import arena as A

CARPETA = os.path.dirname(os.path.abspath(__file__))
RIESGO = ["SPY", "QQQ", "IWM", "DIA", "EFA", "EEM", "EWW", "XLE", "XLF", "XLK", "XLV", "XLU", "XLP", "XLY", "XLI", "XLB", "VNQ", "GLD"]
REFUGIOS = ["efectivo", "SHY", "IEF", "TLT", "GLD"]
TODOS = sorted(set(RIESGO + [r for r in REFUGIOS if r != "efectivo"]))
NOMBRES = {"SPY": "S&P 500", "QQQ": "Nasdaq 100", "IWM": "empresas chicas EE.UU.", "DIA": "Dow Jones", "EFA": "países desarrollados",
           "EEM": "mercados emergentes", "EWW": "México", "XLE": "energía", "XLF": "bancos", "XLK": "tecnología", "XLV": "salud",
           "XLU": "servicios públicos", "XLP": "consumo básico", "XLY": "consumo discrecional", "XLI": "industria", "XLB": "materiales",
           "VNQ": "bienes raíces", "GLD": "oro", "SHY": "bonos cortos", "IEF": "bonos 7-10 años", "TLT": "bonos largos", "efectivo": "efectivo (cetes de EE.UU.)"}
INI, TRAIN_FIN, VALID_FIN = "2005-01-03", "2016-12-30", "2021-12-31"
COSTO = 0.0010            # comisión + deslizamiento por cada peso que se mueve
PRESTAMO = 0.010          # el apalancamiento paga la tasa de cetes + 1% anual
CACHE = os.path.join(CARPETA, "lab_datos.json")
SEMILLA = 2027

# ============================ DATOS ============================
def bajar(sym, p1, p2):
    url = "%s%s?interval=1d&period1=%d&period2=%d&events=div%%7Csplit" % (A.YAHOO, sym.replace("^", "%5E"), p1, p2)
    r = A._get(url)["chart"]["result"][0]
    adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or r["indicators"]["quote"][0]["close"]
    ny = timezone(timedelta(hours=-5))
    return {datetime.fromtimestamp(t, ny).strftime("%Y-%m-%d"): v for t, v in zip(r["timestamp"], adj) if v is not None}

def datos():
    if os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as f: return json.load(f)
    p1 = int(datetime(2004, 1, 1, tzinfo=timezone.utc).timestamp()); p2 = int(time.time())
    crudo = {s: bajar(s, p1, p2) for s in TODOS + ["^IRX"]}
    fechas = sorted(crudo["SPY"])
    P = {}
    for s in TODOS:
        serie, ult = [], None
        for d in fechas:
            ult = crudo[s].get(d, ult); serie.append(ult)
        P[s] = serie
    tasa, ult = [], 4.0
    for d in fechas:
        ult = crudo["^IRX"].get(d, ult); tasa.append(ult)
    D = {"fechas": fechas, "P": P, "efectivo": [x / 100 / 252 for x in tasa]}
    with open(CACHE, "w", encoding="utf-8") as f: json.dump(D, f)
    return D

def preparar(D):
    """Rendimientos diarios, promedios y volatilidades precalculados (para que la búsqueda sea rápida)."""
    f, P = D["fechas"], D["P"]; n = len(f)
    R = {s: [0.0] + [(P[s][k] / P[s][k-1] - 1) if P[s][k] and P[s][k-1] else 0.0 for k in range(1, n)] for s in TODOS}
    acum = [0.0]
    for x in P["SPY"]: acum.append(acum[-1] + x)
    vol = {}
    for s in TODOS:                                   # volatilidad anual de 60 días, con sumas acumuladas
        a1, a2 = [0.0], [0.0]
        for x in R[s]: a1.append(a1[-1] + x); a2.append(a2[-1] + x * x)
        v = [None] * n
        for k in range(61, n):
            m = (a1[k+1] - a1[k-59]) / 60; q = (a2[k+1] - a2[k-59]) / 60
            v[k] = math.sqrt(max(q - m * m, 1e-12) * 252)
        vol[s] = v
    caja = [0.0]
    for x in D["efectivo"]: caja.append(caja[-1] + x)
    idx = lambda fecha: next(k for k, d in enumerate(f) if d >= fecha)
    return {"f": f, "P": P, "R": R, "c": D["efectivo"], "acumSPY": acum, "vol": vol, "caja": caja,
            "i0": idx(INI), "iT": idx(TRAIN_FIN), "iV": idx(VALID_FIN), "iF": n - 1}

def sma_spy(X, d, n):
    return (X["acumSPY"][d+1] - X["acumSPY"][d+1-n]) / n if d + 1 - n >= 0 else None

# ============================ ESTRATEGIA (su ADN) ============================
# activos: con qué puede invertir | mira: días hacia atrás para medir el impulso | top: cuántos tiene a la vez
# absoluto: solo compra si su impulso le gana al efectivo | filtro: si el S&P está bajo su promedio de N días, se refugia
# refugio: dónde se esconde | cada: cada cuántos días revisa | apal: apalancamiento (1x a 2x) | vol_obj: volatilidad objetivo
RANGOS = {"mira": (21, 252), "top": (1, 4), "filtro": (50, 250), "cada": [5, 10, 21, 63], "apal": (1.0, 2.0), "vol_obj": (0.08, 0.35)}

def describir(g):
    act = g["activos"]
    t = ("%s" % ", ".join(NOMBRES[a] for a in act)) if len(act) <= 4 else "%d ETFs (%s…)" % (len(act), ", ".join(act[:4]))
    txt = "Invierte en %s %s" % ("el mejor de" if g["top"] == 1 and len(act) > 1 else ("los %d mejores de" % g["top"] if len(act) > 1 else ""), t)
    if len(act) > 1: txt += " según su subida de los últimos %d días" % g["mira"]
    if g["absoluto"]: txt += "; solo si le gana al efectivo"
    if g["filtro"]: txt += "; si el S&P 500 cae bajo su promedio de %d días se refugia en %s" % (g["filtro"], NOMBRES[g["refugio"]])
    else: txt += "; lo que no invierte va a %s" % NOMBRES[g["refugio"]]
    if g["apal"] > 1.01: txt += "; apalancado %.2fx" % g["apal"]
    if g["vol_obj"]: txt += "; ajusta el tamaño para una volatilidad de %.0f%%" % (g["vol_obj"] * 100)
    txt += "; revisa cada %d días hábiles" % g["cada"]
    return txt.replace("  ", " ")

def aleatorio(rng):
    k = rng.choice([1, 1, 2, 3, 4, 6, 8, 12, 18])
    return arreglar({"activos": rng.sample(RIESGO, k), "mira": rng.randint(*RANGOS["mira"]), "top": rng.randint(*RANGOS["top"]),
                     "absoluto": rng.random() < .5, "filtro": rng.choice([0, rng.randint(*RANGOS["filtro"])]),
                     "refugio": rng.choice(REFUGIOS), "cada": rng.choice(RANGOS["cada"]),
                     "apal": round(rng.choice([1.0, 1.0, rng.uniform(*RANGOS["apal"])]), 2),
                     "vol_obj": rng.choice([None, round(rng.uniform(*RANGOS["vol_obj"]), 3)])})

def arreglar(g):
    g["activos"] = sorted(set(g["activos"])) or ["SPY"]
    g["top"] = max(1, min(g["top"], len(g["activos"])))
    g["mira"] = max(RANGOS["mira"][0], min(RANGOS["mira"][1], int(g["mira"])))
    if g["filtro"]: g["filtro"] = max(RANGOS["filtro"][0], min(RANGOS["filtro"][1], int(g["filtro"])))
    g["apal"] = round(max(1.0, min(2.0, g["apal"])), 2)
    return g

def mutar(g, rng):
    g = copy.deepcopy(g); r = rng.random()
    if r < .2:
        s = rng.choice(RIESGO); g["activos"] = [a for a in g["activos"] if a != s] if s in g["activos"] else g["activos"] + [s]
    elif r < .35: g["mira"] = int(g["mira"] * rng.uniform(.7, 1.4))
    elif r < .45: g["top"] += rng.choice([-1, 1])
    elif r < .55: g["absoluto"] = not g["absoluto"]
    elif r < .67: g["filtro"] = 0 if g["filtro"] and rng.random() < .3 else int((g["filtro"] or 200) * rng.uniform(.7, 1.3))
    elif r < .75: g["refugio"] = rng.choice(REFUGIOS)
    elif r < .82: g["cada"] = rng.choice(RANGOS["cada"])
    elif r < .92: g["apal"] = g["apal"] + rng.uniform(-.3, .3)
    else: g["vol_obj"] = None if g["vol_obj"] and rng.random() < .3 else round(rng.uniform(*RANGOS["vol_obj"]), 3)
    return arreglar(g)

def cruzar(a, b, rng):
    return arreglar({k: copy.deepcopy(a[k] if rng.random() < .5 else b[k]) for k in a})

CLASICAS = {
    "Faber: S&P con promedio de 10 meses": {"activos": ["SPY"], "mira": 21, "top": 1, "absoluto": False, "filtro": 210, "refugio": "efectivo", "cada": 21, "apal": 1.0, "vol_obj": None},
    "Momentum dual (Antonacci)": {"activos": ["SPY", "EFA"], "mira": 252, "top": 1, "absoluto": True, "filtro": 0, "refugio": "IEF", "cada": 21, "apal": 1.0, "vol_obj": None},
    "Rotación de sectores (top 3, 6 meses)": {"activos": ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"], "mira": 126, "top": 3, "absoluto": True, "filtro": 200, "refugio": "efectivo", "cada": 21, "apal": 1.0, "vol_obj": None},
    "S&P 2x con promedio de 200 días": {"activos": ["SPY"], "mira": 21, "top": 1, "absoluto": False, "filtro": 200, "refugio": "efectivo", "cada": 5, "apal": 2.0, "vol_obj": None},
    "Nasdaq comprar y aguantar (ojo: elegido viendo el pasado)": {"activos": ["QQQ"], "mira": 21, "top": 1, "absoluto": False, "filtro": 0, "refugio": "efectivo", "cada": 63, "apal": 1.0, "vol_obj": None},
}

# ============================ SIMULADOR ============================
def simular(g, X, a, b, costo=COSTO, retraso=0, quitar=None):
    """Rendimientos diarios de la estrategia del día a al b. Decide al cierre y opera al día siguiente (+retraso)."""
    P, R, c, vol = X["P"], X["R"], X["c"], X["vol"]
    activos = [s for s in g["activos"] if s != quitar] or ["SPY"]
    w, pend, out, mov = {}, None, [], 0.0
    for d in range(a, b + 1):
        cargo = 0.0
        if pend and d >= pend[0]:
            nuevo = pend[1]; giro = sum(abs(nuevo.get(s, 0) - w.get(s, 0)) for s in set(nuevo) | set(w))
            cargo = giro * costo; mov += giro; w = nuevo; pend = None
        tot = sum(w.values())
        r = sum(x * R[s][d] for s, x in w.items()) + (1 - tot) * (c[d] if tot <= 1 else c[d] + PRESTAMO / 252) - cargo
        out.append(r)
        if (d - a) % g["cada"] == 0:
            pend = (d + 1 + retraso, decidir(g, X, d, activos))
    return out, mov

def decidir(g, X, d, activos):
    P, c = X["P"], X["c"]; m = g["mira"]
    if d - m < 0: return {}
    puntos = {s: P[s][d] / P[s][d-m] - 1 for s in activos if P[s][d] and P[s][d-m]}
    sel = sorted(puntos, key=puntos.get, reverse=True)[:g["top"]]
    if g["absoluto"]:
        caja = X["caja"][d+1] - X["caja"][d+1-m]
        sel = [s for s in sel if puntos[s] > caja]
    if g["filtro"]:
        prom = sma_spy(X, d, g["filtro"])
        if prom is None or P["SPY"][d] < prom: sel = []
    f = g["apal"]
    if g["vol_obj"] and sel:
        vs = [X["vol"][s][d] for s in sel if X["vol"][s][d]]
        if vs: f = min(g["apal"], g["vol_obj"] / (sum(vs) / len(vs)))
    w = {s: f / g["top"] for s in sel}
    libre = (g["top"] - len(sel)) / g["top"]
    ref = g["refugio"]
    if libre > 0 and ref != "efectivo" and P[ref][d]: w[ref] = w.get(ref, 0) + libre
    return w

# ============================ MÉTRICAS ============================
def anual(rets):
    v = 1.0
    for r in rets: v *= 1 + r
    return v ** (252 / max(len(rets), 1)) - 1

def caida_max(rets):
    v, pico, cm = 1.0, 1.0, 0.0
    for r in rets: v *= 1 + r; pico = max(pico, v); cm = max(cm, 1 - v / pico)
    return cm

def resumen(rets, spy):
    dif = [x - y for x, y in zip(rets, spy)]
    sd = statistics.pstdev(dif) or 1e-9
    return {"cagr": anual(rets), "cagr_spy": anual(spy), "exceso": (1 + anual(rets)) / (1 + anual(spy)) - 1,
            "ir": statistics.fmean(dif) / sd * math.sqrt(252), "caida": caida_max(rets), "caida_spy": caida_max(spy),
            "vol": statistics.pstdev(rets) * math.sqrt(252)}

def nota(m):
    """Lo que busca la evolución: ganarle al S&P en rendimiento anual, sin caídas peores a 55%."""
    return m["exceso"] - max(0, m["caida"] - .55) * 2

def spy_rets(X, a, b): return X["R"]["SPY"][a:b+1]

# ============================ ESTADÍSTICA CONTRA LA SUERTE ============================
def _phi(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def _phi_inv(p):
    lo, hi = -10.0, 10.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if _phi(mid) < p: lo = mid
        else: hi = mid
    return (lo + hi) / 2

def momentos(x):
    m = statistics.fmean(x); sd = statistics.pstdev(x) or 1e-12
    sk = statistics.fmean([((v - m) / sd) ** 3 for v in x]); ku = statistics.fmean([((v - m) / sd) ** 4 for v in x])
    return m / sd, sk, ku

def psr(dif, sr0=0.0):
    """Probabilidad de que la ventaja real (contra el S&P) sea mayor que sr0 (Sharpe probabilístico)."""
    sr, sk, ku = momentos(dif); T = len(dif)
    den = math.sqrt(max(1 - sk * sr + (ku - 1) / 4 * sr * sr, 1e-9))
    return _phi((sr - sr0) * math.sqrt(T - 1) / den)

def dsr(dif, srs_pruebas):
    """Sharpe deflactado: la vara sube según cuántas estrategias se probaron (y qué tan distintas fueron)."""
    N = len(srs_pruebas); V = statistics.pvariance(srs_pruebas); gam = 0.5772156649
    sr0 = math.sqrt(V) * ((1 - gam) * _phi_inv(1 - 1 / N) + gam * _phi_inv(1 - 1 / (N * math.e)))
    return psr(dif, sr0), sr0

# ============================ EL EXPERIMENTO ============================
def clave(g): return json.dumps(g, sort_keys=True)
def ldif(a, b): return [math.log1p(x) - math.log1p(y) for x, y in zip(a, b)]   # diferencia en crecimiento compuesto
def exceso(r, sp): return (1 + anual(r)) / (1 + anual(sp)) - 1

RONDAS = [
    {"id": 1, "nombre": "Ronda 1: la que más le gana al S&P en todo el entrenamiento", "campo": "nota", "examen_limpio": True},
    {"id": 2, "nombre": "Ronda 2: la que le gana al S&P en cada subperiodo (2005-08, 2009-12, 2013-16)", "campo": "nota_c", "examen_limpio": False},
]

def correr():
    t0 = time.time(); rng = random.Random(SEMILLA)
    X = preparar(datos()); F = X["f"]
    idx = lambda fecha: next(k for k, d in enumerate(F) if d >= fecha)
    i0, iT, iV, iF = X["i0"], X["iT"], X["iV"], X["iF"]
    spyT, spyV, spyTV, spyF = spy_rets(X, i0, iT), spy_rets(X, iT+1, iV), spy_rets(X, i0, iV), spy_rets(X, iV+1, iF)
    subT = [idx("2009-01-01") - i0, idx("2013-01-01") - i0]
    print("Datos: %s a %s (%d días). Entrenamiento hasta %s, validación hasta %s." % (F[0], F[-1], len(F), F[iT], F[iV]))

    vistos = {}
    def evaluar(g):
        k = clave(g)
        if k not in vistos:
            r, _ = simular(g, X, i0, iT); m = resumen(r, spyT)
            partes = [(0, subT[0]), (subT[0], subT[1]), (subT[1], len(r))]
            exs = [exceso(r[a:b], spyT[a:b]) for a, b in partes]
            pen = max(0, m["caida"] - .55) * 2
            vistos[k] = {"g": g, "m": m, "nota": m["exceso"] - pen, "nota_c": min(exs) - pen, "subs": exs,
                         "sr_d": momentos(ldif(r, spyT))[0]}
        return vistos[k]

    def buscar(campo):
        pobl = [evaluar(aleatorio(rng)) for _ in range(400)] + [evaluar(copy.deepcopy(g)) for n, g in CLASICAS.items() if "Nasdaq" not in n]
        for gen in range(30):
            pobl.sort(key=lambda x: -x[campo]); elite = pobl[:40]; hijos = []
            for _ in range(120):
                a, b = rng.sample(elite, 2)
                h = cruzar(a["g"], b["g"], rng) if rng.random() < .5 else copy.deepcopy(a["g"])
                for _ in range(rng.choice([1, 1, 2])): h = mutar(h, rng)
                hijos.append(evaluar(h))
            pobl = elite + hijos + [evaluar(aleatorio(rng)) for _ in range(20)]

    def robustez(g):
        """Pruebas 1-3 y 6 sobre VALIDACIÓN (años que la búsqueda nunca vio); 4-5 sobre 2005-2021."""
        pr = []
        r2, _ = simular(g, X, iT+1, iV, costo=COSTO * 2)
        pr.append({"prueba": "Comisiones al doble (2017-2021)", "valor": exceso(r2, spyV), "pasa": exceso(r2, spyV) > 0})
        r3, _ = simular(g, X, iT+1, iV, retraso=1)
        pr.append({"prueba": "Ejecutar un día tarde (2017-2021)", "valor": exceso(r3, spyV), "pasa": exceso(r3, spyV) > 0})
        rr = random.Random(clave(g)); buenos = 0
        for _ in range(30):
            h = copy.deepcopy(g); h["mira"] = int(h["mira"] * rr.uniform(.8, 1.2))
            if h["filtro"]: h["filtro"] = int(h["filtro"] * rr.uniform(.8, 1.2))
            if h["vol_obj"]: h["vol_obj"] *= rr.uniform(.8, 1.2)
            h["apal"] = max(1.0, h["apal"] - rr.choice([0, 0, .25])); h = arreglar(h)
            rv, _ = simular(h, X, iT+1, iV); buenos += exceso(rv, spyV) > 0
        pr.append({"prueba": "Parámetros vecinos que ganan (30 variantes, 2017-2021)", "valor": buenos / 30, "pasa": buenos / 30 >= .7, "pct": True})
        base, _ = simular(g, X, i0, iV)
        ganadas = tot = 0
        for k in range(0, len(base) - 756, 63):
            tot += 1; ganadas += anual(base[k:k+756]) > anual(spyTV[k:k+756])
        pr.append({"prueba": "Ventanas de 3 años en que le gana (2005-2021)", "valor": ganadas / max(tot, 1), "pasa": ganadas / max(tot, 1) >= .6, "pct": True})
        cortes = ["2005-01-01", "2009-01-01", "2013-01-01", "2017-01-01", "2022-01-01"]; ganados = 0; det = []
        for a_, b_ in zip(cortes[:-1], cortes[1:]):
            ia, ib = idx(a_) - i0, idx(b_) - i0
            e = exceso(base[ia:ib], spyTV[ia:ib]); det.append(e); ganados += e > 0
        pr.append({"prueba": "Bloques de 4 años ganados (de 4)", "valor": ganados, "pasa": ganados >= 3, "entero": True, "detalle": det})
        if len(g["activos"]) > 1:
            peso = {}
            for d in range(i0, iV, 21):
                for s_ in decidir(g, X, d, g["activos"]): peso[s_] = peso.get(s_, 0) + 1
            fav = max((s_ for s_ in peso if s_ in g["activos"]), key=peso.get, default=g["activos"][0])
            r6, _ = simular(g, X, iT+1, iV, quitar=fav)
            pr.append({"prueba": "Sin su activo favorito, %s (2017-2021)" % NOMBRES[fav], "valor": exceso(r6, spyV), "pasa": exceso(r6, spyV) > 0})
        else:
            pr.append({"prueba": "Sin su activo favorito (no aplica: usa un solo activo)", "valor": None, "pasa": False})
        return pr

    # ---------- 1. Búsquedas (solo entrenamiento) ----------
    for R_ in RONDAS: buscar(R_["campo"])
    pruebas = list(vistos.values()); srs = [p["sr_d"] for p in pruebas]
    print("Búsqueda: %d estrategias distintas probadas en %.0f s" % (len(pruebas), time.time() - t0))

    rondas_out = []
    for R_ in RONDAS:
        semis = sorted(pruebas, key=lambda x: -x[R_["campo"]])[:30]
        for s_ in semis:
            r, _ = simular(s_["g"], X, iT+1, iV); s_["mv"] = resumen(r, spyV)
        fin = [s_ for s_ in semis if s_["mv"]["exceso"] > 0]
        for s_ in fin: s_["rob"] = robustez(s_["g"]); s_["pasa"] = sum(p["pasa"] for p in s_["rob"])
        orden = sorted(fin, key=lambda s_: (-(s_["pasa"] >= 5), -s_["mv"]["exceso"]))
        hay = bool(orden)
        camp = orden[0] if hay else max(semis, key=lambda s_: s_["mv"]["exceso"])     # si nadie pasa: el "mejor perdedor"
        if not hay: camp["rob"] = robustez(camp["g"]); camp["pasa"] = sum(p["pasa"] for p in camp["rob"])
        rT, _ = simular(camp["g"], X, i0, iT); dsr_v, sr0 = dsr(ldif(rT, spyT), srs)
        # ---------- EXAMEN FINAL ----------
        rF, mov = simular(camp["g"], X, iV+1, iF); mF = resumen(rF, spyF); psr_F = psr(ldif(rF, spyF))
        ok_v = hay
        if ok_v and mF["exceso"] > 0 and camp["pasa"] >= 5 and dsr_v >= .95 and psr_F >= .8: ver = "Aprobado"
        elif ok_v and mF["exceso"] > 0 and camp["pasa"] >= 4: ver = "Prometedor"
        else: ver = "No aprobado"
        print("%s | semis que ganan en validación: %d/30 | campeón: %s" % (R_["nombre"], len(fin), describir(camp["g"])))
        print("   validación %+.1f%%/año | robustez %d/6 | Sharpe deflactado %.2f | EXAMEN %.1f%% vs S&P %.1f%% (%+.1f%%) | prob. ventaja %.0f%% -> %s"
              % (camp["mv"]["exceso"]*100, camp["pasa"], dsr_v, mF["cagr"]*100, mF["cagr_spy"]*100, mF["exceso"]*100, psr_F*100, ver))
        rTodo, _ = simular(camp["g"], X, i0, iF); spyTodo = spy_rets(X, i0, iF)
        curva, v1, v2, p1, p2 = [], 1.0, 1.0, 1.0, 1.0
        for k, (a, b) in enumerate(zip(rTodo, spyTodo)):
            v1 *= 1 + a; v2 *= 1 + b; p1 = max(p1, v1); p2 = max(p2, v2)
            if k % 5 == 0 or k == len(rTodo) - 1:
                curva.append([F[i0 + k], round(v1 * 10000, 2), round(v2 * 10000, 2), round(v1 / p1 - 1, 4), round(v2 / p2 - 1, 4)])
        rondas_out.append({"id": R_["id"], "nombre": R_["nombre"], "examen_limpio": R_["examen_limpio"], "finalistas": len(fin),
            "semis_valid": [round(s_["mv"]["exceso"], 4) for s_ in semis], "semis_train": [round(s_["m"]["exceso"], 4) for s_ in semis], "veredicto": ver, "hay_finalista": hay,
            "campeon": {"desc": describir(camp["g"]), "g": camp["g"], "T": camp["m"], "subs": camp["subs"], "V": camp["mv"], "F": mF,
                        "rob": camp["rob"], "pasa": camp["pasa"], "dsr": dsr_v, "psrF": psr_F, "giro": mov}, "curva": curva})

    rm = random.Random(SEMILLA + 1); monos = []
    for _ in range(500):
        r, _ = simular(aleatorio(rm), X, iV+1, iF); monos.append(round(exceso(r, spyF), 4))
    for ro in rondas_out: ro["campeon"]["pct_mono"] = sum(1 for x in monos if x < ro["campeon"]["F"]["exceso"]) / len(monos)
    clasicas = []
    for nombre, g in CLASICAS.items():
        fila = {"nombre": nombre, "desc": describir(g)}
        for et, (a, b, sp) in {"T": (i0, iT, spyT), "V": (iT+1, iV, spyV), "F": (iV+1, iF, spyF)}.items():
            r, _ = simular(g, X, a, b); fila[et] = resumen(r, sp)
        clasicas.append(fila)
    datos_html = {"generado": datetime.now(timezone.utc).isoformat(),
        "periodos": {"ini": F[i0], "train": F[iT], "valid": F[iV], "examen": F[iV+1], "fin": F[iF]},
        "pruebas": len(pruebas), "rondas": rondas_out, "clasicas": clasicas, "monos": monos,
        "spy": {"T": anual(spyT), "V": anual(spyV), "F": anual(spyF)}, "segundos": round(time.time() - t0)}
    with open(os.path.join(CARPETA, "lab_resultado.json"), "w", encoding="utf-8") as f: json.dump(datos_html, f, ensure_ascii=False)
    pl = os.path.join(CARPETA, "plantilla_laboratorio.html")
    if os.path.exists(pl):
        with open(os.path.join(CARPETA, "laboratorio.html"), "w", encoding="utf-8") as f:
            f.write(open(pl, encoding="utf-8").read().replace("__DATOS__", json.dumps(datos_html, ensure_ascii=False)))
    print("Listo en %.0f s" % (time.time() - t0))
    return datos_html

if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    correr()
