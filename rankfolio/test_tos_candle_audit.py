import unittest
from datetime import date
from test_schwab_technical_grades import stamp,candle
from schwab_technical_grades import sessions_for_day,snapshot,ALL_FRAMES
from tos_candle_audit import windows,audit_candles,provider_clock_audit

class CandleAuditTests(unittest.TestCase):
    def test_actual_boundaries(self):
        d=date(2026,12,28);s={d:(stamp(d,9,30),stamp(d,16))}
        now=stamp(d,15,0)
        self.assertEqual(list(windows(s,14400,now,'market-open')),[(stamp(d,9,30),stamp(d,13,30))])
        self.assertEqual(list(windows(s,14400,now,'midnight-central')),[(stamp(d,9,30),stamp(d,13))])
        self.assertEqual(list(windows(s,3600,stamp(d,10,30),'market-open')),[(stamp(d,9,30),stamp(d,10,30))])
        self.assertEqual(list(windows(s,3600,stamp(d,10,30),'midnight-central')),[(stamp(d,9,30),stamp(d,10))])
    def test_early_close_and_dst(self):
        for d,end in [(date(2026,12,24),13),(date(2026,7,2),16)]:
            sessions={d:(stamp(d,9,30),stamp(d,end))}
            for anchor in ['market-open','midnight-central']:
                self.assertEqual(list(windows(sessions,14400,stamp(d,19),anchor))[-1][1],stamp(d,end))
    def test_continuity_and_open(self):
        d=date(2026,12,28);s={d:(stamp(d,9,30),stamp(d,16))}
        start,end=stamp(d,9,30),stamp(d,10)
        rows={'candles':[candle(t,100+i) for i,t in enumerate(range(start,end,300))]}
        r=audit_candles(rows,s,1800,end,300,'market-open')['samples'][-1]
        self.assertEqual((r['open'],r['high'],r['low'],r['close'],r['volume']),(100,106,99,105.2,6000))
        self.assertIsNone(r['score'])
        rows['candles'].pop()
        self.assertEqual(audit_candles(rows,s,1800,end,300,'market-open')['samples'][-1]['status'],'missing')
    def test_all_eight_unchanged_and_no_extra_provider_calls(self):
        last=date(2026,12,28);now=stamp(last,15,0);sessions=sessions_for_day(last)
        d={'candles':[candle(stamp(day),100+i*.01) for i,day in enumerate(sessions)]}
        m={'candles':[candle(t,100+i*.05+(t-start)/1e6)
            for i,(day,(start,end)) in enumerate(list(sessions.items())[-220:]) for t in range(start,min(end,now),300)]}
        calls=[]
        def get(path,params):
            calls.append(path);return d if params['frequencyType']=='daily' else m
        preview=snapshot(get,'ISRG',now,compare_tos=True)
        self.assertEqual(len(calls),2)
        self.assertEqual(set(preview['frames']),set(ALL_FRAMES))
        self.assertTrue(all(f['status']=='ready' for f in preview['frames'].values()))
        for name,a in preview['intradayAudit'].items():
            latest=a['marketOpen']['samples'][-1];frame=preview['frames'][name]
            self.assertEqual(latest['end'],frame['time'])
            self.assertEqual(latest['score'],frame['tosGrade']['score'])
            self.assertEqual(latest['bars'],frame['contiguousBarCount'])
            self.assertEqual(latest['components'],frame['tosGrade']['components'])
            self.assertFalse(a['routingEligible'])
            self.assertEqual(a['providerClockResearch']['status'],'research-only')
            self.assertFalse(a['providerClockResearch']['routingEligible'])
        self.assertFalse(preview['routingEligible'])
        normal=snapshot(get,'ISRG',now)
        self.assertNotIn('intradayAudit',normal)
        for frame in ALL_FRAMES:
            self.assertEqual(normal['frames'][frame]['grade'],preview['frames'][frame]['grade'])
    def test_clock_candidate_with_wide_fallback(self):
        last=date(2026,12,28);now=stamp(last,15,0);sessions=sessions_for_day(last)
        d={'candles':[candle(stamp(day),100+i*.01) for i,day in enumerate(sessions)]}
        m={'candles':[candle(t,100+i*.05+(t-start)/1e6) for i,(day,(start,end)) in
            enumerate(list(sessions.items())[-180:]) for t in range(start,min(end,now),300)]}
        by_time={r['datetime']//1000:r for r in m['candles']}
        wide=[]
        for start,end in list(sessions.values())[-180:]:
            for a in range(start,min(end,now),1800):
                interval=[by_time.get(t) for t in range(a,min(a+1800,end),300)]
                if not interval or any(x is None for x in interval):continue
                wide.append(dict(datetime=a*1000,open=interval[0]['open'],high=max(r['high'] for r in interval),
                                 low=min(r['low'] for r in interval),close=interval[-1]['close'],
                                 volume=sum(r['volume'] for r in interval)))
        calls=[]
        def get(path,params):
            calls.append(params['frequency'])
            if params['frequencyType']=='daily':return d
            return {'candles':m['candles'][-3000:]} if params['frequency']==5 else {'candles':wide}
        result=snapshot(get,'ISRG',now,compare_tos=True)
        self.assertEqual(calls,[5,1,30])
        r=result['frames']['4H']
        self.assertEqual(r['sourceResolution'],'30m')
        self.assertEqual(r['status'],'ready')
        a=result['intradayAudit']['4H']
        self.assertEqual(a['marketOpen']['samples'][-1]['score'],r['tosGrade']['score'])
        self.assertEqual(a['clockAligned']['sourceResolution'],'30m')
        self.assertEqual(a['clockAligned']['samples'][-1]['end'],stamp(last,13))
        self.assertEqual(a['clockAligned']['samples'][-1]['status'],'ready')
        self.assertFalse(a['routingEligible'])
    def test_exceptional_records_remain_research_only(self):
        a=date(2026,12,24);b=date(2026,12,27);c=date(2026,12,28)
        s=sessions_for_day(c);now=stamp(c,13)
        data={'candles':[candle(t,price) for t,price in [(stamp(a,9,30),438.71),
            (stamp(a,13),438.28),(stamp(b,11),438.28),(stamp(c,9,30),439.43),
            (stamp(c,13),437.0)]]}
        r=provider_clock_audit(data,s,14400,now,300)
        self.assertEqual(r['status'],'research-only')
        self.assertFalse(r['routingEligible'])
        self.assertEqual(r['outsideSessionRecords'],2)
        self.assertEqual(len(r['samples']),4)
        self.assertEqual(r['time'],now)
        self.assertIsNone(r['score'])
        self.assertEqual(r['samples'][-1]['close'],439.63)
        self.assertEqual(r['samples'][-2]['outsideSessionRecords'],1)
        self.assertEqual(r['samples'][-3]['outsideSessionRecords'],1)
if __name__=='__main__':unittest.main()
