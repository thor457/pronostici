#!/usr/bin/env python3
"""STRISCE DI RISULTATI ESATTI MULTIESITO: addestramento e verifica onesta.

Dati: football-data.co.uk (referti ufficiali partita per partita) di 22 campionati, 6 stagioni.
Per ogni partita, in ordine di data, la previsione si fa con i SOLI dati delle gare precedenti:
  - forza d'attacco e di difesa di ogni squadra in casa e fuori (gol e tiri in porta, con memoria che sfuma nel tempo),
    ripartenza a inizio stagione verso la media e neopromosse partite piu' deboli;
  - media gol del campionato in casa e fuori aggiornata;
  - matrice dei risultati esatti (Poisson con correzione Dixon-Coles dei punteggi bassi) + taratura appresa per cella
    (quanto spesso esce davvero ogni punteggio rispetto a quanto il modello dice, per fascia di gol attesi e di squilibrio).
Le quote NON entrano nel modello: sono usate solo alla fine come metro di confronto.

Addestramento sulle stagioni 2021-22, 2022-23, 2023-24; verifica sulle stagioni 2024-25, 2025-26, 2026-27 mai viste.
Per la striscia si sceglie, per ogni partita, l'insieme di punteggi (2..6) e si misura quante volte entra davvero,
per ogni grado di copertura prevista, e quante strisce da N partite entrano tutte.
Scrive state/strisce.json (parametri, taratura per cella, tabelle di affidabilita') letto dall'app.
Uso: python3 cloud/strisce.py [cartella_csv]
"""
import csv, io, json, math, os, subprocess, sys, time, datetime as dt
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEAGUES = ['I1', 'I2', 'E0', 'E1', 'E2', 'E3', 'EC', 'SP1', 'SP2', 'D1', 'D2', 'F1', 'F2', 'N1', 'B1', 'P1', 'T1', 'G1', 'SC0', 'SC1', 'SC2', 'SC3']
SEASONS = ['2122', '2223', '2324', '2425', '2526', '2627']
NEW = ['BRA', 'ARG', 'USA', 'MEX', 'JPN', 'NOR', 'SWE', 'DNK', 'POL', 'ROU', 'AUT', 'SWZ', 'IRL', 'CHN', 'FIN', 'RUS']  # campionati extraeuropei e altri (solo risultati, niente tiri in porta)
NEW_FROM = 2019
SPLIT = dt.datetime(2024, 7, 1)  # addestramento prima, verifica dopo (mai visto dal modello)
NOSOT = set(NEW) | {'ITA3', 'NED2'}
K = 8  # punteggi 0..7 per squadra
FACT = [math.factorial(i) for i in range(K)]


def fetch(lg, ss, cache):
    p = os.path.join(cache, '%s_%s.csv' % (lg, ss))
    fresh = ss != SEASONS[-1] or (os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600)
    if os.path.exists(p) and os.path.getsize(p) > 200 and fresh:
        return open(p, encoding='utf-8-sig', errors='replace').read()
    url = 'https://www.football-data.co.uk/mmz4281/%s/%s.csv' % (ss, lg)
    for _ in range(3):
        r = subprocess.run(['curl', '-sL', '-m', '40', url], capture_output=True)
        if r.returncode == 0 and len(r.stdout) > 200 and r.stdout[:40].count(b',') > 3:
            open(p, 'wb').write(r.stdout)
            return r.stdout.decode('utf-8-sig', errors='replace')
        time.sleep(2)
    return open(p, encoding='utf-8-sig', errors='replace').read() if os.path.exists(p) else ''


def num(x):
    try: return float(x)
    except Exception: return None


def load(cache):
    rows = []
    for lg in LEAGUES:
        for ss in SEASONS:
            t = fetch(lg, ss, cache)
            if not t: continue
            for r in csv.DictReader(io.StringIO(t)):
                hg, ag = num(r.get('FTHG')), num(r.get('FTAG'))
                if hg is None or ag is None or not r.get('HomeTeam'): continue
                d = r.get('Date', '')
                try:
                    dd = dt.datetime.strptime(d, '%d/%m/%Y' if len(d.split('/')[-1]) == 4 else '%d/%m/%y')
                except Exception: continue
                odds = [num(r.get(c)) for c in ('PSCH', 'PSCD', 'PSCA')]
                if not all(odds): odds = [num(r.get(c)) for c in ('AvgH', 'AvgD', 'AvgA')]
                rows.append(dict(lg=lg, ss=ss, d=dd, h=r['HomeTeam'].strip(), a=r['AwayTeam'].strip(), hg=int(hg), ag=int(ag),
                                 hst=num(r.get('HST')), ast=num(r.get('AST')), hs=num(r.get('HS')), as_=num(r.get('AS')), odds=odds if all(odds) else None,
                                 ou=next(([a, b] for a, b in ((num(r.get('PC>2.5')), num(r.get('PC<2.5'))), (num(r.get('AvgC>2.5')), num(r.get('AvgC<2.5'))), (num(r.get('P>2.5')), num(r.get('P<2.5'))), (num(r.get('Avg>2.5')), num(r.get('Avg<2.5')))) if a and b), None)))
    for c in NEW:
        p = os.path.join(cache, 'new_%s.csv' % c)
        if not (os.path.exists(p) and time.time() - os.path.getmtime(p) < 6 * 3600 and os.path.getsize(p) > 1000):
            r0 = subprocess.run(['curl', '-sL', '-m', '60', 'https://www.football-data.co.uk/new/%s.csv' % c], capture_output=True)
            if r0.returncode == 0 and r0.stdout[:40].count(b',') > 3: open(p, 'wb').write(r0.stdout)
        if not os.path.exists(p): continue
        for r in csv.DictReader(io.StringIO(open(p, encoding='utf-8-sig', errors='replace').read())):
            hg, ag = num(r.get('HG')), num(r.get('AG'))
            try: dd = dt.datetime.strptime(r.get('Date', ''), '%d/%m/%Y' if len(r.get('Date', '').split('/')[-1]) == 4 else '%d/%m/%y')
            except Exception: continue
            if dd.year < NEW_FROM or hg is None or ag is None or not r.get('Home'): continue
            odds = [num(r.get(c2)) for c2 in ('PSCH', 'PSCD', 'PSCA')]
            if not all(odds): odds = [num(r.get(c2)) for c2 in ('AvgCH', 'AvgCD', 'AvgCA')]
            rows.append(dict(lg=c, ss=str(r.get('Season', '')).strip(), d=dd, h=r['Home'].strip(), a=r['Away'].strip(), hg=int(hg), ag=int(ag), hst=None, ast=None, hs=None, as_=None, odds=odds if all(odds) else None))
    try:  # Serie C ed Eerste Divisie da ESPN (football-data non le copre): solo risultati finiti nei 90', niente tiri in porta
        import espn_storico as ES
        so = lambda d: '%02d%02d' % ((d.year - 2000) if d.month >= 7 else (d.year - 2001), (d.year - 1999) if d.month >= 7 else (d.year - 2000))
        rows += ES.rows(cache, so); rows += ES.rows_ls(cache, so); print('   storico ESPN/LiveScore', ES.LAST)
    except Exception as e: print('   storico ESPN non letto:', e)
    rows.sort(key=lambda x: (x['d'], x['lg']))
    return quality(rows)


QREP = {}


def quality(rows):
    """Controllo di qualita' prima di imparare: si scarta (o si mette da parte) tutto cio' che non e' certo."""
    Q = defaultdict(int); out = []; seen = set(); played = {}
    for r in rows:
        if r['hg'] < 0 or r['ag'] < 0 or r['hg'] > 12 or r['ag'] > 12: Q['risultato impossibile'] += 1; continue
        if not r['h'] or not r['a'] or r['h'] == r['a']: Q['squadre non valide'] += 1; continue
        key = (r['lg'], r['d'].date(), r['h'], r['a'])
        if key in seen: Q['partita doppia'] += 1; continue
        seen.add(key)
        clash = False
        for tm in (r['h'], r['a']):
            last = played.get((r['lg'], tm))
            if last and (r['d'] - last).days < 2: clash = True
        if clash: Q['squadra in campo 2 volte in 2 giorni'] += 1; continue
        played[(r['lg'], r['h'])] = r['d']; played[(r['lg'], r['a'])] = r['d']
        if r['hst'] is not None and r['ast'] is not None:
            bad = r['hst'] > 30 or r['ast'] > 30 or (r.get('hs') is not None and r['hst'] > r['hs']) or (r.get('as_') is not None and r['ast'] > r['as_'])
            if bad: Q['tiri in porta incoerenti (tolti, il risultato resta)'] += 1; r['hst'] = r['ast'] = None
        out.append(r)
    # campionati fermi: se l'ultimo referto e' vecchio mentre la stagione europea e' in corso, le forze non sono attuali
    last = {}
    for r in out: last[r['lg']] = max(last.get(r['lg'], r['d']), r['d'])
    now = max(last.values()) if last else dt.datetime.now()
    stale = sorted(lg for lg, d in last.items() if (now - d).days > 75 and not (lg in ('CHN', 'FIN', 'IRL', 'NOR', 'SWE', 'BRA', 'ARG', 'USA', 'JPN') and (now - d).days < 160))
    QREP.clear(); QREP.update(dict(Q)); QREP['campionati fermi (esclusi dalle forze attuali)'] = stale; QREP['partite valide'] = len(out); QREP['ultimo referto'] = now.strftime('%Y-%m-%d')
    return out


def pois(l, k): return math.exp(-l) * l ** k / FACT[k]


GH = ((-1.2247449, 1 / 6), (0.0, 2 / 3), (1.2247449, 1 / 6))
UNC = [0.0, 0.0]  # incertezza sui gol attesi: ritmo comune della partita, divario tra le squadre (stimate in addestramento)


def matrix(lh, la, rho, dr):
    sg, tu = UNC
    if not sg and not tu: return matrix0(lh, la, rho, dr)
    M = [[0.0] * K for _ in range(K)]
    for u, wu in GH:
        for v, wv in GH:
            m = matrix0(lh * math.exp(sg * u + tu * v), la * math.exp(sg * u - tu * v), rho, dr); w = wu * wv
            for i in range(K):
                for j in range(K): M[i][j] += w * m[i][j]
    return M


def matrix0(lh, la, rho, dr):
    ph = [pois(lh, i) for i in range(K)]; pa = [pois(la, j) for j in range(K)]
    M = [[ph[i] * pa[j] for j in range(K)] for i in range(K)]
    M[0][0] *= 1 - lh * la * rho; M[0][1] *= 1 + lh * rho; M[1][0] *= 1 + la * rho; M[1][1] *= 1 - rho
    for i in range(K): M[i][i] *= dr
    s = sum(map(sum, M))
    return [[v / s for v in r] for r in M]


def band(lh, la):
    """Fascia della partita: gol attesi totali (5 fasce) x squilibrio (5 fasce, segno = chi e' favorito)."""
    t = lh + la; d = lh - la
    bt = 0 if t < 2.1 else 1 if t < 2.5 else 2 if t < 2.9 else 3 if t < 3.3 else 4
    bd = -2 if d < -0.75 else -1 if d < -0.25 else 0 if d <= 0.25 else 1 if d <= 0.75 else 2
    return '%d|%d' % (bt, bd)


def cellkey(i, j): return '%d-%d' % (i, j) if i < 5 and j < 5 else ('A' if i > j else 'B' if i < j else 'P')


def simulate(rows, P):
    """Previsione partita per partita con i soli dati precedenti. Restituisce (riga, lh, la)."""
    hl = P['hl']; w_st = P['wst']; n0 = P['n0']
    lam = math.log(2) / hl  # per giorno
    T = {}  # (lg, team) -> stato
    LG = {}  # lg -> medie casa/fuori (gol, tiri in porta)
    season_teams = defaultdict(set)
    out = []
    for r in rows:
        lg = r['lg']; L = LG.setdefault(lg, dict(gh=1.45, ga=1.15, sh=4.6, sa=3.8, th=13.0, ta=10.5, n=0, ss=r['ss']))
        if L['ss'] != r['ss']:
            # nuova stagione: le forze ripartono verso la media, chi non c'era parte piu' debole
            prev = season_teams[(lg, L['ss'])]
            for (l2, tm), s in T.items():
                if l2 != lg: continue
                for k in ('a', 'd', 'sa', 'sd'):
                    s[k] = 1 + (s[k] - 1) * P['carry']
                s['w'] = min(s['w'], n0)
            L['ss'] = r['ss']; L['prev'] = prev
        def st(tm):
            s = T.get((lg, tm))
            if s is None:
                new = L.get('prev') and tm not in L['prev']
                s = dict(a=P['prom_a'] if new else 1.0, d=P['prom_d'] if new else 1.0, sa=P['prom_a'] if new else 1.0, sd=P['prom_d'] if new else 1.0, sha=P['prom_a'] if new else 1.0, shd=P['prom_d'] if new else 1.0, w=n0, t=None)
                T[(lg, tm)] = s
            return s
        H, A = st(r['h']), st(r['a'])
        season_teams[(lg, r['ss'])].update([r['h'], r['a']])
        ws = 0.0 if lg in NOSOT else w_st; wh = 0.0 if lg in NOSOT else P.get('wsh', 0.0); wg = 1 - ws - wh
        att_h = wg * H['a'] + ws * H['sa'] + wh * H['sha']; def_a = wg * A['d'] + ws * A['sd'] + wh * A['shd']
        att_a = wg * A['a'] + ws * A['sa'] + wh * A['sha']; def_h = wg * H['d'] + ws * H['sd'] + wh * H['shd']
        rh = 7 if H['t'] is None else min(7, (r['d'] - H['t']).days); ra = 7 if A['t'] is None else min(7, (r['d'] - A['t']).days)
        rf = math.exp(P.get('rest', 0.0) * (max(2, rh) - max(2, ra))) if P.get('rest') else 1.0
        lh = max(0.15, min(5.0, L['gh'] * att_h * def_a * rf)); la = max(0.15, min(5.0, L['ga'] * att_a * def_h / rf))
        if L['n'] >= 30:
            mu = L['gh'] + L['ga']; t = mu + P.get('st', 1.0) * (lh + la - mu); d = P.get('sd', 1.0) * (lh - la)
            out.append((r, max(0.15, (t + d) / 2), max(0.15, (t - d) / 2)))
        # aggiornamento con il risultato (dopo la previsione)
        for s, gf, ga, sf, sa_, egf, ega, esf, esa in ((H, r['hg'], r['ag'], r['hst'], r['ast'], L['gh'] * def_a, L['ga'] * att_a / max(.3, def_h) * def_h, L['sh'], L['sa']),
                                                       (A, r['ag'], r['hg'], r['ast'], r['hst'], L['ga'] * def_h, L['gh'] * att_h / max(.3, def_a) * def_a, L['sa'], L['sh'])):
            days = max(0.0, (r['d'] - s['t']).days) if s['t'] is not None else 0.0; dec = math.exp(-lam * days); s['w'] = s['w'] * dec + 1; s['t'] = r['d']
            g = 1 / s['w']
            opp_d = def_a if s is H else def_h; opp_a = att_a if s is H else att_h
            base_f = L['gh'] if s is H else L['ga']; base_a = L['ga'] if s is H else L['gh']
            ra = gf / max(0.2, base_f * opp_d); rd = ga / max(0.2, base_a * opp_a)
            s['a'] += g * (min(4, ra) - s['a']); s['d'] += g * (min(4, rd) - s['d'])
            if sf is not None and sa_ is not None:
                bsf = L['sh'] if s is H else L['sa']; bsa = L['sa'] if s is H else L['sh']
                s['sa'] += g * (min(4, sf / max(0.5, bsf * opp_d)) - s['sa']); s['sd'] += g * (min(4, sa_ / max(0.5, bsa * opp_a)) - s['sd'])
            hs_, as2 = (r.get('hs'), r.get('as_')) if s is H else (r.get('as_'), r.get('hs'))
            if hs_ is not None and as2 is not None:
                bf = L['th'] if s is H else L['ta']; ba = L['ta'] if s is H else L['th']
                s['sha'] += g * (min(4, hs_ / max(1.0, bf * opp_d)) - s['sha']); s['shd'] += g * (min(4, as2 / max(1.0, ba * opp_a)) - s['shd'])
        a = 0.01; L['gh'] += a * (r['hg'] - L['gh']); L['ga'] += a * (r['ag'] - L['ga']); L['n'] += 1
        if r.get('hs') is not None and r.get('as_') is not None: L['th'] += a * (r['hs'] - L['th']); L['ta'] += a * (r['as_'] - L['ta'])
        if r['hst'] is not None and r['ast'] is not None: L['sh'] += a * (r['hst'] - L['sh']); L['sa'] += a * (r['ast'] - L['sa'])
    return out, T, LG


def loglik(sim, rho, dr, C=None):
    ll = 0.0
    for r, lh, la in sim:
        M = apply_cal(matrix(lh, la, rho, dr), lh, la, C)
        ll += math.log(max(1e-9, M[min(K - 1, r['hg'])][min(K - 1, r['ag'])]))
    return ll / max(1, len(sim))


def apply_cal(M, lh, la, C):
    if not C: return M
    b = C.get(band(lh, la)) or {}
    M = [[M[i][j] * b.get(cellkey(i, j), 1.0) for j in range(K)] for i in range(K)]
    s = sum(map(sum, M)); return [[v / s for v in r] for r in M]


def fit_cal(sim, rho, dr, prior=60.0):
    """Taratura per cella: frequenza reale / frequenza prevista, per fascia, ristretta verso 1 con 'prior' casi virtuali."""
    obs = defaultdict(lambda: defaultdict(float)); exp = defaultdict(lambda: defaultdict(float))
    for r, lh, la in sim:
        M = matrix(lh, la, rho, dr); b = band(lh, la)
        for i in range(K):
            for j in range(K): exp[b][cellkey(i, j)] += M[i][j]
        obs[b][cellkey(min(K - 1, r['hg']), min(K - 1, r['ag']))] += 1
    C = {}
    for b in exp:
        C[b] = {}
        for c, e in exp[b].items():
            o = obs[b][c]; C[b][c] = round(max(0.5, min(1.8, (o + prior * e / max(1e-9, e) * 0 + prior * 1 * e / max(e, 1e-9) * (e / max(e, 1e-9)) ) / (e + prior))), 3) if e > 0 else 1.0
    return C


def fit_cal2(sim, rho, dr, prior=25.0):
    obs = defaultdict(lambda: defaultdict(float)); exp = defaultdict(lambda: defaultdict(float))
    for r, lh, la in sim:
        M = matrix(lh, la, rho, dr); b = band(lh, la)
        for i in range(K):
            for j in range(K): exp[b][cellkey(i, j)] += M[i][j]
        obs[b][cellkey(min(K - 1, r['hg']), min(K - 1, r['ag']))] += 1
    # rapporto osservato/atteso con restringimento: (o + prior) / (e + prior)
    return {b: {c: round(max(0.5, min(1.8, (obs[b][c] + prior) / (e + prior))), 3) for c, e in exp[b].items()} for b in exp}


DIRS = {'1': lambda i, j: i > j, 'X': lambda i, j: i == j, '2': lambda i, j: i < j}


def strip_sets(M, kmax=10):
    """Per ogni k: insieme di k punteggi a copertura massima (libero) e insieme migliore dentro una sola direzione."""
    cells = sorted(((M[i][j], i, j) for i in range(K) for j in range(K)), reverse=True)
    free = {}
    acc = 0.0
    for k in range(1, kmax + 1):
        acc += cells[k - 1][0]; free[k] = ([(i, j) for _, i, j in cells[:k]], acc)
    dirb = {}
    for dn, f in DIRS.items():
        c = [x for x in cells if f(x[1], x[2])]; a = 0.0
        for k in range(1, kmax + 1):
            if k > len(c): break
            a += c[k - 1][0]
            if k not in dirb or a > dirb[k][1]: dirb[k] = ([(i, j) for _, i, j in c[:k]], a, dn)
    return free, dirb


def evaluate(sim, rho, dr, C, label):
    """Affidabilita' delle coperture: per ogni k e per fascia di copertura prevista, quante volte entra davvero."""
    rel = defaultdict(lambda: [0, 0.0, 0])  # chiave -> [n, somma prevista, entrate]
    legs = []  # per le strisce: (data, lg, k -> (copertura prevista, entrata))
    ll = 0.0; ll_mkt = 0.0; n_mkt = 0; ll1 = 0.0
    for r, lh, la in sim:
        M = apply_cal(matrix(lh, la, rho, dr), lh, la, C)
        hg, ag = min(K - 1, r['hg']), min(K - 1, r['ag'])
        ll += math.log(max(1e-9, M[hg][ag]))
        p1 = sum(M[i][j] for i in range(K) for j in range(K) if i > j); px = sum(M[i][i] for i in range(K)); p2 = 1 - p1 - px
        res = 0 if r['hg'] > r['ag'] else 1 if r['hg'] == r['ag'] else 2
        ll1 += math.log(max(1e-9, (p1, px, p2)[res]))
        if r['odds']:
            q = [1 / o for o in r['odds']]; s = sum(q); ll_mkt += math.log(q[res] / s); n_mkt += 1
        free, dirb = strip_sets(M)
        rec = {}
        for k in range(2, 11):
            S, p = free[k]; hit = (hg, ag) in S
            b = min(9, int(p * 10)); rel[('L', k, b)][0] += 1; rel[('L', k, b)][1] += p; rel[('L', k, b)][2] += hit
            rec['L%d' % k] = (p, hit)
            if k in dirb:
                S2, p2_, dn = dirb[k]; hit2 = (hg, ag) in S2
                b2 = min(9, int(p2_ * 10)); rel[('D', k, b2)][0] += 1; rel[('D', k, b2)][1] += p2_; rel[('D', k, b2)][2] += hit2
                rec['D%d' % k] = (p2_, hit2)
        legs.append((r['d'], r['lg'], rec, r))
    n = len(sim)
    return dict(label=label, n=n, ll_exact=ll / n, ll_1x2=ll1 / n, ll_1x2_mkt=(ll_mkt / n_mkt if n_mkt else None),
                rel={'%s%d|%d' % k: [v[0], round(v[1] / v[0], 4), round(v[2] / v[0], 4)] for k, v in rel.items() if v[0]}), legs


def multi_eval(sim, rho, dr, C):
    """Mercati multiesito DAZN: per ogni partita l'esito piu' probabile tra i 58 (un solo esito per partita), verificato sulle stagioni mai viste."""
    import mercati_multi as MM
    OUT = MM.outcomes(); rel = defaultdict(lambda: [0, 0.0, 0]); bym = defaultdict(lambda: [0, 0]); legs = []
    for r, lh, la in sim:
        M = apply_cal(matrix(lh, la, rho, dr), lh, la, C); hg, ag = r['hg'], r['ag']
        best = None
        for m, lab, f in OUT:
            p = sum(M[i][j] for i in range(K) for j in range(K) if f(i, j))
            if best is None or p > best[0]: best = (p, m, lab, f)
        p, m, lab, f = best; hit = bool(f(hg, ag)); b = min(9, int(p * 20) // 2 * 2 // 2) if False else min(19, int(p * 20))
        rel[b][0] += 1; rel[b][1] += p; rel[b][2] += hit; bym[m + ' · ' + lab][0] += 1; bym[m + ' · ' + lab][1] += hit
        legs.append((r['d'], r['lg'], {'B': (p, hit)}, r))
    R = {'B|%d' % k: [v[0], round(v[1] / v[0], 4), round(v[2] / v[0], 4)] for k, v in rel.items()}
    top = sorted(bym.items(), key=lambda x: -x[1][0])[:15]
    return R, legs, [[k, v[0], round(v[1] / v[0], 4)] for k, v in top]


def lezioni(sim, rho, dr, C):
    """Verifica continua delle lezioni del 1/12/2026 sulle stagioni mai viste: combo «favorita + Over 1,5» divise per scarto tra vittoria del modello e delle quote."""
    R = defaultdict(lambda: [0, 0.0, 0.0, 0])
    for r, lh, la in sim:
        if not r['odds']: continue
        M = apply_cal(matrix(lh, la, rho, dr), lh, la, C)
        p1 = sum(M[i][j] for i in range(K) for j in range(K) if i > j); px = sum(M[i][i] for i in range(K)); p2 = 1 - p1 - px
        q = [1 / o for o in r['odds']]; s = sum(q); mk = [x / s for x in q]
        for cond, pw, mw in ((lambda i, j: i > j and i + j >= 2, p1, mk[0]), (lambda i, j: i < j and i + j >= 2, p2, mk[2])):
            pc = sum(M[i][j] for i in range(K) for j in range(K) if cond(i, j))
            if pc < 0.45: continue
            g = pw - mw; key = '>=5' if g >= .05 else '2-5' if g >= .02 else '-2..2' if g > -.02 else '<-2'
            v = R[key]; v[0] += 1; v[1] += pc; v[2] += pc * mw / pw; v[3] += cond(r['hg'], r['ag'])
    return {k: dict(n=v[0], modello=round(v[1] / v[0], 3), corretta=round(v[2] / v[0], 3), reale=round(v[3] / v[0], 3)) for k, v in R.items()}


def strips(legs, key, N, min_p=0.0):
    """Ogni fine settimana (finestra di 4 giorni) si sceglie la striscia di N partite con la copertura prevista piu' alta
    (una partita per campionato al massimo 2 volte), e si conta se entrano tutte."""
    by = defaultdict(list)
    for d, lg, rec, r in legs:
        if key not in rec: continue
        wk = (d - dt.datetime(2000, 1, 3)).days // 7
        by[wk].append((rec[key][0], rec[key][1], lg))
    tot = win = 0; pred = 0.0; leg_n = leg_hit = 0
    for wk, L in by.items():
        L.sort(reverse=True); pick = []; cnt = defaultdict(int)
        for p, h, lg in L:
            if p < min_p or cnt[lg] >= 2: continue
            pick.append((p, h)); cnt[lg] += 1
            if len(pick) == N: break
        if len(pick) < N: continue
        tot += 1; win += all(h for _, h in pick); pred += math.prod(p for p, _ in pick)
        leg_n += N; leg_hit += sum(h for _, h in pick)
    return dict(strisce=tot, entrate=win, pct=round(win / tot, 4) if tot else None, prevista=round(pred / tot, 4) if tot else None,
                gambe=leg_n, gambe_entrate=leg_hit, pct_gamba=round(leg_hit / leg_n, 4) if leg_n else None)


def search(tr, t0, start=None):
    """Ottimizzazione parametro per parametro (discesa a coordinate) sulle sole stagioni di addestramento.
    Ogni giorno riparte dall'ottimo del giorno prima e prova i valori vicini (piu' grandi e piu' piccoli): l'ottimo segue i dati."""
    P = dict(start['P']) if start else dict(hl=750, wst=0.45, n0=15.0, carry=0.95, prom_a=0.85, prom_d=1.05, st=0.5, sd=0.95)
    rho, dr = (start['rho'], start['dr']) if start else (-0.02, 1.04)
    cache = {}
    def f(P, rho, dr):
        k = json.dumps([P, rho, dr], sort_keys=True)
        if k not in cache: sim, _, _ = simulate(tr, P); cache[k] = loglik(sim, rho, dr)
        return cache[k]
    best = f(P, rho, dr); steps = {'hl': 1.3, 'n0': 1.3, 'wst': 0.08, 'carry': 0.04, 'prom_a': 0.04, 'prom_d': 0.04, 'st': 0.07, 'sd': 0.04}
    for rnd in range(2):
        moved = False
        for k, st_ in steps.items():
            for v in ((P[k] * st_, P[k] / st_) if k in ('hl', 'n0') else (P[k] + st_, P[k] - st_)):
                v = round(max(0.0, min(3000.0, v)), 4)
                if k in ('wst', 'carry', 'st') and not 0 <= v <= 1: continue
                Q = dict(P, **{k: v}); s2 = f(Q, rho, dr)
                if s2 > best + 1e-6: best, P, moved = s2, Q, True
        for r2 in (rho - 0.02, rho + 0.02):
            for d2 in (dr - 0.03, dr, dr + 0.03):
                s2 = f(P, round(r2, 3), round(d2, 3))
                if s2 > best + 1e-6: best, rho, dr, moved = s2, round(r2, 3), round(d2, 3), True
        print('  ricerca giro', rnd, 'errore addestramento %.5f' % -best, P, rho, dr, '%.0fs' % (time.time() - t0), flush=True)
        if not moved: break
    return P, rho, dr


import re, unicodedata
AB = [(r"^ath madrid$|^atletico( de)? madrid$", "atleticomadrid"), (r"^ath bilbao$|^athletic( club)?( bilbao)?$", "athleticbilbao"), (r"^heart of midlothian$|^hearts$", "hearts"),
      (r"^real sociedad (ii|b)$|^sociedad b$", "sociedadb"), (r"^real sociedad$", "sociedad"), (r"^rayo vallecano$", "vallecano"), (r"^real betis$", "betis"), (r"espanyol", "espanol"),
      (r"^borussia monchengladbach$|^m ?gladbach$", "mgladbach"), (r"^borussia dortmund$", "dortmund"), (r"^bayer (04 )?leverkusen$", "leverkusen"), (r"^eintracht frankfurt$|^ein frankfurt$", "einfrankfurt"),
      (r"^paris saint germain$|^paris sg$", "parissg"), (r"^sporting( cp| lisbon)?$|^sp lisbon$", "sportinglisbon"), (r"^sp braga$|^sporting braga$|^braga$", "braga"), (r"^vitoria( de)? guimaraes$", "guimaraes"),
      (r"^inter( milan)?$", "inter"), (r"^ac milan$", "milan"), (r"^as roma$", "roma"), (r"^nott ?m forest$|^nottingham forest$", "nottmforest"), (r"^wolverhampton( wanderers)?$", "wolves"),
      (r"^olympiacos$|^olympiakos$", "olympiakos"), (r"^aek( athens)?$", "aekathens"), (r"^(stade de|stade|fc|afc|cf|sc|cd|ud|sd|rc|ac|as|ss|us|sv|vfl|vfb|tsv|tsg|spvgg|1 fc|ogc|aj|ado|pec|nec|club|ca|se|cr|ec)\s+(?=\w{3})", ""),
      (r"\bman\b", "manchester"), (r"\bst\b", "saint"), (r"\bsp\b", "sporting")]


def nrm(n):
    x = unicodedata.normalize('NFD', str(n or '')).encode('ascii', 'ignore').decode().lower()
    x = re.sub(r"[^a-z0-9& ]", " ", x); x = re.sub(r"\s+", " ", x).strip()
    for a, b in AB: x = re.sub(a, b, x)
    return re.sub(r"[^a-z0-9]", "", x)


def same(a, b):
    a, b = nrm(a), nrm(b)
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


def crosscheck(rows, R):
    """Ogni risultato imparato dall'app (ESPN/365Scores) si confronta con il referto football-data, fonte indipendente.
    Concorde = confermato da 2 fonti; discorde = quarantena (non si impara finche' non si chiarisce)."""
    by = defaultdict(list)
    for r in rows: by[r['d'].date()].append(r)
    ok = bad = 0; quar = []; conf = []
    for i, o in R.items():
        if not o.get('r'): continue
        try: kd = dt.datetime.utcfromtimestamp(o['k'] / 1000)
        except Exception: continue
        found = None
        if not (o.get('fh') and o.get('fa') and o.get('fl')): continue  # solo abbinamenti esatti (nome del referto salvato dall'app), mai per somiglianza
        for dd in (kd.date(), (kd - dt.timedelta(days=1)).date(), (kd + dt.timedelta(days=1)).date()):
            for r in by.get(dd, []):
                if r['lg'] == o['fl'] and r['h'] == o['fh'] and r['a'] == o['fa']: found = r; break
            if found: break
        if not found: continue
        if [found['hg'], found['ag']] == list(o['r']): ok += 1; conf.append(i)
        else: bad += 1; quar.append([i, o.get('h'), o.get('a'), o['r'], [found['hg'], found['ag']]])
    return dict(confrontate=ok + bad, concordi=ok, discordi=bad, quarantena=[q[0] for q in quar], dettaglio=quar[:30], confermate=conf)


def selftrain(R, quar, rho, dr, C):
    """Autoaddestramento sulle partite registrate PRIMA del via dall'app e verificate dopo (mai su dati scritti dopo il risultato).
    Impara: peso tra lettura storica e lettura app, scala dei gol, correzione della copertura per numero di punteggi, dove si sbaglia."""
    L = [o for i, o in R.items() if o.get('r') and o.get('s') and o.get('p') and i not in quar and o.get('t', 0) < o.get('k', 0)]
    n = len(L); res = dict(n=n, w=0.5, g=1.0, f={}, err={}, ll={})
    if n < 15: return res
    def M_of(lh, la): return apply_cal(matrix(lh, la, rho, dr), lh, la, C)
    def ll(w, g):
        t = 0.0
        for o in L:
            lh = g * ((1 - w) * o['s'][0] + w * o['p'][0]); la = g * ((1 - w) * o['s'][1] + w * o['p'][1])
            t += math.log(max(1e-9, M_of(lh, la)[min(K - 1, o['r'][0])][min(K - 1, o['r'][1])]))
        return t / n
    best = max(((ll(w / 10, 1.0), w / 10) for w in range(11)))
    res['ll'] = {'storico': round(ll(0, 1), 4), 'app': round(ll(1, 1), 4), 'migliore': round(best[0], 4)}
    gb = max(((ll(best[1], g), g) for g in (0.88, 0.94, 1.0, 1.06, 1.12)))
    sh = n / (n + 150.0)  # pochi casi = si resta vicini alla partenza (media 50/50, scala 1)
    res['w'] = round(0.5 + sh * (best[1] - 0.5), 3); res['g'] = round(1 + sh * (gb[1] - 1), 3); res['w_grezzo'] = best[1]; res['g_grezzo'] = gb[1]
    hits = defaultdict(float); pred = defaultdict(float); E = defaultdict(lambda: [0, 0.0])
    for o in L:
        w, g = res['w'], res['g']; lh = g * ((1 - w) * o['s'][0] + w * o['p'][0]); la = g * ((1 - w) * o['s'][1] + w * o['p'][1]); M = M_of(lh, la)
        cells = sorted(((M[i][j], i, j) for i in range(K) for j in range(K)), reverse=True); hg, ag = min(K - 1, o['r'][0]), min(K - 1, o['r'][1]); acc = 0.0; inS = False
        for k in range(1, 11):
            acc += cells[k - 1][0]; inS = inS or (cells[k - 1][1], cells[k - 1][2]) == (hg, ag)
            if k >= 2: hits[k] += inS; pred[k] += acc
        S6 = [(i, j) for _, i, j in cells[:6]]; mx = max(i + j for i, j in S6)
        cats = {'piu gol del previsto': lambda i, j: i + j > mx, 'vittoria casa fuori insieme': lambda i, j: i > j and i + j <= mx, 'vittoria ospite fuori insieme': lambda i, j: i < j and i + j <= mx, 'pareggio fuori insieme': lambda i, j: i == j and i + j <= mx}
        for nm, f in cats.items():
            E[nm][1] += sum(M[i][j] for i in range(K) for j in range(K) if (i, j) not in S6 and f(i, j))
            if (hg, ag) not in S6 and f(hg, ag): E[nm][0] += 1
    import mercati_multi as MM
    OUT = MM.outcomes(); bh = bp = 0.0
    for o in L:
        w, g = res['w'], res['g']; lh = g * ((1 - w) * o['s'][0] + w * o['p'][0]); la = g * ((1 - w) * o['s'][1] + w * o['p'][1]); M = M_of(lh, la)
        best = max(((sum(M[i][j] for i in range(K) for j in range(K) if f(i, j)), f) for m, lab, f in OUT), key=lambda x: x[0])
        bp += best[0]; bh += bool(best[1](o['r'][0], o['r'][1]))
    res['fb'] = round(max(0.85, min(1.15, (bh + 60 * bp / n) / (bp + 60 * bp / n))), 3); res['multi'] = [int(bh), round(bp, 1)]
    res['f'] = {k: round(max(0.85, min(1.15, (hits[k] + 60 * pred[k] / n) / (pred[k] + 60 * pred[k] / n))), 3) for k in hits}
    res['cop'] = {k: [round(hits[k] / n, 4), round(pred[k] / n, 4)] for k in hits}
    res['err'] = {k: [int(v[0]), round(v[1], 1)] for k, v in E.items()}
    return res


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    cache = args[0] if args else os.path.join(ROOT, '.cache_fd')
    os.makedirs(cache, exist_ok=True); t0 = time.time()
    rows = load(cache); print('partite caricate', len(rows), '%.0fs' % (time.time() - t0))
    tr = [r for r in rows if r['d'] < SPLIT]
    old = None
    try:
        old = json.load(open(os.path.join(ROOT, 'state', 'strisce.json')))
        if time.time() * 1000 - old.get('tsearch', 0) > 24 * 3600e3 or '--full' in sys.argv: old = None
    except Exception: old = None
    if old:  # nelle ore successive si tengono i parametri scelti nel giorno (stagioni di addestramento invariate), si aggiorna tutto il resto
        P, rho, dr = old['P'], old['rho'], old['dr']; UNC[:] = old.get('unc', [0, 0]); tsearch = old['tsearch']
        print('parametri del giorno', P)
    else:
        st0 = None
        try:
            o0 = json.load(open(os.path.join(ROOT, 'state', 'strisce.json'))); st0 = {'P': o0['P'], 'rho': o0['rho'], 'dr': o0['dr']} if 'wsh' not in o0['P'] or True else None
        except Exception: pass
        P, rho, dr = search(tr, t0, st0); tsearch = int(time.time() * 1000)
    simA, _, _ = simulate(rows, P)
    simTr = [x for x in simA if x[0]['d'] < SPLIT]; simTe = [x for x in simA if x[0]['d'] >= SPLIT]
    C = fit_cal2(simTr, rho, dr)
    # 2) verifica sulle stagioni mai viste: senza e con la taratura per cella
    e0, _ = evaluate(simTe, rho, dr, None, 'verifica senza taratura')
    e1, legs = evaluate(simTe, rho, dr, C, 'verifica con taratura')
    useC = e1['ll_exact'] > e0['ll_exact']
    print('esatti logloss verifica: senza taratura %.4f, con %.4f -> %s' % (e0['ll_exact'], e1['ll_exact'], 'uso la taratura' if useC else 'taratura scartata'))
    print('1X2 logloss modello %.4f, mercato (solo confronto) %s' % (e1['ll_1x2'], e1['ll_1x2_mkt']))
    E = e1 if useC else e0
    if not useC: _, legs = evaluate(simTe, rho, dr, None, '')
    ST = {}
    for key in ['L2', 'L3', 'L4', 'L5', 'L6', 'L7', 'L8', 'L9', 'L10', 'D2', 'D3', 'D4']:
        for N in (2, 3, 5, 10, 20):
            ST['%s|%d' % (key, N)] = strips(legs, key, N)
    MR, mlegs, mtop = multi_eval(simTe, rho, dr, C if useC else None)
    LZ = lezioni(simTe, rho, dr, C if useC else None); print('lezioni combo/mercato', LZ)
    MS = {'B|%d' % N: strips(mlegs, 'B', N) for N in (1, 2, 3, 4, 5, 8, 10)}
    print('multiesito DAZN: esito migliore per partita', {k: v for k, v in MS.items()}); print('esiti scelti piu spesso', mtop[:8])
    # taratura finale per l'app: si rifa' su TUTTE le stagioni (continuo), restando verificata sopra
    Cfull = fit_cal2(simA, rho, dr) if useC else {}
    _, T, LG = simulate(rows, P)
    cur = SEASONS[-1]
    lastss = {}
    for r in rows: lastss[(r['lg'], r['h'])] = r['ss']; lastss[(r['lg'], r['a'])] = r['ss']
    stale = set(QREP.get('campionati fermi (esclusi dalle forze attuali)', []))
    curs = {}
    for r in rows: curs[r['lg']] = r['ss']
    teams = {}
    for (lg, tm), v in T.items():
        if not (lastss.get((lg, tm)) == curs.get(lg) and lg not in stale): continue
        key = tm if tm not in teams else '%s (%s)' % (tm, lg)
        teams[key] = [lg, round(v['a'], 4), round(v['d'], 4), round(v['sa'] if lg not in NOSOT else v['a'], 4), round(v['sd'] if lg not in NOSOT else v['d'], 4)]
    _unused = {tm: [lg, round(v['a'], 4), round(v['d'], 4), round(v['sa'] if lg not in NOSOT else v['a'], 4), round(v['sd'] if lg not in NOSOT else v['d'], 4)] for (lg, tm), v in T.items() if lastss.get((lg, tm)) == curs.get(lg) and lg not in stale}
    lgs = {lg: [round(L['gh'], 4), round(L['ga'], 4)] for lg, L in LG.items()}
    out = dict(t=int(time.time() * 1000), tsearch=tsearch, partite=len(rows), unc=list(UNC), addestramento=len(simTr), verifica=len(simTe), P=P, rho=rho, dr=dr,
               cal=Cfull, usaTaratura=useC, ll=dict(esatti_senza=e0['ll_exact'], esatti_con=e1['ll_exact'], uno_x_due=E['ll_1x2'], mercato=E['ll_1x2_mkt']),
               rel=E['rel'], lezioni=LZ, strisce=ST, mrel=MR, mstrisce=MS, mtop=mtop, teams=teams, leagues=lgs)
    R = {}
    try: R = json.load(open(os.path.join(ROOT, 'state', 'state.json'))).get('strRec') or {}
    except Exception as e: print('   registrazioni app non lette:', e)
    cc = crosscheck(rows, R); out['controllo'] = {k: v for k, v in cc.items() if k != 'confermate'}; out['confermate2'] = cc['confermate']
    out['auto'] = selftrain(R, set(cc['quarantena']), rho, dr, Cfull if useC else None); out['qualita'] = dict(QREP)
    print('qualita dati:', QREP); print('controllo incrociato:', out['controllo']['confrontate'], 'concordi', out['controllo']['concordi'], 'discordi', out['controllo']['discordi'])
    print('autoaddestramento:', {k: v for k, v in out['auto'].items() if k in ('n', 'w', 'g', 'f', 'll')})
    p = os.path.join(ROOT, 'state', 'strisce.json'); json.dump(out, open(p, 'w'), separators=(',', ':'))
    print('scritto', p, '%.0fs' % (time.time() - t0))
    return out


if __name__ == '__main__':
    o = main()
    for k in ('L2|5', 'L3|5', 'L4|5', 'L5|5', 'L6|5', 'D3|5', 'L4|2', 'L4|3', 'L4|10', 'L6|10', 'L6|20'):
        print(k, o['strisce'][k])
