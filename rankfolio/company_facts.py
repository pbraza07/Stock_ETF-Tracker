"""Read company facts from the About section of CNN Business stock quotes."""

import concurrent.futures
from datetime import datetime, timezone
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import quote
from urllib.request import Request, urlopen

SEED = Path(__file__).with_name('cnn_facts.json')


def plain(fragment):
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', fragment)).split())


def cnn_url(symbol):
    return 'https://www.cnn.com/markets/stocks/' + quote(symbol.replace('-', '.'))


def profile_from_description(description):
    # Store named entities and dates, without republishing the profile's prose.
    profile = {}
    year = r'(?:[A-Z][a-z]+\s+(?:\d{1,2},?\s+)?)?((?:17|18|19|20)\d{2})\b'
    founded = re.search(
        r'\b(?:was founded|was established|was incorporated)(?: by (.{3,180}?))?\s+(?:in|on)\s+' + year,
        description,
    )
    if founded:
        founders, founded_year = founded.groups()
        profile['founded'] = founded_year
        if founders:
            profile['founders'] = founders
    headquarters = re.search(r'\b(?:is headquartered|is based) in (.{2,85}?)(?:\.(?=\s*(?:$|(?:The|It|Its|This)\s))|$)', description)
    if headquarters:
        profile['headquarters'] = headquarters[1].strip()

    segments = re.search(
        r'\boperates (?:its (?:business|operations) )?(?:through|across|in) '
        r'(?:(?:the )?following (?:business |operating |reportable )?segments:\s*'
        r'(.{2,440}?)(?:[.!?](?=\s+(?:The|It|Its|This)\b)|[.!?]?$)'
        r'|(?:the )?((?:(?![.!?]\s+(?:The|It|Its|This)\b).){2,440}?)'
        r' (?:business |operating |reportable )?segments\b)',
        description,
    )
    if segments:
        names = (segments[1] or segments[2]).strip()
        if re.match(r'[A-Z0-9]', names):
            profile['segments'] = names
    return profile


def parse_facts(symbol, page, url):
    expected = re.sub(r'\W', '', symbol).upper()
    header = re.search(r'<h2[^>]+class="tab-zone__header[^"]*"[^>]*>\s*About\s+([^<]+)', page)
    if not header or re.sub(r'\W', '', unescape(header[1])).upper() != expected:
        return {}

    description = next((text for fragment in re.findall(
        r'<p[^>]*class="markets-keyfacts__column-one--about-paragraph-text[^"]*"[^>]*>(.*?)</p>',
        page, re.S,
    ) if (text := plain(fragment))), '')
    items = [plain(x) for x in re.findall(r'class="markets-insights-list__item--text"[^>]*>(.*?)</p>', page, re.S)]
    profile = profile_from_description(description)
    for item in items:
        classification = re.search(r'in the (.+?) sector and (.+?) group', item)
        if classification:
            profile.update(sector=classification[1], industry=classification[2])
            break
    for label, key in (('Sector', 'sector'), ('Industry', 'industry'), ('Employees', 'employees'), ('Founded', 'founded')):
        value = re.search(r'class="markets-keyfacts__label[^"]*"[^>]*>\s*' + label +
                          r'\s*</div>\s*<div class="markets-keyfacts__value[^"]*"[^>]*>(.*?)</div>', page, re.S)
        if value and (field := plain(value[1])) and field.lower() not in ('—', 'n/a', '-'):
            profile[key] = field

    report = {}
    for item in items:
        match = re.match(r'(EPS|Net Income|Total Revenue) (increased|decreased) ([\d,.]+)% since last year', item, re.I)
        if match:
            report[match[1].lower()] = float(match[3].replace(',', '')) * (1 if match[2].lower() == 'increased' else -1)
    result = dict(url=url, profile=profile, hasDescription=bool(description), report=report)
    match = re.search(r'>Next earnings date</div>\s*<div[^>]*>(.*?)</div>', page, re.S | re.I)
    if match:
        for form in ('%b %d, %Y', '%B %d, %Y', '%m/%d/%Y', '%Y-%m-%d'):
            try:
                result['nextDate'] = datetime.strptime(plain(match[1]), form).date().isoformat()
                break
            except ValueError:
                continue
    return result


def facts(symbol):
    for url in dict.fromkeys((cnn_url(symbol), 'https://www.cnn.com/markets/stocks/' + quote(symbol))):
        try:
            request = Request(url, headers={'User-Agent': 'RankFolio/1.0'})
            with urlopen(request, timeout=9) as response:
                result = parse_facts(symbol, response.read(8_000_000).decode(errors='replace'), url)
            if result:
                return {**result, 'checked': datetime.now(timezone.utc).isoformat()}
        except (OSError, ValueError):
            continue
    return {}


def supplement(stocks):
    cached = json.loads(SEED.read_text()) if SEED.exists() else {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for symbol, latest in zip(stocks, pool.map(facts, stocks)):
            if any(latest.get(key) for key in ('hasDescription', 'profile', 'report', 'nextDate')):
                base = cached.get(symbol, {})
                profile = {**base.get('profile', {}), **latest.get('profile', {})}
                cached[symbol] = {**base, **{k: v for k, v in latest.items() if v}, 'profile': profile}
    return cached

if __name__ == '__main__':
    import csv
    with (SEED.parent.parent / 'data/market_snapshot.csv').open() as file:
        symbols = [row['Symbol'] for row in csv.DictReader(file) if row['Type'] == 'Stock']
    SEED.write_text(json.dumps(supplement(symbols), sort_keys=True, indent=1)+'\n')
