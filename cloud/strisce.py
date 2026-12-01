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
TRAIN = {'2122', '2223', '2324'}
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
                                 hst=num(r.get('HST')), ast=num(r.get('AST')), odds=odds if all(odds) else None))
    rows.sort(key=lambda x: (x['d'], x['lg']))
    return rows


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
        lg = r['lg']; L = LG.setdefault(lg, dict(gh=1.45, ga=1.15, sh=4.6, sa=3.8, n=0, ss=r['ss']))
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
                s = dict(a=P['prom_a'] if new else 1.0, d=P['prom_d'] if new else 1.0, sa=P['prom_a'] if new else 1.0, sd=P['prom_d'] if new else 1.0, w=n0, t=r['d'])
                T[(lg, tm)] = s
            return s
        H, A = st(r['h']), st(r['a'])
        season_teams[(lg, r['ss'])].update([r['h'], r['a']])
        att_h = (1 - w_st) * H['a'] + w_st * H['sa']; def_a = (1 - w_st) * A['d'] + w_st * A['sd']
        att_a = (1 - w_st) * A['a'] + w_st * A['sa']; def_h = (1 - w_st) * H['d'] + w_st * H['sd']
        lh = max(0.15, min(5.0, L['gh'] * att_h * def_a)); la = max(0.15, min(5.0, L['ga'] * att_a * def_h))
        if L['n'] >= 30:
            mu = L['gh'] + L['ga']; t = mu + P.get('st', 1.0) * (lh + la - mu); d = P.get('sd', 1.0) * (lh - la)
            out.append((r, max(0.15, (t + d) / 2), max(0.15, (t - d) / 2)))
        # aggiornamento con il risultato (dopo la previsione)
        for s, gf, ga, sf, sa_, egf, ega, esf, esa in ((H, r['hg'], r['ag'], r['hst'], r['ast'], L['gh'] * def_a, L['ga'] * att_a / max(.3, def_h) * def_h, L['sh'], L['sa']),
                                                       (A, r['ag'], r['hg'], r['ast'], r['hst'], L['ga'] * def_h, L['gh'] * att_h / max(.3, def_a) * def_a, L['sa'], L['sh'])):
            days = max(0.0, (r['d'] - s['t']).days); dec = math.exp(-lam * days); s['w'] = s['w'] * dec + 1; s['t'] = r['d']
            g = 1 / s['w']
            opp_d = def_a if s is H else def_h; opp_a = att_a if s is H else att_h
            base_f = L['gh'] if s is H else L['ga']; base_a = L['ga'] if s is H else L['gh']
            ra = gf / max(0.2, base_f * opp_d); rd = ga / max(0.2, base_a * opp_a)
            s['a'] += g * (min(4, ra) - s['a']); s['d'] += g * (min(4, rd) - s['d'])
            if sf is not None and sa_ is not None:
                bsf = L['sh'] if s is H else L['sa']; bsa = L['sa'] if s is H else L['sh']
                s['sa'] += g * (min(4, sf / max(0.5, bsf * opp_d)) - s['sa']); s['sd'] += g * (min(4, sa_ / max(0.5, bsa * opp_a)) - s['sd'])
        a = 0.01; L['gh'] += a * (r['hg'] - L['gh']); L['ga'] += a * (r['ag'] - L['ga']); L['n'] += 1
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


def strip_sets(M, kmax=6):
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
        for k in range(2, 7):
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


def search(tr, t0):
    # 1) ricerca dei parametri SOLO sulle stagioni di addestramento
    base = dict(hl=120, wst=0.4, n0=6.0, carry=0.65, prom_a=0.85, prom_d=1.15)
    best = None
    grid = [dict(base, hl=hl, wst=w, n0=n0) for hl in (60, 120, 240) for w in (0.25, 0.45, 0.65) for n0 in (4.0, 8.0)]
    for P in grid:
        sim, _, _ = simulate(tr, P)
        for rho in (-0.04, -0.09):
            for dr in (1.0, 1.08):
                v = loglik(sim, rho, dr)
                if best is None or v > best[0]: best = (v, P, rho, dr)
    v, P, rho, dr = best
    for carry in (0.5, 0.65, 0.8):
        P2 = dict(P, carry=carry); sim, _, _ = simulate(tr, P2); v2 = loglik(sim, rho, dr)
        if v2 > v: v, P = v2, P2
    bs = None
    for st_ in (0.5, 0.65, 0.8, 1.0):
        for sd_ in (0.85, 1.0, 1.1):
            P2 = dict(P, st=st_, sd=sd_); sm, _, _ = simulate(tr, P2); v2 = loglik(sm, rho, dr)
            if bs is None or v2 > bs[0]: bs = (v2, P2)
    v, P = bs; print('regressione verso la media: totale gol', P['st'], 'divario', P['sd'])
    sim, _, _ = simulate(tr, P); sub = sim[::3]; bu = None
    for sg in (0.0, 0.1, 0.18, 0.26):
        for tu in (0.0, 0.1, 0.2):
            UNC[:] = [sg, tu]; v2 = loglik(sub, rho, dr)
            if bu is None or v2 > bu[0]: bu = (v2, sg, tu)
    UNC[:] = [bu[1], bu[2]]; v = loglik(sim, rho, dr)
    print('incertezza gol attesi (ritmo, divario):', UNC)
    print('parametri', P, 'rho', rho, 'pareggi', dr, 'loglik addestramento %.4f' % v, '%.0fs' % (time.time() - t0))
    return P, rho, dr


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    cache = args[0] if args else os.path.join(ROOT, '.cache_fd')
    os.makedirs(cache, exist_ok=True); t0 = time.time()
    rows = load(cache); print('partite caricate', len(rows), '%.0fs' % (time.time() - t0))
    tr = [r for r in rows if r['ss'] in TRAIN]
    old = None
    try:
        old = json.load(open(os.path.join(ROOT, 'state', 'strisce.json')))
        if time.time() * 1000 - old.get('tsearch', 0) > 24 * 3600e3 or '--full' in sys.argv: old = None
    except Exception: old = None
    if old:  # nelle ore successive si tengono i parametri scelti nel giorno (stagioni di addestramento invariate), si aggiorna tutto il resto
        P, rho, dr = old['P'], old['rho'], old['dr']; UNC[:] = old.get('unc', [0, 0]); tsearch = old['tsearch']
        print('parametri del giorno', P)
    else:
        P, rho, dr = search(tr, t0); tsearch = int(time.time() * 1000)
    simA, _, _ = simulate(rows, P)
    simTr = [x for x in simA if x[0]['ss'] in TRAIN]; simTe = [x for x in simA if x[0]['ss'] not in TRAIN]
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
    for key in ['L2', 'L3', 'L4', 'L5', 'L6', 'D2', 'D3', 'D4']:
        for N in (2, 3, 5, 10, 20):
            ST['%s|%d' % (key, N)] = strips(legs, key, N)
    # taratura finale per l'app: si rifa' su TUTTE le stagioni (continuo), restando verificata sopra
    Cfull = fit_cal2(simA, rho, dr) if useC else {}
    _, T, LG = simulate(rows, P)
    cur = SEASONS[-1]
    lastss = {}
    for r in rows: lastss[(r['lg'], r['h'])] = r['ss']; lastss[(r['lg'], r['a'])] = r['ss']
    teams = {tm: [lg, round(v['a'], 4), round(v['d'], 4), round(v['sa'], 4), round(v['sd'], 4)] for (lg, tm), v in T.items() if lastss.get((lg, tm)) == cur}
    lgs = {lg: [round(L['gh'], 4), round(L['ga'], 4)] for lg, L in LG.items()}
    out = dict(t=int(time.time() * 1000), tsearch=tsearch, partite=len(rows), unc=list(UNC), addestramento=len(simTr), verifica=len(simTe), P=P, rho=rho, dr=dr,
               cal=Cfull, usaTaratura=useC, ll=dict(esatti_senza=e0['ll_exact'], esatti_con=e1['ll_exact'], uno_x_due=E['ll_1x2'], mercato=E['ll_1x2_mkt']),
               rel=E['rel'], strisce=ST, teams=teams, leagues=lgs)
    p = os.path.join(ROOT, 'state', 'strisce.json'); json.dump(out, open(p, 'w'), separators=(',', ':'))
    print('scritto', p, '%.0fs' % (time.time() - t0))
    return out


if __name__ == '__main__':
    o = main()
    for k in ('L2|5', 'L3|5', 'L4|5', 'L5|5', 'L6|5', 'D3|5', 'L4|2', 'L4|3', 'L4|10', 'L6|10', 'L6|20'):
        print(k, o['strisce'][k])
