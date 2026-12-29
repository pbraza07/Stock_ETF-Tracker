"""Run only in ephemeral GitHub CI against the isolated v4_ci database."""
import os, time
from unittest.mock import Mock, patch
if __name__=='__main__':
    assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ['DATABASE_URL']=='postgresql://postgres:test@localhost:5432/v4_ci'
    from broker_settings import sql,save,settings
    from v4_schwab import stage
    from routing_submission import submit_selected_entry
    from v3_scorecard import snapshot
    from order_worker import cycle
    owner='a'*64
    sql(f"INSERT INTO rankfolio.broker_connection(owner_id,encrypted_credentials) VALUES ('{owner}','abc')")
    fields=dict(mode=['shares'],shares=['1'],dollars=['100'],symbols=['GE'],v4_sim=['on'],live=['on'],portfolio_risk_form=['1'])
    save(owner,fields)
    now=int(time.time())
    def age():
        sql("UPDATE rankfolio.trading_settings SET enabled_at=now()-interval '1 day',v4_sim_enabled_at=now()-interval '1 day'")
    age()
    j=dict(symbol='GE',sector='Industrials',publishedAt=now,detected=now-10,barAt=now-30,
           cutoff=now+900,score=82,reference=100,entryRules='v4-precision-1')
    stage(owner,j)
    assert not settings(owner)['v4_live']
    assert len(snapshot(owner)['v4']['rows'])==1
    assert sql("SELECT count(*) FROM rankfolio.routing_signal")=='0'
    save(owner,dict(fields,v4_ack=['on'],v4_live=['on']))
    age()
    stage(owner,j)
    assert sql("SELECT count(*) FROM rankfolio.routing_signal")=='0'
    sql("UPDATE rankfolio.trading_settings SET v4_live_enabled_at=now()-interval '1 day'")
    stage(owner,j);stage(owner,j)
    assert sql("SELECT count(*) FROM rankfolio.routing_signal")=='1'
    fake=Mock()
    fake.submit.return_value='123'
    def send():
        # Test the database's real same-day, authorization and reservation gates.
        # Mock the external read-only Schwab sales response; never call brokerage APIs.
        with patch('sale_guard.broker_sales',return_value=set()):
            return submit_selected_entry(owner,j['id'],'v4-live','GE','Industrials',1,100,fake,102,
                ath_verified=True,portfolio_enabled=False)
    save(owner,fields)
    assert send() is None
    fake.submit.assert_not_called()
    save(owner,dict(fields,v4_ack=['on'],v4_live=['on']))
    age()
    sql("UPDATE rankfolio.trading_settings SET v4_live_enabled_at=now()-interval '1 day'")
    assert send()=='123'
    assert send() is None
    fake.submit.assert_called_once_with('GE','BUY',1,None)
    print('Verified isolated V4 paper, activation, revocation, reservation and duplicate protection')
