"""Storico risultati per i campionati che football-data non copre: Eerste Divisie da ESPN (dal 2021), Serie C (gironi A, B, C) da LiveScore (solo la stagione in corso: LiveScore non tiene le stagioni vecchie; ESPN non ha la Serie C).
Solo partite finite nei 90 minuti (STATUS_FULL_TIME), un giorno per richiesta, con cache su disco (i giorni passati non cambiano)."""
import json, os, subprocess, datetime as dt
from concurrent.futures import ThreadPoolExecutor
LEAGUES = {'NED2': 'ned.2'}
LS_FROM = dt.date(2026, 7, 15)
START = dt.date(2021, 7, 15)
LAST = {}

def _day(slug, d, cache):
    p = os.path.join(cache, 'espn_%s_%s.json' % (slug, d.strftime('%Y%m%d')))
    old = d < dt.date.today() - dt.timedelta(days=3)
    if os.path.exists(p) and old:
        try: return json.load(open(p))
        except Exception: pass
    url = 'https://site.api.espn.com/apis/site/v2/sports/soccer/%s/scoreboard?dates=%s' % (slug, d.strftime('%Y%m%d'))
    for _ in range(3):
        r = subprocess.run(['curl', '-s', '--compressed', '-m', '25', url], capture_output=True)
        try:
            j = json.loads(r.stdout)
            out = []
            for e in j.get('events', []):
                st = e.get('status', {}).get('type', {})
                if st.get('name') != 'STATUS_FULL_TIME': continue  # niente supplementari, rigori, rinvii
                c = e['competitions'][0]['competitors']
                h = [x for x in c if x['homeAway'] == 'home'][0]; a = [x for x in c if x['homeAway'] == 'away'][0]
                out.append([e['date'], h['team']['displayName'], a['team']['displayName'], int(h['score']), int(a['score'])])
            json.dump(out, open(p, 'w'))
            return out
        except Exception:
            continue
    return []

def rows(cache, season_of):
    R = []
    days = [START + dt.timedelta(days=i) for i in range((dt.date.today() - START).days)]
    for code, slug in LEAGUES.items():
        with ThreadPoolExecutor(16) as ex:
            res = list(ex.map(lambda d: _day(slug, d, cache), days))
        n = 0
        for L in res:
            for date, h, a, hg, ag in L:
                d = dt.datetime.strptime(date[:10], '%Y-%m-%d')
                if not (0 <= hg <= 12 and 0 <= ag <= 12): continue
                R.append(dict(lg=code, ss=season_of(d), d=d, h=h.strip(), a=a.strip(), hg=hg, ag=ag, hst=None, ast=None, hs=None, as_=None, odds=None)); n += 1
        LAST[code] = n
    return R


def _ls_day(d, cache):
    p = os.path.join(cache, 'ls_%s.json' % d.strftime('%Y%m%d'))
    if os.path.exists(p) and d < dt.date.today() - dt.timedelta(days=3):
        try: return json.load(open(p))
        except Exception: pass
    url = 'https://prod-cdn-public-api.livescore.com/v1/api/app/date/soccer/%s/1?MD=1' % d.strftime('%Y%m%d')
    for _ in range(3):
        r = subprocess.run(['curl', '-s', '--compressed', '-m', '25', url], capture_output=True)
        try:
            D = json.loads(r.stdout); out = []
            for st in D.get('Stages', []):
                if st.get('Cnm') != 'Italy' or not str(st.get('Snm', '')).startswith('Serie C: Group'): continue
                for e in st.get('Events', []):
                    if e.get('Eps') != 'FT': continue  # solo finite nei 90' (AET, AP, rinvii esclusi)
                    out.append([str(e.get('Esd')), e['T1'][0]['Nm'], e['T2'][0]['Nm'], int(e['Tr1']), int(e['Tr2'])])
            json.dump(out, open(p, 'w')); return out
        except Exception: continue
    return []

def rows_ls(cache, season_of):
    days = [LS_FROM + dt.timedelta(days=i) for i in range((dt.date.today() - LS_FROM).days)]
    with ThreadPoolExecutor(8) as ex: res = list(ex.map(lambda d: _ls_day(d, cache), days))
    R = []
    for L in res:
        for esd, h, a, hg, ag in L:
            d = dt.datetime.strptime(esd[:8], '%Y%m%d')
            if 0 <= hg <= 12 and 0 <= ag <= 12: R.append(dict(lg='ITA3', ss=season_of(d), d=d, h=h.strip(), a=a.strip(), hg=hg, ag=ag, hst=None, ast=None, hs=None, as_=None, odds=None))
    LAST['ITA3'] = len(R); return R
