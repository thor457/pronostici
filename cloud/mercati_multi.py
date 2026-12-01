"""Mercati multiesito di risultato esatto come li offre DAZN Bet (dalle schermate del 1/12/2026).
Ogni mercato e' una partizione: per ogni partita si gioca UN solo esito. 'ALTRO' = tutti i punteggi non elencati in quel mercato.
"""
import json

def P(s):
    return [tuple(int(x) for x in t.replace(':', '-').split('-')) for t in s.replace(',', '/').split('/') if t.strip() and t.strip() != 'ALTRO']

MARKETS = {
    'R.Es.Multiplo': ['1:0,2:0,3:0', '0:1,0:2,0:3', '4:0,5:0,6:0', '0:4,0:5,0:6', '2:1,3:1,4:1', '1:2,1:3,1:4', '3:2,4:2,4:3,5:1', '2:3,2:4,3:4,1:5', '1+Altr', '2+Altr', 'X'],
    'MultiEsiti 1': ['0-0/1-1', '2-2/3-3/4-4', '1-0/2-0/2-1', '0-1/0-2/1-2', '3-0/3-1/3-2', '0-3/1-3/2-3', '4-1/4-2/4-3', '1-4/2-4/3-4', '4-0/0-4/ALTRO'],
    'MultiEsiti 2': ['0-0/1-0', '2-0/3-0', '1-1/2-1', '3-1/3-2/2-2', '4-0/4-1', '4-2/4-3', '0-1/0-2', '1-2/0-3', '1-3/2-3', '0-4/1-4', '2-4/3-4', '3-3/4-4/ALTRO'],
    'MultiEsiti 3': ['0-0/0-1', '0-2/0-3', '1-1/1-2', '1-3/2-3/2-2', '0-4/3-4', '1-4/2-4', '1-0/2-0', '3-0/2-1', '3-1/3-2', '4-0/4-3', '4-1/4-2', '3-3/4-4/ALTRO'],
    'MultiEsiti 4': ['0-0/1-1/0-1/1-0', '2-0/2-1/3-0/3-1', '0-2/1-2/0-3/1-3', '2-2/2-3/3-2/3-3', '4-0/4-1/4-2/4-3', '0-4/1-4/2-4/3-4', '4-4/ALTRO'],
    'MultiEsiti 5': ['0-0/1-0/0-1', '2-0/3-0/4-0', '0-2/0-3/0-4', '1-1/2-1/1-2/2-2', '3-1/3-2/4-1/4-2', '1-3/2-3/1-4/2-4', '3-3/4-3/3-4/4-4/ALTRO'],
}


def outcomes():
    """Lista di (mercato, etichetta, funzione punteggio->bool). Verifica che ogni mercato sia una partizione."""
    out = []
    for m, L in MARKETS.items():
        listed = set()
        for lab in L:
            if lab not in ('1+Altr', '2+Altr', 'X'): listed |= set(P(lab))
        for lab in L:
            if lab == 'X': f = (lambda i, j: i == j)
            elif lab in ('1+Altr', '2+Altr'):
                sgn = 1 if lab[0] == '1' else -1
                f = (lambda i, j, s=sgn, ls=frozenset(listed): (i - j) * s > 0 and (i, j) not in ls)
            elif 'ALTRO' in lab:
                own = frozenset(P(lab)); f = (lambda i, j, o=own, ls=frozenset(listed): (i, j) in o or (i, j) not in ls)
            else:
                own = frozenset(P(lab)); f = (lambda i, j, o=own: (i, j) in o)
            out.append((m, lab, f))
    for m in MARKETS:  # controllo: ogni punteggio cade in uno e un solo esito del mercato
        for i in range(10):
            for j in range(10):
                n = sum(1 for mm, lab, f in out if mm == m and f(i, j))
                assert n == 1, (m, i, j, n)
    return out


def export_js():
    return json.dumps(MARKETS, ensure_ascii=False)


if __name__ == '__main__':
    o = outcomes(); print(len(o), 'esiti in', len(MARKETS), 'mercati: partizioni verificate')
