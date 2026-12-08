"""Dispatch scans on quarter-hour market slots from one hosted session clock."""

import subprocess
import time

import exchange_calendars as xc
import pandas as pd

INTERVAL = 15 * 60
OFFSET = 7 * 60
CLOSE_GRACE = INTERVAL - 1


def dispatch(workflow, *args):
    for attempt in range(3):
        try:
            result = subprocess.run(['gh', 'workflow', 'run', workflow, '--ref', 'main', *args],
                                    check=False, timeout=45)
            if result.returncode == 0:
                return True
        except subprocess.TimeoutExpired:
            print(f'Timed out starting {workflow}', flush=True)
        if attempt < 2:
            time.sleep(10)
    return False


def scan_times(opening, closing, now):
    if now > closing + CLOSE_GRACE:
        return
    for stamp in range(opening + OFFSET, closing + OFFSET + 1, INTERVAL):
        if stamp >= now:
            yield stamp
        elif stamp // INTERVAL == now // INTERVAL:
            yield now


def main():
    cal = xc.get_calendar('XNYS')
    now = pd.Timestamp.now(tz='UTC')
    if not cal.is_session(now.date()):
        return
    opening = int(cal.session_open(now.date()).timestamp())
    closing = int(cal.session_close(now.date()).timestamp())
    if now.timestamp() >= closing + CLOSE_GRACE:
        return

    deadline = time.time() + 4 * 3600
    errors = 0
    for stamp in scan_times(opening, closing, int(now.timestamp())):
        if stamp > deadline:
            time.sleep(max(0, deadline - time.time()))
            if not dispatch('rankfolio_clock.yml'):
                raise SystemExit('Could not hand off the market clock')
            break
        time.sleep(max(0, stamp - time.time()))
        print(f'Dispatching automatic scan for {pd.Timestamp(stamp, unit="s", tz="UTC")}', flush=True)
        if not dispatch('rankfolio_monitor.yml', '-f', 'automatic=true'):
            errors += 1
    if errors:
        raise SystemExit(f'{errors} market scans could not be started')


if __name__ == '__main__':
    main()
