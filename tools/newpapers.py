#!/usr/bin/env python3
"""Find papers missing from publications.bib and add draft entries for them.

    python3 tools/newpapers.py check          list works on OpenAlex (by ORCID iD)
                                              that publications.bib lacks
    python3 tools/newpapers.py add DOI...     add a draft entry for each DOI
                                              (metadata from doi.org)
    python3 tools/newpapers.py update [--summary FILE]
                                              add every missing work, regenerate
                                              the pages, and write a Markdown
                                              summary (for the weekly pull request)

A work counts as present if its DOI appears in an entry (doi field, url or a
weblink) or an entry has nearly the same title within a year.  Works that are
not publications, or not yours, go in tools/new-papers-ignore.txt.

Draft entries are marked with a "% Draft added by tools/newpapers.py" comment
above them: check the authors, title, venue and the web/CV fields, then delete
the comment.  Pure standard library.
"""
import datetime
import difflib
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pubs  # noqa: E402

ORCID = '0000-0002-9804-0857'
IGNORE = os.path.join(pubs.ROOT, 'tools', 'new-papers-ignore.txt')
USER_AGENT = 'publications-script/1.0'
# OpenAlex types that are never publications.
SKIP_TYPES = {'paratext', 'other', 'erratum', 'retraction', 'peer-review', 'grant'}
DOI_RE = re.compile(r'10\.\d{4,9}/[^\s"<>{}?&#]+', re.I)


def fetch_json(url, accept='application/json'):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': accept})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def norm_doi(d):
    d = urllib.parse.unquote(d or '').lower()
    d = re.sub(r'^(https?://)?(dx\.)?doi\.org/', '', d)
    return d.rstrip('.,;)/')


def norm_title(t):
    return re.sub(r'[^a-z0-9]', '', pubs.latex_text(t or '').lower())


# ------------------------------------------------------------------ OpenAlex
def openalex_works(orcid=ORCID):
    """All works for the ORCID iD.  One page (200) covers it; OpenAlex wants an
    API key ($OPENALEX_API_KEY) to follow its cursor past the first page."""
    works, cursor, per_page = [], '*', 200
    key = os.environ.get('OPENALEX_API_KEY')
    while cursor:
        q = {'filter': f'author.orcid:{orcid}', 'per-page': per_page, 'cursor': cursor,
             'select': 'id,doi,title,publication_year,type,primary_location'}
        if key:
            q['api_key'] = key
        page = fetch_json(f'https://api.openalex.org/works?{urllib.parse.urlencode(q)}')
        works += page['results']
        cursor = page['meta'].get('next_cursor') if len(page['results']) == per_page else None
        if cursor and not key:
            sys.exit('more than one page of works on OpenAlex: set OPENALEX_API_KEY')
    return works


def ignored():
    """DOIs and OpenAlex ids (W...) listed in the ignore file."""
    ids = set()
    if os.path.exists(IGNORE):
        for line in open(IGNORE, encoding='utf-8'):
            word = line.split('#', 1)[0].strip()
            if word:
                ids.add(norm_doi(word) if word.startswith('10.') else word.upper())
    return ids


def entry_dois(e):
    found = {norm_doi(e['doi'])} if e.get('doi') else set()
    for field in ('url', 'weblinks', 'webvenue', 'conflink'):
        found |= {norm_doi(m) for m in DOI_RE.findall(e.get(field, ''))}
    return found


def missing(entries, works):
    """(missing works, works matched only by title) against the bib entries."""
    dois = set().union(*(entry_dois(e) for e in entries))
    titles = [(norm_title(e['title']), int(e['year'])) for e in entries if e.get('year', '').isdigit()]
    skip = ignored()
    out, by_title = [], []
    for w in works:
        doi, wid = norm_doi(w.get('doi')), w['id'].rsplit('/', 1)[-1].upper()
        if w.get('type') in SKIP_TYPES or wid in skip or (doi and doi in skip):
            continue
        if doi and doi in dois:
            continue
        t, y = norm_title(w.get('title')), w.get('publication_year') or 0
        # A poster or demo shares its paper's title: require an exact match.
        fuzzy = not re.search(r'\b(poster|demo)\b', w.get('title') or '', re.I)
        close = [bt for bt, by in titles if abs(by - y) <= 1 and t and
                 (bt == t or fuzzy and difflib.SequenceMatcher(None, bt, t).ratio() >= 0.88)]
        if close:
            if close[0] != t:
                by_title.append(w)
            continue
        out.append(w)
    return out, by_title


def describe(w):
    src = ((w.get('primary_location') or {}).get('source') or {}).get('display_name') or '?'
    doi = norm_doi(w.get('doi')) or w['id'].rsplit('/', 1)[-1]
    return f'{w.get("publication_year")}  {doi}  {w.get("title")}  [{src}; {w.get("type")}]'


# ------------------------------------------------------------------ doi.org -> BibTeX
UNACCENT = {v: k for k, v in pubs.ACCENTS.items()}
UNSYMBOL = {v: k for k, v in pubs.SYMBOLS.items() if not v.isascii()}


def to_latex(s):
    """Unicode -> BibTeX-safe ASCII: é -> {\\'e}, ł -> {\\l}."""
    out = []
    for ch in unicodedata.normalize('NFD', s):
        if ch in UNACCENT and out:
            out.append(f'{{\\{UNACCENT[ch]}{{{out.pop()}}}}}')  # é -> {\'{e}}
        elif unicodedata.normalize('NFC', ch) in UNSYMBOL:
            out.append(f'{{\\{UNSYMBOL[unicodedata.normalize("NFC", ch)]}}}')
        else:
            out.append({'–': '--', '—': '---', '’': "'", '‘': '`', '“': '``', '”': "''",
                        '&': '\\&', '%': '\\%', '#': '\\#', '_': '\\_', '$': '\\$'}.get(ch, ch))
    return ''.join(out)


def protect_title(t):
    """Brace words that BibTeX styles must not lowercase: VM, MobiSys, B-Trees."""
    t = re.sub(r'<[^>]+>', '', t)  # Crossref sometimes has <i>...</i>
    return re.sub(r'\b([A-Za-z]*[A-Z][A-Za-z]*[A-Z0-9][A-Za-z0-9]*)\b', r'{\1}', to_latex(t))


def venue_macro(csl, macros):
    """Name of the conferences.tex macro for this venue, or None."""
    event = csl.get('event') or ''
    if isinstance(event, dict):
        event = event.get('name', '')
    acronym = re.match(r"\s*([A-Za-z0-9]+)\s*['’]?\s*\d{2,4}\s*:", event)
    acmish = 'ACM' in (csl.get('publisher') or '') or 'ACM' in event
    cands = []
    if acronym:
        a = acronym.group(1).lower()
        cands = [k for k, (short, _) in macros.items() if short.lower().replace(' ', '') == a]
    if not cands:
        cont = norm_title(csl.get('container-title') or '')
        cands = [k for k, (_, long_) in macros.items()
                 if cont and norm_title(re.sub(r'\([^)]*\)', '', long_)
                                        .replace('Proceedings of the', '')) in cont]
    if len(cands) > 1:  # e.g. hotos (USENIX) vs hotosnew (ACM)
        pick = [k for k in cands if ('ACM' in macros[k][1]) == acmish]
        cands = pick or cands
    return cands[0] if cands else None


STOPWORDS = {'the', 'and', 'for', 'with', 'from', 'that', 'your', 'are', 'can', 'how',
             'using', 'towards', 'toward', 'into', 'when', 'what', 'why', 'not'}


def make_key(first_family, year, venue_short, title, taken):
    last = re.sub(r'[^a-z]', '', unicodedata.normalize('NFKD', first_family).lower())
    tag = re.sub(r'[^a-z0-9]', '', (venue_short or '').lower())
    if not tag:
        words = [w for w in re.findall(r'[a-z]+', title.lower()) if len(w) > 2 and w not in STOPWORDS]
        tag = words[0] if words else 'paper'
    base = f'{last}{year % 100:02d}{tag}'
    key, n = base, 0
    while key in taken:
        n += 1
        key = base + 'abcdefghijklmnopqrstuvwxyz'[n]
    return key


def bib_from_doi(doi, macros, taken):
    """(key, entry text) for a DOI, from doi.org's CSL JSON."""
    csl = fetch_json(f'https://doi.org/{urllib.parse.quote(doi)}',
                     accept='application/vnd.citationstyles.csl+json')
    authors = []
    for a in csl.get('author', []):
        name = ' '.join(filter(None, [a.get('given'), a.get('family')])) or a.get('literal', '')
        authors.append(pubs.ME if pubs.name_key(name) in (pubs.name_key(pubs.ME), 'don porter', 'donald porter')
                       else to_latex(name))
    # "issued": for journals that is the print issue, which orders the pages.
    dates = [d for f in ('issued', 'published-print', 'published-online', 'published')
             for d in ((csl.get(f) or {}).get('date-parts') or []) if d and d[0]]
    parts = dates[0] if dates else (None,)
    year, month = parts[0], parts[1] if len(parts) > 1 else None
    title = csl.get('title') or ''
    title = title[0] if isinstance(title, list) else title
    subtitle = csl.get('subtitle') or ''
    subtitle = subtitle[0] if isinstance(subtitle, list) and subtitle else subtitle
    if subtitle:
        title = f'{title}: {subtitle}'
    container = csl.get('container-title') or ''
    container = container[0] if isinstance(container, list) else container
    kind = csl.get('type')
    macro = venue_macro(csl, macros)
    demo = bool(re.search(r'\bdemo\b', title, re.I))
    poster = demo or bool(re.search(r'\bposter\b', title, re.I))
    editorial = bool(re.match(r'(introduction to|editorial|preface|foreword)\b', title, re.I))
    if kind in ('proceedings-article', 'paper-conference'):
        typ, fields = 'inproceedings', [('booktitle', f'\\{macro}{{}}' if macro else to_latex(container))]
    elif kind in ('journal-article', 'article-journal'):
        typ, fields = 'article', [('journal', f'\\{macro}{{}}' if macro else to_latex(container))]
        fields += [(k, str(csl[c])) for k, c in (('volume', 'volume'), ('number', 'issue')) if csl.get(c)]
    else:  # preprints, reports, ...
        typ = 'misc'
        arxiv = re.match(r'10\.48550/arxiv\.(.+)', doi, re.I)
        fields = [('howpublished', f'arXiv preprint arXiv:{arxiv.group(1)}' if arxiv
                   else to_latex(container or csl.get('publisher') or 'Preprint'))]
    entry = [('author', ' and '.join(authors)), ('title', protect_title(title))] + fields
    if csl.get('page'):
        entry.append(('pages', csl['page'].replace('-', '--')))
    if month:
        entry.append(('month', pubs.MONTHS[month - 1][:3].lower()))
    entry += [('year', str(year)), ('doi', doi),
              ('websection', 'demo' if demo else 'poster' if poster else 'main'),
              ('cv', 'refereed' if typ != 'misc' and not poster and not editorial else 'other')]
    first = (csl.get('author') or [{}])[0].get('family') or 'anon'
    key = make_key(first, year or 0, macros[macro][0] if macro else '', title, taken)
    lines = [f'@{typ}{{{key},'] + [
        f'  {k} = {v},' if k == 'month' else f'  {k} = {{{v}}},' for k, v in entry] + ['}']
    today = datetime.date.today().isoformat()
    return key, (f'% Draft added by tools/newpapers.py on {today} from doi.org: check it, add '
                 f'weblinks (PDF), selected, cvbrief, award, labfile/project; then delete this line.\n'
                 + '\n'.join(lines) + '\n\n')


def insert_entries(texts):
    """Put new entries before the first entry of publications.bib (newest first)."""
    src = open(pubs.BIB, encoding='utf-8').read()
    first = re.search(r'^@', src, re.M)
    at = first.start() if first else len(src)
    open(pubs.BIB, 'w', encoding='utf-8').write(src[:at] + ''.join(texts) + src[at:])


def add(dois):
    macros = pubs.venue_macros()
    entries = pubs.parse_bib()
    taken = {e['key'] for e in entries}
    have = set().union(*(entry_dois(e) for e in entries))
    texts, keys = [], []
    for doi in map(norm_doi, dois):
        if doi in have:
            print(f'{doi}: already in publications.bib', file=sys.stderr)
            continue
        key, text = bib_from_doi(doi, macros, taken)
        taken.add(key)
        have.add(doi)  # the same DOI twice in one call: add it once
        texts.append(text)
        keys.append((key, doi))
        print(text, end='')
    if texts:
        insert_entries(texts)
    return keys


# ------------------------------------------------------------------ commands
def main(argv):
    cmd = argv[0] if argv else 'check'
    if cmd == 'add':
        if not argv[1:]:
            sys.exit('usage: newpapers.py add DOI...')
        add(argv[1:])
        print('Now edit publications.bib, then run tools/pubs.py.', file=sys.stderr)
    elif cmd in ('check', 'update'):
        new, by_title = missing(pubs.parse_bib(), openalex_works())
        for w in by_title:
            print('matched by title only (add its DOI?):', describe(w), file=sys.stderr)
        if cmd == 'check':
            for w in new:
                print(describe(w))
            if not new:
                print('publications.bib has every work OpenAlex lists.', file=sys.stderr)
            return
        with_doi = [w for w in new if norm_doi(w.get('doi'))]
        added = add([w['doi'] for w in with_doi]) if with_doi else []
        no_doi = [w for w in new if not norm_doi(w.get('doi'))]
        if added:
            pubs.main([])
        if '--summary' in argv:
            path = argv[argv.index('--summary') + 1]
            lines = ['New works on OpenAlex (ORCID ' + ORCID + ') that publications.bib lacked.', '',
                     'Draft entries were added at the top of `publications.bib` and the pages '
                     'regenerated. For each one: check authors, title and venue; add the PDF '
                     'weblink and `selected`/`cvbrief`/`award`/`labfile` as needed; delete its '
                     '`% Draft` comment; push fixup commits here. If a work is not yours or not '
                     'a publication, delete its entry and add its DOI to '
                     '`tools/new-papers-ignore.txt`.', '']
            lines += [f'- `{k}`: https://doi.org/{d}' for k, d in added]
            if no_doi:
                lines += ['', 'Also on OpenAlex but without a DOI (add by hand or ignore):']
                lines += [f'- {describe(w)}' for w in no_doi]
            lines += ['', 'After merging, run `python3 tools/pubs.py` locally (or let the '
                      'propagate workflow) to update the lab site and the CV.']
            open(path, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
        print(f'added {len(added)} draft entr{"y" if len(added) == 1 else "ies"}; '
              f'{len(no_doi)} work(s) without a DOI', file=sys.stderr)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
