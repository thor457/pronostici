"""FotMob dalle pagine web (senza la firma che dal 2026 l'API pretende: l'API risponde 401).
Per ogni partita: formazione (probabile o ufficiale, con la fonte), indisponibili di entrambe le squadre con tipo e rientro previsto,
stato della partita. Codici dei campionati verificati per nome e nazione il 1/12/2026.
Uso dal cloud: collect(eventi_app) -> {id_evento_app: dati}; da riga di comando: python3 cloud/fotmob_web.py "Casa" "Ospite" CODICE_LEGA
"""
import json, re, sys, time, unicodedata, urllib.request, concurrent.futures as cf, datetime as dt

LG = {'E0': 47, 'E1': 48, 'E2': 108, 'E3': 109, 'EC': 117, 'I1': 55, 'I2': 86, 'SP1': 87, 'SP2': 140, 'D1': 54, 'D2': 146, 'F1': 53, 'F2': 110,
      'N1': 57, 'B1': 40, 'P1': 61, 'T1': 71, 'G1': 135, 'SC0': 64, 'SC1': 123, 'SC2': 124, 'SC3': 125, 'BRA': 268, 'ARG': 112, 'USA': 130,
      'MEX': 230, 'JPN': 223, 'NOR': 59, 'SWE': 67, 'DNK': 46, 'POL': 196, 'ROU': 189, 'AUT': 38, 'SWZ': 69, 'IRL': 126, 'CHN': 120, 'FIN': 51}
ALIAS = [(r'^bayern (munchen|munich)$', 'bayern munich'), (r'^hertha( bsc| berlin)?$', 'hertha'), (r'^(1 )?(fc )?(koln|cologne)$', 'koln'), (r'^internazionale( milano)?$|^inter( milan)?$', 'inter'),
         (r'^(borussia )?(monchengladbach|m gladbach)$', 'monchengladbach'), (r'^(1 )?(fc )?nurnberg$|^nuremberg$', 'nurnberg'), (r'^(sv )?werder bremen$', 'werder'), (r'^(vfb )?stuttgart$', 'stuttgart'),
         (r'^(sg )?dynamo dresden$|^dresden$', 'dresden'), (r'^(tsg )?(1899 )?hoffenheim$', 'hoffenheim'), (r'^(1 )?(fsv )?mainz( 05)?$', 'mainz'), (r'^(sc )?freiburg$', 'freiburg'),
         (r'^atletico( de)? madrid$|^atl madrid$', 'atletico madrid'), (r'^ac milan$|^milan$', 'milan'), (r'^as roma$|^roma$', 'roma'), (r'^ss lazio$|^lazio$', 'lazio'), (r'^ssc napoli$|^napoli$', 'napoli')]
LAST = {}
UA = {'User-Agent': 'Mozilla/5.0 (Linux; Android 13) Chrome/120 Mobile', 'Accept-Language': 'en-GB,en;q=0.8'}
GENP = r'(deportivo|real|club|sporting|racing|cd|ud|sd|rcd|ca|cf|fk|sk|nk|ks|rs|sv|vfl|vfb|tsg|ssc|ac|as|us|ss)+'
GEN = r'(city|town|united|utd|county|athletic|rovers|albion|wanderers|alexandra|argyle|stanley|hotspur|fc|afc|cf|sc|club|sport|calcio|ac|ec|fk|if|bk|ff|sk|sv|\d+)*'


def page(path, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request('https://www.fotmob.com' + path, headers=UA)
            t = urllib.request.urlopen(req, timeout=40).read().decode('utf-8', 'ignore')
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
            if m: return json.loads(m.group(1))['props']['pageProps']
        except Exception:
            pass
        time.sleep(1.5 * (k + 1))
    return None


def nrm(n):
    x = unicodedata.normalize('NFD', str(n or '').replace('ø', 'o').replace('æ', 'ae').replace('ß', 'ss')).encode('ascii', 'ignore').decode().lower()
    x = re.sub(r'[^a-z0-9 ]', ' ', x)
    for r0, v0 in ALIAS: x = re.sub(r0, v0, x.strip())
    x = re.sub(r'^(fc|afc|cf|sc|cd|ud|sd|rc|ac|as|ss|us|sv|vfl|vfb|tsv|tsg|spvgg|1 fc|ogc|aj|ado|pec|nec|rs|real club|club)\s+(?=\w{3})', '', x.strip())
    return re.sub(r'[^a-z0-9]', '', x)


def same(a, b):
    """Stessa squadra: nome uguale, oppure uno e' il prefisso dell'altro e il resto e' solo una parola generica (City, FC, anno...)."""
    a, b = nrm(a), nrm(b)
    if not a or not b: return False
    if a == b: return True
    s, l = (a, b) if len(a) <= len(b) else (b, a)
    if len(s) >= 4 and l.startswith(s) and re.fullmatch(GEN, l[len(s):]) is not None: return True
    return len(s) >= 5 and l.endswith(s) and re.fullmatch(GENP, l[:-len(s)]) is not None  # «Deportivo Alavés» = «Alavés»


def fixtures(lid):
    pp = page('/leagues/%d/fixtures/x' % lid)
    if not pp: return []
    out = []
    for m in (pp.get('fixtures') or {}).get('allMatches', []) or []:
        st = m.get('status') or {}
        out.append(dict(id=str(m.get('id')), url=m.get('pageUrl'), h=(m.get('home') or {}).get('name'), a=(m.get('away') or {}).get('name'),
                        hid=str((m.get('home') or {}).get('id')), aid=str((m.get('away') or {}).get('id')), utc=st.get('utcTime'),
                        teams={(x.get('name') or '') for x in [] }))
    # nomi lunghi delle squadre dalla classifica (le partite usano spesso i nomi corti)
    long = {}
    try:
        for t in json.dumps(pp.get('table') or []).split('{"name": ')[1:]:
            mm = re.match(r'"([^"]+)", "shortName": "([^"]*)", "id": (\d+)', t)
            if mm: long[mm.group(3)] = [mm.group(1), mm.group(2)]
    except Exception: pass
    for f in out: f['hn'] = long.get(f['hid'], [f['h']]); f['an'] = long.get(f['aid'], [f['a']])
    return out


def match(url):
    pp = page(url.split('#')[0])
    if not pp: return None
    c = pp.get('content') or {}; lu = c.get('lineup') or {}; h = pp.get('header') or {}
    def side(T):
        T = T or {}
        return dict(name=T.get('name'), formation=T.get('formation'),
                    xi=[(p.get('name'), (p.get('positionId') or p.get('usualPlayingPositionId'))) for p in (T.get('starters') or [])],
                    out=[dict(name=u.get('name'), type=(u.get('unavailability') or {}).get('type'), ret=(u.get('unavailability') or {}).get('expectedReturn')) for u in (T.get('unavailable') or [])])
    st = h.get('status') or {}
    H, A = side(lu.get('homeTeam')), side(lu.get('awayTeam')); tp = lu.get('lineupType') or ''
    return dict(t=int(time.time() * 1000), src='FotMob (pagina web)', url='https://www.fotmob.com' + url.split('#')[0], tipo=lu.get('lineupType'), fonte_xi=lu.get('source'),
                confermata=tp in ('standard', 'confirmed') and len(H['xi']) >= 11 and len(A['xi']) >= 11, assenze_valide=tp in ('standard', 'confirmed', 'predicted'), home=H, away=A,
                utc=st.get('utcTime'), annullata=bool(st.get('cancelled')))


CUPLG = [(r'copa del rey', 138), (r'coppa italia', 141), (r'fa cup', 132), (r'efl cup|carabao|league cup', 133), (r'pokal|dfb', 209), (r'coupe de france', 134),
         (r'knvb|beker', 235), (r'ta[cç]a de portugal|taca', 186), (r'scottish cup', 137)]  # codici FotMob verificati per nome il 1/12/2026


def loose(a, b):
    """Solo per le coppe, insieme a orario identico e altra squadra esatta: nomi con almeno 5 lettere iniziali in comune o uno contenuto nell'altro."""
    a, b = nrm(a), nrm(b)
    return bool(a and b) and (a in b or b in a or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5]))


def collect(evs):
    """evs: [{id, home, away, date(ISO), fl(codice football-data o None), cup(bool)}] -> {id: dati}"""
    for e in evs:
        if e.get('cup'):
            txt = (e.get('lgName') or '') + ' ' + (e.get('league') or '')
            e['cupid'] = next((cid for rx, cid in CUPLG if re.search(rx, txt, re.I)), None)
    need = sorted({e['fl'] for e in evs if e.get('fl') in LG})
    cupn = sorted({e['cupid'] for e in evs if e.get('cupid')})
    FX = {}
    with cf.ThreadPoolExecutor(4) as ex:
        for lg, L in zip(need, ex.map(lambda l: fixtures(LG[l]), need)): FX[lg] = L
        for cid, L in zip(cupn, ex.map(fixtures, cupn)): FX['cup%d' % cid] = L
    for k in [k for k, L in FX.items() if not L]:  # secondo giro, una alla volta, per le pagine che non hanno risposto
        time.sleep(2); FX[k] = fixtures(LG[k]) if k in LG else fixtures(int(k[3:]))
    global LAST; LAST = {'calendari': len(FX), 'vuoti': [k for k, L in FX.items() if not L]}
    allfx = [f for L in FX.values() for f in L]
    todo = []
    for e in evs:
        try: kt = dt.datetime.fromisoformat(e['date'].replace('Z', '+00:00'))
        except Exception: continue
        cup = bool(e.get('cup') and e.get('cupid'))
        cand = (FX.get('cup%d' % e['cupid'], []) if cup else []) + (FX.get(e.get('fl')) or [])
        hit = None
        for f in cand:
            try: ft = dt.datetime.fromisoformat((f['utc'] or '').replace('Z', '+00:00'))
            except Exception: continue
            dts = abs((ft - kt).total_seconds())
            if dts > 3 * 3600: continue
            sh = any(same(n, e['home']) for n in f['hn'] + [f['h']]); sa = any(same(n, e['away']) for n in f['an'] + [f['a']])
            if sh and sa: hit = f; break
            if cup and dts <= 900 and (sh or sa): hit = f; break  # in coppa una squadra non gioca due partite alla stessa ora: orario identico + altra squadra esatta = stessa partita
        if hit: todo.append((e['id'], hit))
    out = {}
    with cf.ThreadPoolExecutor(4) as ex:
        for (eid, f), m in zip(todo, ex.map(lambda x: match(x[1]['url']), todo)):
            if m and m['home']['name'] and m['away']['name']: m['fmid'] = f['id']; out[eid] = m
    return out


if __name__ == '__main__':
    h, a, lg = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    r = collect([dict(id='x', home=h, away=a, date=sys.argv[4] if len(sys.argv) > 4 else now, fl=lg if lg in LG else None, cup=lg not in LG, league='', lgName=sys.argv[5] if len(sys.argv) > 5 else '')])
    print(json.dumps(r, ensure_ascii=False, indent=1)[:4000])
