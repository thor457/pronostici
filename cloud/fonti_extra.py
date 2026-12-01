"""Fonti aggiuntive per assenze e formazioni, lette dal cloud (dove il telefono non arriva per i blocchi dei siti):
- Transfermarkt: infortunati per campionato (giocatore, squadra, ruolo, infortunio, rientro). Ogni pagina e' accettata solo se il titolo
  corrisponde al campionato atteso; richieste una alla volta con pause (il sito blocca le raffiche con 405).
- LiveScore (API pubblica dell'app): formazione per partita e elenco infortunati/squalificati con motivo e rientro.
Provate e scartate il 1/12/2026 perche' bloccano il cloud (403): SofaScore, WhoScored, FBref, FootyStats, Forebet, Squawka, Kicker, worldfootball.
Uso: collect(eventi) -> {id_evento_app: {t, tm:{home,away}, ls:{...}}}
"""
import html, json, re, sys, time, urllib.request, datetime as dt
sys.path.insert(0, __import__('os').path.dirname(__file__))
from fotmob_web import same, nrm

UA = {'User-Agent': 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36', 'Accept-Language': 'en-GB,en;q=0.9'}
# codice football-data -> (codice Transfermarkt, testo che deve comparire nel titolo della pagina)
TM = {'E0': ('GB1', 'Premier League'), 'E1': ('GB2', 'Championship'), 'E2': ('GB3', 'League One'), 'E3': ('GB4', 'League Two'), 'EC': ('CNAT', 'National League'),
      'I1': ('IT1', 'Serie A'), 'I2': ('IT2', 'Serie B'), 'SP1': ('ES1', 'LaLiga'), 'SP2': ('ES2', 'LaLiga2'), 'D1': ('L1', 'Bundesliga'), 'D2': ('L2', '2. Bundesliga'),
      'F1': ('FR1', 'Ligue 1'), 'F2': ('FR2', 'Ligue 2'), 'N1': ('NL1', 'Eredivisie'), 'B1': ('BE1', 'Pro League'), 'P1': ('PO1', 'Liga Portugal'), 'T1': ('TR1', 'Lig'),
      'G1': ('GR1', 'Super League 1'), 'SC0': ('SC1', 'Premiership'), 'SC1': ('SC2', 'Championship'), 'SC2': ('SC3', 'League One'), 'SC3': ('SC4', 'League Two'),
      'BRA': ('BRA1', 'rie A'), 'USA': ('MLS1', 'Major League Soccer'), 'MEX': ('MEX1', 'Liga MX'), 'JPN': ('JAP1', 'J1'), 'NOR': ('NO1', 'Eliteserien'),
      'SWE': ('SE1', 'Allsvenskan'), 'DNK': ('DK1', 'Superliga'), 'POL': ('PL1', 'Ekstraklasa'), 'ROU': ('RO1', 'SuperLiga'), 'AUT': ('A1', 'Bundesliga'),
      'SWZ': ('C1', 'Super League'), 'IRL': ('IR1', 'Premier Division'), 'FIN': ('FI1', 'Veikkausliiga')}
# Argentina e Cina esclusi: il codice provato (AR1N) porta a un campionato vecchio ("- 23/24"); meglio nessun dato che un dato sbagliato
LAST = {}


def get(url, tries=4, wait=2.5):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read().decode('utf-8', 'ignore')
        except Exception as e:
            if '404' in str(e): return None
            time.sleep(wait * (k + 1) * (4 if '405' in str(e) or '429' in str(e) else 1))
    return None


def tm_injuries(lg):
    code, must = TM[lg]
    t = get('https://www.transfermarkt.co.uk/x/verletztespieler/wettbewerb/' + code)
    if not t: return None
    ti = html.unescape((re.search(r'<title>(.*?)</title>', t, re.S) or [None, ''])[1])
    if must.lower() not in ti.lower() or 'injured' not in ti.lower(): return None  # pagina non del campionato atteso: scartata
    out = []
    body = t
    for r in re.split(r'<tr class="(?:odd|even)">', body)[1:]:  # le righe contengono tabelle annidate: si divide per inizio riga, non per </tr>
        ttl = [html.unescape(x) for x in re.findall(r'title="([^"]+)"', r)]
        cells = [html.unescape(re.sub(r'<[^>]+>', ' ', c)).strip() for c in re.findall(r'<td[^>]*>(.*?)</td>', r, re.S)]
        cells = [re.sub(r'\s+', ' ', c) for c in cells if c and c.strip()]
        if len(ttl) < 2: continue
        name, club = ttl[0], next((x for x in ttl[1:] if x != ttl[0]), None)
        inj = next((c for c in cells if re.search(r'injur|strain|fracture|knock|surgery|ligament|tear|problem|illness|ill|bruise|muscle|rupture|sprain|fitness|unknown', c, re.I)), '')
        ret = next((c for c in cells if re.match(r'^\d{2}/\d{2}/\d{4}$', c) or re.match(r'^(unknown|\?)$', c, re.I)), '')
        out.append(dict(name=name, club=club, injury=inj, ret=ret))
    return out


def ls_day(d):
    t = get('https://prod-cdn-public-api.livescore.com/v1/api/app/date/soccer/%s/1?MD=1' % d.strftime('%Y%m%d'), wait=1)
    if not t: return []
    try: D = json.loads(t)
    except Exception: return []
    out = []
    for st in D.get('Stages', []):
        for e in st.get('Events', []):
            try: out.append(dict(eid=e['Eid'], h=e['T1'][0]['Nm'], a=e['T2'][0]['Nm'], esd=str(e.get('Esd')), comp=(st.get('Snm') or '') + ' ' + (st.get('Cnm') or '')))
            except Exception: pass
    return out


def ls_lineups(eid):
    t = get('https://prod-cdn-public-api.livescore.com/v1/api/app/lineups/soccer/%s' % eid, wait=1)
    if not t: return None
    try: X = json.loads(t)
    except Exception: return None
    res = {}
    for T in X.get('Lu', []):
        side = 'home' if T.get('Tnb') == 1 else 'away'
        xi = [(p.get('Fn', '') + ' ' + p.get('Ln', '')).strip() for p in T.get('Ps', []) if p.get('Pos') in (1, 2, 3, 4)]
        out = [dict(name=(p.get('Fn', '') + ' ' + p.get('Ln', '')).strip(), why=p.get('Rs') or '', ret=p.get('RtonS') or '') for p in T.get('IS', [])]
        res[side] = dict(xi=xi, out=out)
    return res


def collect(evs):
    """evs: [{id, home, away, date, fl}] -> {id: dati}. Transfermarkt per campionato (una pagina per campionato), LiveScore per partita."""
    t0 = time.time(); out = {}
    need = sorted({e['fl'] for e in evs if e.get('fl') in TM})
    TMI = {}
    for lg in need:
        TMI[lg] = tm_injuries(lg); time.sleep(2.5)
    days = sorted({e['date'][:10] for e in evs if e.get('date')})
    LS = []
    for d in days:
        try: LS += ls_day(dt.date.fromisoformat(d))
        except Exception: pass
    for e in evs:
        o = {'t': int(time.time() * 1000)}
        L = TMI.get(e.get('fl'))
        if L is not None:
            o['tm'] = {'home': [x for x in L if x['club'] and same(x['club'], e['home'])], 'away': [x for x in L if x['club'] and same(x['club'], e['away'])], 'src': 'Transfermarkt ' + TM[e['fl']][0]}
        try: kt = dt.datetime.fromisoformat(e['date'].replace('Z', '+00:00'))
        except Exception: kt = None
        hit = None
        for x in LS:
            try: xt = dt.datetime.strptime(x['esd'][:12], '%Y%m%d%H%M').replace(tzinfo=dt.timezone(dt.timedelta(hours=1)))  # orari LiveScore in ora italiana (verificato: 21:00 Coventry-Ipswich)
            except Exception: continue
            if kt and abs((xt - kt).total_seconds()) > 3 * 3600: continue
            if same(x['h'], e['home']) and same(x['a'], e['away']): hit = x; break
        if hit:
            lu = ls_lineups(hit['eid'])
            if lu: o['ls'] = dict(lu, eid=hit['eid'], src='LiveScore')
        if 'tm' in o or 'ls' in o: out[e['id']] = o
    LAST.update(dict(campionati_tm=len(need), tm_ok=sum(1 for v in TMI.values() if v is not None), tm_scartati=[k for k, v in TMI.items() if v is None], partite_ls=len(LS), secondi=round(time.time() - t0)))
    return out


if __name__ == '__main__':
    r = collect([dict(id='x', home=sys.argv[1], away=sys.argv[2], date=sys.argv[4] if len(sys.argv) > 4 else dt.datetime.now(dt.timezone.utc).isoformat(), fl=sys.argv[3])])
    print(json.dumps(r, ensure_ascii=False, indent=1)[:3000]); print(LAST)
