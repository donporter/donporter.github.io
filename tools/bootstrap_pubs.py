"""One-time: merge CV bib entries, research.html, index.html and the lab site
into publications.bib.  Run once; delete after the conversion is reviewed.

    python3 tools/bootstrap_pubs.py publications.bib report.json
"""
import re, os, glob, html, json, tomllib, difflib, sys

H = os.path.expanduser
SITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/'
LAB = H('~/github/webpage-dev/')
BIB = H('~/grants/bibliography.bib')
CV = H('~/grants/cv/cv.tex')


def text(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<.*?>', '', s, flags=re.S))).strip()


def squash(h):
    return re.sub(r'\s+', ' ', h).strip()


def norm(s):
    s = html.unescape(re.sub(r'<.*?>|\\[a-zA-Z]+|[{}]', '', s, flags=re.S)).lower()
    return re.sub(r'[^a-z0-9]', '', s)


def sim(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


A_RE = re.compile(r'<a\s[^>]*?href="\s*([^"\s]+)[^"]*"[^>]*>(.*?)</a>', re.S)


# ---------------------------------------------------------------- site
def parse_research():
    s = open(SITE + 'research.html').read()
    s = s[s.find('name="publications"'):]
    bounds = [(m.start(), m.group(1)) for m in re.finditer(r'<h3>(.*?)</h3>', s)]
    out = []
    for li in re.finditer(r'<li[^>]*>(.*?)</li>', s, re.S):
        sec = 'main'
        for pos, name in bounds:
            if pos < li.start():
                sec = 'poster' if 'Poster' in name else 'techreport' if 'Technical' in name else 'main'
        m = re.match(r'\s*<b>(.*?)</b>\s*(?:<br\s*/?>)?(.*)', li.group(1), re.S)
        title, rest = text(m.group(1)), m.group(2)
        parts = re.split(r'<br\s*/?>', rest)
        authors_html = parts[0]
        people = [(text(a.group(2)), a.group(1)) for a in A_RE.finditer(authors_html)]
        links, venue, extra = [], None, []
        for p in parts[1:]:
            pt = text(p)
            if not pt:
                continue
            if pt.startswith('(') and pt.endswith(')') and len(pt) < 120 and venue is None and not links:
                links = [(text(a.group(2)), a.group(1)) for a in A_RE.finditer(p)]
            elif venue is None:
                venue = p
            else:
                extra.append(p)
        out.append(dict(section=sec, title=title, people=people,
                        authors=text(authors_html), links=links,
                        venue=text(venue or ''), venue_html=squash(venue or ''),
                        extra_html=[squash(e) for e in extra if text(e)]))
    return out


# ---------------------------------------------------------------- bib
def field(raw, name):
    fm = re.search(r'[\s,{]' + name + r'\s*=\s*', raw, re.I)
    if not fm:
        return None
    p = fm.end()
    if raw[p] == '{':
        d, q = 0, p
        while True:
            d += {'{': 1, '}': -1}.get(raw[q], 0)
            if d == 0:
                break
            q += 1
        return raw[p + 1:q]
    if raw[p] == '"':
        return raw[p + 1:raw.index('"', p + 1)]
    return re.match(r'[^,\s}]+', raw[p:]).group(0)


def parse_bib(src):
    out = {}
    for m in re.finditer(r'@(\w+)\s*\{\s*([^,\s]+)\s*,', src):
        typ, key = m.group(1).lower(), m.group(2)
        if typ in ('comment', 'string', 'preamble'):
            continue
        j, depth = m.end(), 1
        while depth and j < len(src):
            depth += {'{': 1, '}': -1}.get(src[j], 0)
            j += 1
        raw = src[m.start():j]
        out[key] = dict(type=typ, raw=raw, title=field(raw, 'title') or '',
                        year=int((re.findall(r'\d{4}', field(raw, 'year') or '') or [0])[0]))
    return out


def main(out_bib, out_report):
    bib = parse_bib(open(BIB).read())

    cv = open(CV).read()
    full, brief = cv.split('\\else %two page')
    ref_part, other_part = full.split('{Other Publications}')
    keys = lambda s: re.findall(r'^\s*\\mkbib\{([^}]+)\}', s, re.M)
    cvsec = {k: 'refereed' for k in keys(ref_part)}
    cvsec.update({k: 'other' for k in keys(other_part)})
    cvbrief = set(keys(brief.split('\\fi')[0]))

    site = parse_research()

    idx = open(SITE + 'index.html').read()
    idx_sel = idx[idx.find('Selected Publications'):idx.find('<h3>Teaching')]
    selected = []
    for row in re.finditer(r'<b>(.*?)</b>(.*?)(?=<b>|$)', idx_sel, re.S):
        aw = re.search(r'\[([^\]]*(?:Award|Best)[^\]]*)\]', row.group(2))
        venue = re.findall(r">([^<>]*'\d\d[^<>]*)<", row.group(2))
        pdf = re.search(r'href="(pubs/[^"\s]+)', row.group(2))
        selected.append((text(row.group(1)), aw.group(1) if aw else None,
                         text(venue[0]) if venue else None, pdf.group(1) if pdf else None))

    lab = {}
    for f in glob.glob(LAB + 'content/publications/*.md'):
        lab[os.path.basename(f)[:-3]] = tomllib.loads(open(f).read().split('+++')[1])

    OVERRIDE = {'CloudFlow: Cloud-wide policy enforcement using fast VM introspection': 'baig14cloudflow'}

    # Site entries with no CV bib entry yet: (title, year) -> (cv section, new entry)
    NEW = {
        ('Rapid Deployment of Confidential Cloud Applications with Gramine', 2024): ('other', r"""@inproceedings{kowalczyk24acsac,
  author = {Micha{\l} Kowalczyk and Dmitrii Kuvaiskii and Pawe{\l} Marczewski and Borys Pop{\l}awski and Donald E. Porter and Kailun Qin and Chia-Che Tsai and Mona Vij and Isaku Yamahata},
  title = {Rapid Deployment of Confidential Cloud Applications with {G}ramine},
  booktitle = {Cybersecurity Artifacts Competition at the 40th Annual Computer Security Applications Conference (ACSAC '24)},
  address = {Honolulu, HI},
  month = dec,
  year = {2024},
}"""),
        ('Modeling Transactional Memory Workload Performance', 2010): ('other', r"""@misc{porter10ppopp,
  author = {Donald E. Porter and Emmett Witchel},
  title = {Modeling Transactional Memory Workload Performance},
  howpublished = {Poster at the 15th ACM Symposium on Principles and Practice of Parallel Programming (PPoPP '10), Bangalore, India},
  month = jan,
  year = {2010},
}"""),
        ('Operating System Transactions', 2008): ('other', r"""@misc{porter08osdi,
  author = {Donald E. Porter and Indrajit Roy and Emmett Witchel},
  title = {Operating System Transactions},
  howpublished = {Poster at the 8th USENIX Symposium on Operating Systems Design and Implementation (OSDI '08), San Diego, CA},
  month = dec,
  year = {2008},
}"""),
    }
    # Same title, different versions: pick the bib key by the site's venue text.
    VENUE_OVERRIDE = [
        ('Mosaic Pages', 'Top Picks', 'han24mosaic'),
        ('Mosaic Pages', 'ASPLOS', 'gosakan23mosaic'),
        ('Supporting I/O and IPC', 'Real-Time Systems, special issue', 'kim20mc2'),
        ('Supporting I/O and IPC', 'Proceedings of the 26th', 'kim18mc2'),
    ]
    TITLE_FIXES = [
        ('CloudFlow: Enforcing cloud-wide information flow invariants using fast VM introspection',
         'CloudFlow: Cloud-wide Policy Enforcement Using Fast {VM} Introspection'),
        ('Less Preditable', 'Less Predictable'),
        ('The Dose Makes the Poision', 'The Dose Makes the Poison'),
    ]
    # CV-only entries that should also appear on research.html
    ADD_TO_SITE = {'talg25': 'main', 'edmm25': 'main', 'ferdman-jit-kernel-poster': 'poster'}
    claimed, entries = set(), []
    for s in site:
        ys = re.findall(r'(?:19|20)\d\d', s['venue'])
        s['year'] = int(ys[-1]) if ys else 0
        k = OVERRIDE.get(s['title'])
        for prefix, venue_has, key in VENUE_OVERRIDE:
            if s['title'].startswith(prefix) and venue_has in s['venue']:
                k = key
        if not k:
            cands = [(b['year'] == s['year'], sim(s['title'], b['title']), key)
                     for key, b in bib.items() if key in cvsec and key not in claimed]
            cands = sorted(c for c in cands if c[1] > 0.88)
            k = cands[-1][2] if cands else None
        if k:
            claimed.add(k)
        # the bib year is authoritative (site text can mention other years)
        entries.append(dict(site=s, key=k, year=bib[k]['year'] if k else s['year']))
    for k in cvsec:
        if k not in claimed:
            entries.append(dict(site=None, key=k, year=bib[k]['year']))

    # Same title can be several versions (conference + journal), so prefer a
    # lab file from the same year; fall back to another year in a second pass.
    lab_claim = set()
    for same_year_only in (True, False):
        for e in entries:
            if 'lab' in e:
                continue
            t = e['site']['title'] if e['site'] else bib[e['key']]['title']
            cands = []
            for name, d in lab.items():
                if name in lab_claim:
                    continue
                same = int(str(d['date'])[:4]) == e['year']
                if same_year_only and not same:
                    continue
                if sim(t, d['title']) > 0.88 or (t.startswith('CloudFlow') and d['title'].startswith('CloudFlow')):
                    cands.append((sim(t, d['title']), name))
            if cands:
                e['lab'] = max(cands)[1]
                lab_claim.add(e['lab'])

    entries.sort(key=lambda e: -e['year'])  # stable: keeps site order within a year

    AWARD = re.compile(r'award|best paper', re.I)
    blocks, problems = [], []
    for e in entries:
        s, k = e['site'], e['key']
        ex = []
        if s:
            ex.append(('websection', s['section']))
            if s['links']:
                ex.append(('weblinks', '\n'.join(f'{l} = {u}' for l, u in s['links'])))
            if s['venue_html']:
                ex.append(('webvenue', s['venue_html']))
            notes = [x for x in s['extra_html'] if 'also appeared' in x or not AWARD.search(text(x))]
            awards = [text(x).rstrip('.') for x in s['extra_html'] if x not in notes]
            if notes:
                ex.append(('webnote', '\n'.join(notes)))
            if awards:
                ex.append(('award', awards[0]))
        else:
            ex.append(('websection', ADD_TO_SITE.get(k, 'none')))
            labpdf = lab[e['lab']].get('file') if 'lab' in e else None
            if labpdf:  # copied into pubs/ by the bootstrap
                ex.append(('weblinks', f'PDF = pubs/{labpdf}'))
        new = NEW.get((s['title'], e['year'])) if s else None
        if new:
            ex.append(('cv', new[0]))
        title = s['title'] if s else bib[k]['title']
        for t, aw, venue, pdf in selected:
            fold = lambda v: re.sub(r"[\s’']", '', v)
            same_version = fold(venue) in fold(s['venue']) if (s and venue) else \
                bool(s) and any(u == pdf for _, u in s['links'])
            if s and sim(t, title) > 0.95 and same_version:
                ex.append(('selected', 'yes'))
                if aw and not any(n == 'award' for n, _ in ex):
                    ex.append(('award', aw))
        if k in cvsec:
            ex.append(('cv', cvsec[k]))
        if k in cvbrief:
            ex.append(('cvbrief', 'yes'))
        if 'lab' in e:
            d = lab[e['lab']]
            ex.append(('labfile', e['lab']))
            sitepdf = next((os.path.basename(u) for l, u in (s['links'] if s else [])
                            if u.startswith('pubs/') and 'PDF' in l), None)
            if d.get('file') and d['file'] != sitepdf:
                ex.append(('labpdf', d['file']))
            if d.get('project'):
                ex.append(('project', d['project']))
            ex.append(('date', str(d['date'])[:10]))
        for n, v in ex:
            if v.count('{') != v.count('}'):
                problems.append(f'unbalanced braces in {n} of {title}')

        if k:
            raw = bib[k]['raw'].rstrip()
            for old, fixed in TITLE_FIXES:
                raw = raw.replace(old, fixed)
            assert raw.endswith('}')
            head = raw[:-1].rstrip()
            if not head.endswith(','):
                head += ','
        elif new:
            head = new[1][:-1].rstrip()
        else:
            head = '@misc{TODO-' + norm(title)[:20] + ',\n  title = {' + title + '},\n  author = {' + \
                   s['authors'] + '},\n  year = {' + str(e['year']) + '},'
            problems.append(f'needs a real bib entry: {title}')
        lines = [head]
        for n, v in ex:
            v = v.replace('\n', '\n' + ' ' * (len(n) + 6))
            lines.append(f'  {n} = {{{v}}},')
        blocks.append('\n'.join(lines) + '\n}\n')
        e['title'] = title

    header = open(os.path.join(os.path.dirname(__file__), 'bib_header.txt')).read()
    with open(out_bib, 'w') as f:
        f.write(header + '\n' + '\n'.join(blocks))

    report = dict(
        unmatched_lab=sorted(set(lab) - lab_claim),
        site_without_cv=[e['title'] for e in entries if e['site'] and not e['key']],
        cv_only=[e['key'] for e in entries if not e['site']],
        problems=problems,
        matches=[(e['key'], e.get('lab'), e['title'][:70]) for e in entries])
    json.dump(report, open(out_report, 'w'), indent=1)
    for k in ('unmatched_lab', 'site_without_cv', 'cv_only', 'problems'):
        print(k, report[k])
    print('entries:', len(entries), 'selected on index:', len(selected))


def seed_coauthors(out_json):
    """name -> homepage, from links on our pages, then the lab's people data."""
    people = {}
    for entry in parse_research():  # only links in author lines
        for name, url in entry['people']:
            people.setdefault(name, url)
    lab = json.load(open(LAB + 'data/people.json'))
    for p in lab:
        if p.get('website'):
            people.setdefault(p['name'], p['website'])
    for f in glob.glob(LAB + 'content/people/*.md'):
        fm = open(f).read().split('+++')
        if len(fm) < 3:
            continue
        try:
            d = tomllib.loads(fm[1])
        except tomllib.TOMLDecodeError:
            continue
        if d.get('name') and d.get('website'):
            people.setdefault(d['name'], d['website'])
    people.pop('Donald E. Porter', None)
    json.dump(dict(sorted(people.items())), open(out_json, 'w'), indent=1, ensure_ascii=False)
    print(len(people), 'coauthor links ->', out_json)


if __name__ == '__main__':
    if sys.argv[1] == '--coauthors':
        seed_coauthors(sys.argv[2])
    else:
        main(*sys.argv[1:3])
