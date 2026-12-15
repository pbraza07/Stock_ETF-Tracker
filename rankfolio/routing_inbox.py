"""Stage fresh, versioned scanner confirmations in the durable routing inbox."""
import json
import time
from urllib.request import urlopen

from broker_settings import sql

FEED = ('https://raw.githubusercontent.com/pbraza07/Stock_ETF-Tracker/'
        'refs/heads/rankfolio-signals/entry-performance.json')
RULES = {'v1-live': {'three-frame-v1'}, 'live': {'six-frame-v1', 'six-frame-v2'}}
PAPER_STATUSES = {'pending', 'open'}
V2_PAPER_STATUSES = PAPER_STATUSES | {'target', 'skippedOpen', 'noTrade', 'dataMissing'}
MAX_BYTES = 16 * 1024 * 1024


def stage(now=None):
    now = int(time.time()) if now is None else now
    with urlopen(f'{FEED}?minute={now // 60}', timeout=8) as response:
        body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError('Signal ledger exceeds size limit')
    ledger = json.loads(body)
    if ledger.get('performanceVersion') != 2 or not isinstance(ledger.get('rows'), list):
        raise ValueError('Unexpected signal ledger format')
    records = []
    for row in ledger['rows']:
        cohort = row.get('cohort')
        stamp = row.get('publishedAt')
        rule = row.get('entryRules')
        statuses = V2_PAPER_STATUSES if rule == 'six-frame-v2' else PAPER_STATUSES
        if (rule in RULES.get(cohort, ())
                and not row.get('modeledReplay')
                and type(stamp) is int and 0 <= now - stamp <= 900
                and row.get('status') in statuses and row.get('id')):
            records.append(row)
    if records:
        encoded = json.dumps(records, allow_nan=False).encode().hex()
        sql(f"""INSERT INTO rankfolio.routing_signal (cohort,signal_id,published_at,payload)
            SELECT value->>'cohort',value->>'id',
                   to_timestamp((value->>'publishedAt')::bigint),value
            FROM jsonb_array_elements(convert_from(decode('{encoded}','hex'),'UTF8')::jsonb)
            ON CONFLICT (cohort,signal_id) DO NOTHING;""")
    return len(records)


if __name__ == '__main__':
    print(f'Eligible scanner signals seen: {stage()}')
