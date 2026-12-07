"""Restore private device state and checkpoint the authenticated ciphertext as an Actions artifact."""
import json, os, subprocess
from pathlib import Path
from urllib.request import Request,urlopen
from zipfile import ZipFile
from io import BytesIO

def gh(path):
    return subprocess.check_output(['gh','api',path])
if __name__=='__main__':
    repo=os.environ['GITHUB_REPOSITORY']
    path=f'repos/{repo}/actions/artifacts'
    artifacts=json.loads(gh(path+'?name=rankfolio-encrypted-registry&per_page=10'))['artifacts']
    live=next((a for a in artifacts if not a['expired']),None)
    blob={}
    if live:
        with ZipFile(BytesIO(gh(path+'/'+str(live['id'])+'/zip'))) as z:blob=json.loads(z.read('checkpoint.json'))
    auth=Request(os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']+'&audience=rankfolio-checkpoint',headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})
    with urlopen(auth,timeout=10) as r:token=json.load(r)['value']
    feed=Path('signal-data/recent.json')
    events=json.loads(feed.read_text()) if feed.exists() else []
    status=feed.with_name('status.json')
    scan=json.loads(status.read_text()) if status.exists() else {}
    payload=dict(checkpoint=blob,events=events[-1000:],scan=scan)
    req=Request('https://rankfolio-quotes.onrender.com/push/checkpoint',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+token})
    with urlopen(req,timeout=180) as res:updated=json.load(res)
    if not updated.get('sealed'):raise ValueError('Device registry checkpoint failed')
    Path('checkpoint.json').write_text(json.dumps(updated))
