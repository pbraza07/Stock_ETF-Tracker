"""Restart drill using PostgreSQL and a synthetic broker only."""
import json
import os
import re
import subprocess
import sys
from uuid import uuid4

from broker_settings import sql


def worker(phase, run_id):
    if not re.fullmatch('[0-9a-f]{32}', run_id):
        raise ValueError('Invalid simulation ID')
    if phase == 'submit':
        sql(f"INSERT INTO rankfolio.routing_restart_simulation (run_id) VALUES ('{run_id}');")
        # The simulated broker accepts and commits independently of the worker.
        sql(f"""UPDATE rankfolio.routing_restart_simulation
            SET accepted_order_id=73, submissions=submissions+1, submit_pid={os.getpid()}
            WHERE run_id='{run_id}';""")
        os._exit(75)
    if phase != 'recover':
        raise ValueError('Invalid simulation phase')
    result = sql(f"""WITH recovered AS (
        UPDATE rankfolio.routing_restart_simulation
        SET recovered_order_id=accepted_order_id, recovery_pid={os.getpid()}
        WHERE run_id='{run_id}' AND recovered_order_id IS NULL
          AND accepted_order_id IS NOT NULL AND submissions=1 AND submit_pid<>{os.getpid()}
        RETURNING *
    )
    SELECT json_build_object('accepted',accepted_order_id,'recovered',recovered_order_id,
        'submissions',submissions,'submit_pid',submit_pid,'recovery_pid',recovery_pid)
    FROM recovered;""")
    proof = json.loads(result)
    assert proof['accepted'] == proof['recovered'] and proof['submissions'] == 1


def run():
    run_id = uuid4().hex
    first = subprocess.run([sys.executable, __file__, 'submit', run_id], timeout=35)
    if first.returncode != 75:
        raise RuntimeError('Simulated worker did not stop after acceptance')
    subprocess.run([sys.executable, __file__, 'recover', run_id], check=True, timeout=25)
    print('Routing restart simulation passed', flush=True)


if __name__ == '__main__':
    worker(*sys.argv[1:]) if len(sys.argv) > 1 else run()
