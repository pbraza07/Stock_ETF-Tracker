"""Optional facts published in each issuer's public CNN Markets stock page."""
import concurrent.futures
from datetime import datetime
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import quote
from urllib.request import Request,urlopen

def plain(fragment):
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', fragment)).split())

def facts(symbol):
    url='https://www.cnn.com/markets/stocks/'+quote(symbol.replace('-','.'))
    request=Request(url,headers={'User-Agent':'RankFolio/1.0'})
    with urlopen(request,timeout=9) as response:
        html=response.read(8_000_000).decode(errors='replace')
    desc=re.search(r'<p[^>]*class="markets-keyfacts__column-one--about-paragraph-text[^"]*"[^>]*>(.*?)</p>',html,re.S)
    items=[plain(x) for x in re.findall(r'class="markets-insights-list__item--text"[^>]*>(.*?)</p>',html,re.S)]
    summary=''
    for item in items:
        match=re.search(r'in the (.+?) sector and (.+?) group',item)
        if match:
            summary=f"Industry group: {match[2]}. Sector: {match[1]}."
            break
    if not summary and desc:
        summary=' '.join(plain(desc[1]).split()[:22]).rstrip(',.')+'…'
    report={}
    for item in items:
        match=re.match(r'(EPS|Net Income|Total Revenue) (increased|decreased) ([\d,.]+)% since last year',item,re.I)
        if match:
            report[match[1].lower()]=float(match[3].replace(',',''))*(1 if match[2].lower()=='increased' else -1)
    result=dict(url=url,summary=summary,report=report)
    match=re.search(r'>Next earnings date</div>\s*<div[^>]*>(.*?)</div>',html,re.S|re.I)
    if match:
        for form in ('%b %d, %Y','%B %d, %Y','%m/%d/%Y','%Y-%m-%d'):
            try:
                result['nextDate']=datetime.strptime(plain(match[1]),form).date().isoformat()
                break
            except ValueError:
                pass
    return result

def supplement(stocks):
    path=Path(__file__).with_name('cnn_facts.json')
    cached=json.loads(path.read_text()) if path.exists() else {}
    def read(s):
        try:
            return s,facts(s)
        except (OSError,ValueError,IndexError):
            return s,{}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for s,data in pool.map(read,stocks):
            if any(data.get(k) for k in ('summary','report','nextDate')):
                cached[s]=data
    return cached
