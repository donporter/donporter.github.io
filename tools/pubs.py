#!/usr/bin/env python3
"""Generate publication lists from publications.bib (the authoritative list).

    python3 tools/pubs.py            regenerate research.html, index.html and,
                                     when their checkouts exist,
                                     - the lab publication files in
                                       ~/github/webpage-dev ($PUBS_LAB_DIR)
                                     - the CV: the generated block of
                                       ~/grants/bibliography.bib and
                                       ~/grants/cv/cv-pubs.tex ($PUBS_GRANTS_DIR)
    python3 tools/pubs.py --check    exit 1 if any output is out of date

Only the text between the "BEGIN/END generated" markers in each page is
replaced; everything else in the pages is left alone.  The CV entries get
the private notes in ~/grants/pub-notes.bib, which never leave ~/grants.  Pure standard
library, so it runs anywhere Python 3.11+ does.
"""
import html
import json
import os
import re
import shutil
import sys
import tomllib
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIB = os.path.join(ROOT, 'publications.bib')
COAUTHORS = os.path.join(ROOT, 'coauthors.json')
GRANTS_DIR = os.path.expanduser(os.environ.get('PUBS_GRANTS_DIR', '~/grants'))
# Venue macros.  The authoritative copy is ~/grants/conferences.tex (the CV and
# grants use it); tools/venues.tex is a public copy, so the pages can be checked
# without ~/grants (e.g. on GitHub), and is refreshed whenever ~/grants is here.
GRANTS_CONFERENCES = os.path.join(GRANTS_DIR, 'conferences.tex')
VENUES_COPY = os.path.join(ROOT, 'tools', 'venues.tex')
CONFERENCES = GRANTS_CONFERENCES if os.path.exists(GRANTS_CONFERENCES) else VENUES_COPY
ME = 'Donald E. Porter'

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December']
MONTH_MACROS = {m[:3].lower(): m for m in MONTHS}


# ------------------------------------------------------------------ BibTeX
def _braced(s, p):
    """s[p] == '{'; return (contents, index after the closing brace)."""
    depth, q = 0, p
    while True:
        depth += {'{': 1, '}': -1}.get(s[q], 0)
        if depth == 0:
            return s[p + 1:q], q + 1
        q += 1


# An entry's start: BibTeX allows indentation and either @type{key, or @type(key,
ENTRY_START = re.compile(r'^[ \t]*@(\w+)\s*([{(])\s*([^,\s]+)\s*,', re.M)


def _entry_body(s, p):
    """s[p] is an entry's opening { or (: return its contents."""
    if s[p] == '{':
        return _braced(s, p)[0]
    # ( ... ): the first ) outside braces and "quoted" values closes it
    depth, quoted, q = 0, False, p + 1
    while depth or quoted or s[q] != ')':
        if s[q] == '"' and not depth:
            quoted = not quoted
        depth += {'{': 1, '}': -1}.get(s[q], 0)
        q += 1
    return s[p + 1:q]


def parse_bib(path=BIB):
    """Entries in file order: dicts with 'type', 'key' and lower-case fields."""
    src = open(path, encoding='utf-8').read()
    entries = []
    for m in ENTRY_START.finditer(src):
        typ = m.group(1).lower()
        if typ in ('comment', 'string', 'preamble'):
            continue
        body = _entry_body(src, m.start(2))
        e = {'type': typ, 'key': m.group(3)}
        p = len(body[:body.index(',')]) + 1
        while True:
            fm = re.compile(r'\s*(\w+)\s*=\s*').match(body, p)
            if not fm:
                break
            name, p = fm.group(1).lower(), fm.end()
            if body[p] == '{':
                val, p = _braced(body, p)
            elif body[p] == '"':
                # the closing quote is the first one outside braces: J{\"o}rg
                depth, q = 0, p + 1
                while depth or body[q] != '"':
                    depth += {'{': 1, '}': -1}.get(body[q], 0)
                    q += 1
                val, p = body[p + 1:q], q + 1
            else:
                bare = re.compile(r'[^,\s}]+').match(body, p)
                val, p = bare.group(0), bare.end()
                val = MONTH_MACROS.get(val.lower(), val)
            e[name] = val.strip()
            comma = re.compile(r'\s*,').match(body, p)
            if not comma:
                break
            p = comma.end()
        entries.append(e)
    return entries


def venue_macros(path=CONFERENCES):
    """\\confname{\\x}{short}{long} definitions -> {'x': (short, long)}."""
    macros = {}
    if os.path.exists(path):
        src = open(path, encoding='utf-8').read()
        for m in re.finditer(r'\\confname\{\\(\w+)\}', src):
            p = m.end()
            short, p = _braced(src, p)
            long_, p = _braced(src, p)
            macros[m.group(1)] = (latex_text(short), latex_text(long_))
    return macros


# ------------------------------------------------------------------ LaTeX -> text
ACCENTS = {"'": '\u0301', '`': '\u0300', '^': '\u0302', '"': '\u0308', '~': '\u0303',
           '=': '\u0304', '.': '\u0307', 'c': '\u0327', 'v': '\u030c', 'u': '\u0306',
           'H': '\u030b'}
SYMBOLS = {'l': 'ł', 'L': 'Ł', 'o': 'ø', 'O': 'Ø', 'ss': 'ß', 'ae': 'æ', 'aa': 'å',
           'i': 'i', 'j': 'j', '&': '&', '%': '%', '_': '_', '#': '#', '$': '$'}


def latex_text(s, macros=None, long_names=True):
    """Best-effort LaTeX -> Unicode plain text (enough for titles, names, venues)."""
    if macros:
        s = re.sub(r'\\(\w+)\{\}', lambda m: macros[m.group(1)][1 if long_names else 0]
                   if m.group(1) in macros else m.group(0), s)
    s = s.replace('$B^{\\epsilon}$', 'Bε').replace('$\\epsilon$', 'ε')
    s = re.sub(r'\\([`\'^"~=.])\s*\{?\s*\\?([A-Za-z])\s*\}?',
               lambda m: m.group(2) + ACCENTS[m.group(1)], s)
    s = re.sub(r'\\([cvuH])\s*\{\s*\\?([A-Za-z])\s*\}|\\([cvuH]) ([A-Za-z])',
               lambda m: (m.group(2) or m.group(4)) + ACCENTS[m.group(1) or m.group(3)], s)
    s = re.sub(r'\\(ss|ae|aa|[lLoOij])\b\s*', lambda m: SYMBOLS[m.group(1)], s)
    s = re.sub(r'\\([&%_#$])', lambda m: m.group(1), s)
    s = re.sub(r'\\(emph|textit|textbf|texttt|url)\{', '{', s)
    s = s.replace('---', '—').replace('--', '–').replace('``', '“').replace("''", '”')
    s = s.replace('~', '\u00a0').replace('{', '').replace('}', '')
    return unicodedata.normalize('NFC', re.sub(r'\s+', ' ', s).strip())


def esc(s):
    return html.escape(s, quote=False)


def title_html(t):
    return esc(t).replace('Bε', 'B<sup>ε</sup>') if 'ε' in t else esc(t)


# ------------------------------------------------------------------ people
def split_names(author):
    names, depth, cur = [], 0, ''
    for tok in re.split(r'(\s+and\s+|[{}])', author):
        if tok == '{':
            depth += 1
        elif tok == '}':
            depth -= 1
        if depth == 0 and re.fullmatch(r'\s+and\s+', tok or ''):
            names.append(cur)
            cur = ''
        else:
            cur += tok or ''
    names.append(cur)
    out = []
    for n in names:
        n = latex_text(n)
        if ',' in n:
            last, first = n.split(',', 1)
            n = f'{first.strip()} {last.strip()}'
        if re.fullmatch(r'Don(ald)?( E\.?)? Porter', n):  # publishers vary; show one form
            n = ME
        out.append(n)
    return out


def name_key(n):
    n = unicodedata.normalize('NFKD', n.lower())
    n = ''.join(c for c in n if not unicodedata.combining(c)).replace('ł', 'l')
    words = [w for w in re.split(r'[\s.\-]+', n) if len(w) > 1]
    return ' '.join(words)


class People:
    def __init__(self, path=COAUTHORS):
        raw = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else {}
        self.urls = {name_key(k): v for k, v in raw.items()}
        # fallback for spelling variants (Alex/Alexander): first initial + last name,
        # used only when exactly one known person matches
        by_initial = {}
        for k, v in self.urls.items():
            w = k.split()
            by_initial.setdefault((w[0][0], w[-1]), set()).add(v)
        self.by_initial = {k: v.pop() for k, v in by_initial.items() if len(v) == 1}

    def lookup(self, name):
        key = name_key(name)
        if key in self.urls:
            return self.urls[key]
        w = key.split()
        return self.by_initial.get((w[0][0], w[-1])) if w else None

    def link(self, name):
        url = None if name == ME else self.lookup(name)
        return f'<a href="{html.escape(url)}">{esc(name)}</a>' if url else esc(name)


def author_list(names, people):
    linked = [people.link(n) for n in names]
    if len(linked) <= 2:
        return ' and '.join(linked)
    return ',\n'.join(linked[:-1]) + ',\nand ' + linked[-1]


# ------------------------------------------------------------------ venues
def month_name(e):
    m = e.get('month', '')
    if m.lower()[:3] in MONTH_MACROS:
        return MONTH_MACROS[m.lower()[:3]]
    if m.isdigit():
        return MONTHS[int(m) - 1]
    if e.get('date'):
        return MONTHS[int(e['date'][5:7]) - 1]
    return m


def pub_month(e):
    """Month number for ordering: bib month, else the venue line, else date; 0 if unknown."""
    m = e.get('month', '')
    if m.lower()[:3] in MONTH_MACROS:
        return MONTHS.index(MONTH_MACROS[m.lower()[:3]]) + 1
    if m.isdigit():
        return int(m)
    found = re.findall(r'\b(' + '|'.join(MONTHS) + r')\b', re.sub(r'<.*?>', '', e.get('webvenue', '')))
    if found:
        return MONTHS.index(found[-1]) + 1
    if e.get('date'):
        return int(e['date'][5:7])
    return 0


def sort_newest_first(entries):
    """By year and month, newest first; ties keep their order in the file."""
    year = lambda e: int((re.findall(r'\d{4}', e.get('year', '')) or [0])[0])
    return sorted(entries, key=lambda e: (year(e), pub_month(e)), reverse=True)


def place(e):
    if e.get('location'):
        return e['location']
    return '' if e.get('publisher') and e['type'] == 'inproceedings' else e.get('address', '')


def short_venue(e, macros):
    """e.g. "SOSP '09"; '' if none can be found."""
    if re.search(r"'\d\d", e.get('series', '')):
        return e['series']
    m = re.search(r"([A-Za-z][\w/\-]*(?: [A-Za-z][\w/\-]*)?\s*['’]\s*\d\d)\b",
                  re.sub(r'<.*?>', '', e.get('webvenue', '')))
    if m:
        return re.sub(r"\s*['’]\s*", " '", m.group(1)).replace('&#39;', "'")
    v = e.get('booktitle') or e.get('journal') or ''
    mm = re.fullmatch(r'\\(\w+)\{\}', v.strip())
    if mm and mm.group(1) in macros:
        return f"{macros[mm.group(1)][0]} '{e['year'][-2:]}"
    return ''


def venue_html(e, macros):
    """The venue line: webvenue if given, else built from the bib fields."""
    if e.get('webvenue'):
        return e['webvenue']
    t = lambda f: latex_text(e.get(f, ''), macros)
    when = ' '.join(x for x in (month_name(e), e.get('year', '')) if x)
    if e['type'] == 'inproceedings':
        venue = t('booktitle')
        sv = short_venue(e, macros)
        if sv and sv not in venue:
            venue += f' ({sv})'
        parts = [venue, latex_text(place(e)), when]
    elif e['type'] == 'article':
        parts = [t('journal')]
        parts += [f'Volume {e["volume"]}'] if e.get('volume') else []
        parts += [f'Number {e["number"]}'] if e.get('number') else []
        parts += [f'Article {e["articleno"]}'] if e.get('articleno') else []
        parts += [when]
    elif e['type'] == 'phdthesis':
        parts = ['Ph.D. Dissertation', t('school'), when]
    elif e['type'] == 'techreport':
        parts = [f'{t("institution")} Technical Report', f'Number {e.get("number", "")}', when]
    else:
        parts = [t('howpublished'), latex_text(place(e)), when]
    return esc(', '.join(p for p in parts if p)) + '.'


def weblinks(e):
    out = []
    for line in e.get('weblinks', '').splitlines():
        if '=' in line:
            label, url = line.split('=', 1)
            out.append((label.strip(), url.strip()))
    return out


def pdf_link(e):
    links = weblinks(e)
    for label, url in links:
        if 'PDF' in label and url.startswith('pubs/'):
            return url
    return next((u for l, u in links if 'PDF' in l), None)


# ------------------------------------------------------------------ research.html
SECTIONS = [('main', None),
            ('poster', 'Posters'),
            ('demo', 'Demos'),
            ('techreport', 'Technical Reports and other non-reviewed publications')]


def link_label(e, label, title, macros):
    """Accessible name that tells same-titled papers apart, e.g.
    "PDF: Operating System Transactions (SOSP '09)"."""
    if e['type'] == 'phdthesis':
        where = f'Ph.D. dissertation, {e.get("year", "")}'
    else:
        where = short_venue(e, macros) or e.get('year', '')
    return html.escape(f'{label}: {title} ({where})')


def award_html(e):
    award = esc(e['award'])
    if e.get('awardurl'):
        award = f'<a href="{html.escape(e["awardurl"])}">{award}</a>'
    return award


def research_entry(e, people, macros):
    title = latex_text(e['title'])
    lines = [f'<b>{title_html(title)}</b><br/>',
             author_list(split_names(e['author']), people) + '.<br/>']
    links = weblinks(e)
    if links:
        lines.append('(' + ',\n'.join(
            f'<a href="{html.escape(u)}" aria-label="{link_label(e, l, title, macros)}">{esc(l)}</a>'
            for l, u in links) + ')<br/>')
    lines.append(venue_html(e, macros))
    if e.get('award'):
        lines.append(f'<br/><b>{award_html(e)}</b>')
    if e.get('webnote'):
        lines.append('<br/>' + e['webnote'])
    return '<li>\n' + '\n'.join(lines) + '\n</li>'


def render_research(entries, people, macros):
    out = ['<h3><a name="publications">Publications</a></h3>',
           '(Presented in reverse chronological order, horizontal lines separate years).']
    for section, heading in SECTIONS:
        items = [e for e in entries if e.get('websection') == section]
        if heading:
            out.append(f'\n<h3>{heading}</h3>')
        out.append('<ul>')
        year = None
        for e in items:
            if section == 'main' and year is not None and e['year'] != year:
                out.append('<hr/>')
            elif year is not None:
                out.append('<br/>')
            year = e['year']
            out.append(research_entry(e, people, macros))
        out.append('</ul>')
    return '\n'.join(out)


# ------------------------------------------------------------------ index.html
PUBLISHER_LABELS = {'ACM', 'IEEE', 'USENIX', 'USENIX Site', 'HTML', 'Local PDF'}


def selected_row(e, people, macros):
    """Two rows: title (plus link/venue/award cells spanning both), then authors.
    Layout lives in home.css (table.selected-pubs)."""
    names = split_names(e['author'])
    title = latex_text(e['title'])
    if e['type'] == 'phdthesis':
        authors = f'{people.link(names[0])}, {venue_html(e, macros)}'
    else:  # keep each name on one line
        authors = author_list(names, people).replace('<a ', '<a class="name" ')
        authors = re.sub(r'(^|,\n|and )(?!<a )([^,<\n][^,\n]*?)(?=,\n|$)',
                         lambda m: m.group(1) + f'<span class="name">{m.group(2)}</span>', authors)
    pdf = pdf_link(e)
    cells = [f'<td class="paper"><b>{title_html(title)}</b></td>']
    cells.append('<td rowspan=2 class="link">' +
                 (f'[<a href="{html.escape(pdf)}" aria-label="{link_label(e, "PDF", title, macros)}">PDF</a>]'
                  if pdf else '') + '</td>')
    cells.append(f'<td rowspan=2 class="venue">{esc(short_venue(e, macros))}</td>')
    extras = [f'[{award_html(e)}]'] if e.get('award') else []
    for label, url in weblinks(e):  # extras such as Video; publisher pages stay on research.html
        if url != pdf and label not in PUBLISHER_LABELS:
            extras.append(f'[<a href="{html.escape(url)}" aria-label="{link_label(e, label, title, macros)}">'
                          f'{esc(label)}</a>]')
    cells.append('<td rowspan=2 class="extra">' + '<br/>'.join(extras) + '</td>')
    return ('<tr class="title">\n' + '\n'.join(cells) + '\n</tr>\n'
            f'<tr class="authors">\n<td class="authors">\n{authors}\n</td>\n</tr>')


def render_selected(entries, people, macros):
    rows = [selected_row(e, people, macros) for e in entries if e.get('selected') == 'yes']
    return '<table class="selected-pubs">\n<tbody>\n' + '\n'.join(rows) + '\n</tbody>\n</table>'


# ------------------------------------------------------------------ lab site
LAB_DIR = os.path.expanduser(os.environ.get('PUBS_LAB_DIR', '~/github/webpage-dev'))


def lab_people_names(lab_dir):
    """Names as the lab site spells them; its theme links authors by exact name."""
    names = set()
    path = os.path.join(lab_dir, 'data', 'people.json')
    if os.path.exists(path):
        names.update(p['name'] for p in json.load(open(path, encoding='utf-8')) if p.get('name'))
    pdir = os.path.join(lab_dir, 'content', 'people')
    for f in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
        parts = open(os.path.join(pdir, f), encoding='utf-8').read().split('+++')
        if len(parts) < 3:
            continue
        try:  # real TOML parsing: handles \u escapes and single-quoted strings
            name = tomllib.loads(parts[1]).get('name')
        except tomllib.TOMLDecodeError:
            print(f'warning: cannot parse front matter of {f}', file=sys.stderr)
            continue
        if name:
            names.add(name)
    return names


def lab_spelling(lab_names):
    exact = {name_key(n): n for n in lab_names}
    by_initial = {}
    for k, n in exact.items():
        w = k.split()
        by_initial.setdefault((w[0][0], w[-1]), set()).add(n)

    def canon(name):
        """The lab's spelling (so its theme links the name), unless that would
        shorten the name, e.g. never "Syed Masum Billah" -> "Syed Billah"."""
        k = name_key(name)
        if k in exact:  # same name up to initials/punctuation: "Michael A. Bender"
            return exact[k]
        w = k.split()
        cands = by_initial.get((w[0][0], w[-1]), set()) if w else set()
        if len(cands) == 1:  # spelling variant: "Alex"/"Alexander"
            lab = next(iter(cands))
            if len(lab.split()) >= len(name.split()):
                return lab
        return name
    return canon


def toml_str(s):
    return json.dumps(s, ensure_ascii=False)  # JSON string escapes are valid TOML


def lab_file(e, macros, canon):
    title = latex_text(e['title'])
    venue = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<.*?>', '', venue_html(e, macros), flags=re.S))).strip()
    if e.get('award'):
        venue += f' {e["award"]}.'
    hrefs = re.findall(r'href="([^"]+)"', e.get('webvenue', ''))
    conf = e.get('conflink') or (html.unescape(hrefs[0]) if hrefs else '')
    pdf = pdf_link(e) or ''
    # publisher link: ACM, else IEEE, else the DOI from the bib entry
    links = dict(weblinks(e))
    doi = f'https://doi.org/{e["doi"]}' if e.get('doi') else e.get('url', '')
    acm = links.get('ACM') or links.get('IEEE') or doi
    # the lab theme runs titles through Markdown: keep * literal, keep B<sup>ε</sup>
    title = title_html(title).replace('&amp;', '&').replace('*', '\\*')
    date = e.get('date') or f'{e["year"]}-{max(pub_month(e), 1):02d}-01'
    authors = ', '.join(toml_str(canon(n)) for n in split_names(e['author']))
    return '\n'.join([
        '+++',
        'class = "publications"',
        'draft = false',
        f'title = {toml_str(title)}',
        f'authors = [{authors}]',
        f'rest_of_bib = {toml_str(venue)}',
        f'date = {date}',
        f'conf_link = {toml_str(conf)}',
        f'file = {toml_str(e.get("labpdf") or (os.path.basename(pdf) if pdf.startswith("pubs/") else ""))}',
        f'auth_link = {toml_str(acm)}',
        f'project = {toml_str(e.get("project", ""))}',
        '+++', ''])


def lab_outputs(entries, macros, lab_dir=LAB_DIR):
    """{path: content} for each paper with a labfile, plus PDF copy/warn lists."""
    canon = lab_spelling(lab_people_names(lab_dir))
    files, copies, warnings = {}, [], []
    for e in entries:
        if not e.get('labfile'):
            continue
        path = os.path.join(lab_dir, 'content', 'publications', e['labfile'] + '.md')
        files[path] = lab_file(e, macros, canon)
        site_pdf = pdf_link(e) or ''
        if site_pdf.startswith('pubs/') and os.path.exists(os.path.join(ROOT, site_pdf)):
            src = os.path.join(ROOT, site_pdf)
            dst = os.path.join(lab_dir, 'static', 'papers', e.get('labpdf') or os.path.basename(site_pdf))
            if not os.path.exists(dst):
                copies.append((src, dst))
            elif open(src, 'rb').read() != open(dst, 'rb').read():
                warnings.append(f'{e["key"]}: lab PDF {os.path.relpath(dst, lab_dir)} differs from {site_pdf}')
    return files, copies, warnings


# ------------------------------------------------------------------ CV
# Fields only the web pages use: left out of the CV bibliography.
WEB_FIELDS = {'websection', 'weblinks', 'webvenue', 'webnote', 'award', 'awardurl',
              'selected', 'cv', 'cvbrief', 'labfile', 'labpdf', 'conflink',
              'project', 'date'}
CV_BIB = os.path.join(GRANTS_DIR, 'bibliography.bib')
CV_NOTES = os.path.join(GRANTS_DIR, 'pub-notes.bib')
CV_LISTS = os.path.join(GRANTS_DIR, 'cv', 'cv-pubs.tex')


def cv_bib_entry(e, notes):
    """The entry for the CV bibliography: BibTeX fields only, plus the private note."""
    fields = [(k, v) for k, v in e.items() if k not in WEB_FIELDS | {'type', 'key'}]
    if e['key'] in notes:
        fields = [(k, v) for k, v in fields if k != 'note']
        note = ' '.join(filter(None, [e.get('note'), notes[e['key']]]))
        fields.append(('note', note))
    return '\n'.join([f'@{e["type"]}{{{e["key"]},'] +
                     [f'  {k} = {{{v}}},' for k, v in fields] + ['}'])


def render_cv_bib(entries, notes):
    return '\n\n'.join(cv_bib_entry(e, notes) for e in entries)


def render_cv_lists(entries):
    def cvlist(title, keys):
        return '\n'.join([f'\\begin{{cvlist}}{{{title}}}'] +
                         [f'\\mkbib{{{k}}}' for k in keys] + ['\\end{cvlist}'])
    refereed = [e['key'] for e in entries if e.get('cv') == 'refereed']
    other = [e['key'] for e in entries if e.get('cv') == 'other']
    brief = [e['key'] for e in entries if e.get('cvbrief') == 'yes']
    return '\n'.join([
        '% Generated by tools/pubs.py in donporter.github.io from publications.bib:',
        '% edit that file (fields cv and cvbrief) and rerun, rather than this one.',
        '\\ifx\\twopage\\undefined',
        cvlist('Refereed Papers / Articles', refereed), '',
        cvlist('Other Publications', other),
        '\\else %two page',
        cvlist('', brief),
        '\\fi', ''])


def cv_outputs(entries):
    """{path: (old, new)} for the CV bibliography block and the CV's lists."""
    notes = {n['key']: n['note'] for n in parse_bib(CV_NOTES) if n.get('note')} \
        if os.path.exists(CV_NOTES) else {}
    unknown = sorted(set(notes) - {e['key'] for e in entries})
    if unknown:
        sys.exit(f'{CV_NOTES}: notes for keys not in publications.bib: {", ".join(unknown)}')
    old, new = replace_between_markers(CV_BIB, 'publications', render_cv_bib(entries, notes),
                                       comment='%')
    # BibTeX would quietly use whichever copy comes first: refuse duplicates.
    begin = new.index('% BEGIN generated publications')
    end = new.index('% END generated publications')
    outside = new[:begin] + new[end:]
    dup = sorted({e['key'] for e in entries} &
                 {m.group(3) for m in ENTRY_START.finditer(outside)})
    if dup:
        sys.exit(f'{CV_BIB}: also defined outside the generated block: {", ".join(dup)}')
    lists = render_cv_lists(entries)
    old_lists = open(CV_LISTS, encoding='utf-8').read() if os.path.exists(CV_LISTS) else ''
    return {CV_BIB: (old, new), CV_LISTS: (old_lists, lists)}


# ------------------------------------------------------------------ driver
def replace_between_markers(path, name, content, comment=None):
    """comment=None: HTML comment markers; otherwise a line-comment prefix such as %."""
    how = 'edit publications.bib and run tools/pubs.py'
    if comment is None:
        begin, end = f'<!-- BEGIN generated {name}: {how} -->', f'<!-- END generated {name} -->'
    else:
        how = 'edit publications.bib in donporter.github.io and run tools/pubs.py'
        begin, end = f'{comment} BEGIN generated {name}: {how}', f'{comment} END generated {name}'
    src = open(path, encoding='utf-8').read()
    if src.count(begin) != 1 or src.count(end) != 1:
        sys.exit(f'{path}: need exactly one BEGIN and one END "{name}" marker')
    i, j = src.find(begin), src.find(end)
    if j < i:
        sys.exit(f'{path}: the END "{name}" marker comes before BEGIN')
    return src, src[:i + len(begin)] + '\n' + content + '\n' + src[j:]


def check_local_files(entries):
    missing = []
    for e in entries:
        for label, url in weblinks(e):
            if not re.match(r'[a-z]+:', url) and not os.path.exists(os.path.join(ROOT, url)):
                missing.append(f'{e["key"]}: {url}')
    return missing


def main(argv):
    entries = sort_newest_first(parse_bib())
    people, macros = People(), venue_macros()
    outputs = {
        os.path.join(ROOT, 'research.html'): ('publications', render_research(entries, people, macros)),
        os.path.join(ROOT, 'index.html'): ('selected publications', render_selected(entries, people, macros)),
    }
    stale = False
    for path, (name, content) in outputs.items():
        old, new = replace_between_markers(path, name, content)
        if old != new:
            stale = True
            if '--check' not in argv:
                open(path, 'w', encoding='utf-8').write(new)
                print('updated', os.path.relpath(path, ROOT))
    for m in check_local_files(entries):
        print('warning: missing local file', m, file=sys.stderr)

    # Lab site (oscarlab webpage-dev): only if a checkout is present.
    if os.path.isdir(os.path.join(LAB_DIR, 'content', 'publications')):
        files, copies, warnings = lab_outputs(entries, macros)
        changed = [p for p, c in files.items()
                   if not os.path.exists(p) or open(p, encoding='utf-8').read() != c]
        if changed or copies:
            stale = True
            if '--check' not in argv:
                for p in changed:
                    open(p, 'w', encoding='utf-8').write(files[p])
                for src, dst in copies:
                    shutil.copyfile(src, dst)
                print(f'lab site: {len(changed)} publication file(s) and {len(copies)} PDF(s) '
                      f'updated in {LAB_DIR}; commit there and open a pull request')
        for w in warnings:
            print('warning:', w, file=sys.stderr)
    else:
        print(f'note: no lab checkout at {LAB_DIR}; skipped the lab site', file=sys.stderr)

    # CV (~/grants): only if present.
    if os.path.exists(GRANTS_CONFERENCES):
        src = open(GRANTS_CONFERENCES, encoding='utf-8').read()
        if not os.path.exists(VENUES_COPY) or open(VENUES_COPY, encoding='utf-8').read() != src:
            stale = True
            if '--check' not in argv:
                open(VENUES_COPY, 'w', encoding='utf-8').write(src)
                print('updated', os.path.relpath(VENUES_COPY, ROOT))
    if os.path.exists(CV_BIB):
        for path, (old, new) in cv_outputs(entries).items():
            if old != new:
                stale = True
                if '--check' not in argv:
                    open(path, 'w', encoding='utf-8').write(new)
                    print('updated', path)
    else:
        print(f'note: no {CV_BIB}; skipped the CV', file=sys.stderr)

    if '--check' in argv and stale:
        sys.exit('outputs are out of date: run tools/pubs.py')


if __name__ == '__main__':
    main(sys.argv[1:])
