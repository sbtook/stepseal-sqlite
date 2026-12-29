from contextlib import closing
import concurrent.futures
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from stepseal_sqlite import Checkpoints,UnknownReceipt,ClockUnavailable

TABLES=('changes','keys','events')
class Clock:
    def __init__(self):self.value=1000
    def __call__(self):return self.value

def effect(sql,op):sql.insert('changes',{'item':op});return {'item':op}

class Test(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'test.sqlite';self.clock=Clock()
        with closing(sqlite3.connect(self.path)) as c:c.executescript("CREATE TABLE changes(item TEXT PRIMARY KEY);CREATE TABLE keys(k TEXT UNIQUE ON CONFLICT ROLLBACK);INSERT INTO keys VALUES('alpha');CREATE TABLE events(item TEXT);")
        self.cp=self.reopen();self.cp.create('r',['alpha','beta'])
    def tearDown(self):self.temp.cleanup()
    def reopen(self):return Checkpoints(self.path,clock=self.clock,daily_limit=3,application_tables=TABLES)
    def first(self):return self.cp.next_step('r')['op_id']
    def claim(self,id):return self.cp.claim(id,self.cp.new_token())
    def claimed(self):
        a=self.first();return a,self.claim(a)['claim_token']
    def count(self,table):
        with closing(sqlite3.connect(self.path)) as c:return c.execute('SELECT count(*) FROM '+table).fetchone()[0]
    def test_reopen_resume_and_cached_receipt(self):
        a,t=self.claimed();self.assertEqual(self.cp.commit_local(a,t,effect),{'item':'alpha'});self.cp=self.reopen();self.assertEqual(self.claim(a)['status'],'cached');self.assertEqual(self.cp.receipt(a)['status'],'committed');self.cp.commit_local(a,t,lambda *_:self.fail('duplicate effect'));b,u=self.claimed();self.cp.commit_local(b,u,effect);self.assertIsNone(self.cp.next_step('r'));self.assertEqual(self.cp.workflow_status('r')['state'],'done');self.assertEqual(self.count('changes'),2)
    def test_spec_collision(self):
        self.cp.create('r',['alpha','beta'],ttl=3600.0);self.assertRaises(ValueError,self.cp.create,'r',['other']);self.assertRaises(ValueError,self.cp.next_step,True)
    def test_concurrency_single_claim(self):
        a=self.first()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as e:rows=list(e.map(lambda _:self.claim(a),range(8)))
        self.assertEqual(sum(x['status']=='claimed' for x in rows),1);self.assertEqual(sum(x['status']=='not pending' for x in rows),7)
    def test_no_skip(self):
        with closing(sqlite3.connect(self.path)) as c:b=c.execute('SELECT op_id FROM ac_step WHERE n=1').fetchone()[0]
        self.assertEqual(self.claim(b)['status'],'prior step not finished')
    def test_rollback_and_fenced_recovery(self):
        a,t=self.claimed()
        def fault(s,o):effect(s,o);raise RuntimeError('fault')
        self.assertRaises(RuntimeError,self.cp.commit_local,a,t,fault);self.assertEqual(self.cp.receipt(a)['status'],'unknown');self.assertEqual(self.count('changes'),0);self.assertRaises(ValueError,self.cp.commit_local,a,t,effect);self.assertRaises(ValueError,self.cp.recover_local,a,t);self.assertEqual(self.cp.recover_local(a,t,verified_worker_exit=True),'pending');_,u=self.claimed();self.assertNotEqual(t,u);self.assertRaises(ValueError,self.cp.commit_local,a,t,effect);self.cp.commit_local(a,u,effect)
    def child(self,code,a,t,exitcode):
        p=subprocess.run([sys.executable,'-c',code,str(self.path),a,t],capture_output=True,timeout=20);self.assertEqual(p.returncode,exitcode,p.stderr)
    def test_real_process_crash_rolls_back(self):
        a,t=self.claimed();self.child("""import os,sys
from stepseal_sqlite import Checkpoints
cp=Checkpoints(sys.argv[1],clock=lambda:1000,daily_limit=3,application_tables=('changes','keys','events'))
def effect(s,o):s.insert('changes',{'item':o});os._exit(47)
cp.commit_local(sys.argv[2],sys.argv[3],effect)
""",a,t,47);self.cp=self.reopen();self.assertEqual(self.cp.receipt(a)['status'],'unknown');self.assertEqual(self.count('changes'),0);self.assertEqual(self.cp.recover_local(a,t,verified_worker_exit=True),'pending');_,u=self.claimed();self.cp.commit_local(a,u,effect)
    def test_crash_after_commit_receipt(self):
        a,t=self.claimed();self.child("""import os,sys
from stepseal_sqlite import Checkpoints
cp=Checkpoints(sys.argv[1],clock=lambda:1000,daily_limit=3,application_tables=('changes','keys','events'))
def effect(s,o):s.insert('changes',{'item':o});return {'item':o}
cp.commit_local(sys.argv[2],sys.argv[3],effect);os._exit(48)
""",a,t,48);self.assertEqual(self.cp.recover_local(a,t,verified_worker_exit=True),'committed');self.assertEqual(self.cp.receipt(a)['result'],{'item':'alpha'});self.assertEqual(self.count('changes'),1)
    def test_lost_claim_response_exit49(self):
        a=self.first();t=self.cp.new_token() # host retains token before child dispatch
        self.child("""import os,sys
from stepseal_sqlite import Checkpoints
cp=Checkpoints(sys.argv[1],clock=lambda:1000,daily_limit=3,application_tables=('changes','keys','events'))
assert cp.claim(sys.argv[2],sys.argv[3])['status']=='claimed';os._exit(49)
""",a,t,49);self.assertEqual(self.cp.receipt(a)['status'],'unknown');self.assertEqual(self.cp.recover_local(a,t,verified_worker_exit=True),'pending');self.assertRaises(ValueError,self.cp.claim,a,t);_,u=self.claimed();self.cp.commit_local(a,u,effect)
    def test_budget_across_restart(self):
        self.cp.create('other',['gamma'],ttl=100000)
        for _ in range(3):a,t=self.claimed();self.cp.recover_local(a,t,verified_worker_exit=True)
        self.cp=self.reopen();b=self.cp.next_step('other')['op_id'];self.assertEqual(self.claim(b)['status'],'daily budget exhausted');self.cp.daily_limit=999;self.assertEqual(self.claim(b)['status'],'daily budget exhausted');self.clock.value=86401;self.assertEqual(self.claim(b)['status'],'claimed')
    def test_deadline_before_effect(self):
        a,t=self.claimed();self.clock.value+=3601;self.assertRaises(RuntimeError,self.cp.commit_local,a,t,lambda *_:self.fail('expired callback'));self.assertEqual(self.cp.receipt(a)['status'],'not_committed')
    def test_deadline_during_effect_persists_floor(self):
        a,t=self.claimed()
        def fn(s,o):effect(s,o);self.clock.value=5000;return 'late'
        self.assertRaises(RuntimeError,self.cp.commit_local,a,t,fn);self.assertEqual(self.count('changes'),0);self.assertEqual(self.cp.receipt(a)['status'],'not_committed');self.clock.value=1005;self.assertRaises(ValueError,self.cp.next_step,'r');self.assertRaises(ValueError,self.cp.commit_local,a,t,effect)
        with closing(sqlite3.connect(self.path)) as c:self.assertEqual(c.execute('SELECT last_clock FROM ac_config').fetchone()[0],5000)
    def test_clock_rollback_inside_effect(self):
        a,t=self.claimed();self.clock.value=1010
        def f(s,o):effect(s,o);self.clock.value=1009;return 1
        self.assertRaises(ValueError,self.cp.commit_local,a,t,f);self.assertEqual(self.count('changes'),0);self.assertRaises(ValueError,self.cp.recover_local,a,t,verified_worker_exit=True)
    def test_guard_no_raw_sql_or_internal_tables(self):
        a,t=self.claimed();seen=[]
        def f(s,o):
            seen.append(not hasattr(s,'execute') and not hasattr(s,'commit'));s.insert('ac_daily_usage',{'day':'x','attempts':1})
        self.assertRaises(ValueError,self.cp.commit_local,a,t,f);self.assertEqual(seen,[True]);self.assertEqual(self.count('ac_daily_usage'),1);self.assertEqual(self.cp.receipt(a)['status'],'unknown')
    def test_invalid_result_rolls_back(self):
        a,t=self.claimed()
        def huge(s,o):effect(s,o);return 'x'*65537
        self.assertRaises(ValueError,self.cp.commit_local,a,t,huge);self.assertEqual(self.count('changes'),0);self.assertEqual(self.cp.receipt(a)['status'],'unknown')
    def test_config_and_clock_fail_closed(self):
        self.assertRaises(ValueError,Checkpoints,self.path,clock=self.clock,daily_limit=4,application_tables=TABLES);self.clock.value=999;self.assertRaises(ValueError,self.cp.next_step,'r');self.assertRaises(ValueError,Checkpoints,'');self.assertRaises(ValueError,Checkpoints,':memory:')
    def test_exhausted_attempts_and_consumed_callback(self):
        self.cp.create('single',['x'],max_attempts=1);a=self.cp.next_step('single')['op_id'];t=self.claim(a)['claim_token'];calls=[]
        def fail(s,o):calls.append(1);raise RuntimeError('failure')
        self.assertRaises(RuntimeError,self.cp.commit_local,a,t,fail);self.assertRaises(ValueError,self.cp.commit_local,a,t,fail);self.assertEqual(calls,[1]);self.assertEqual(self.cp.recover_local(a,t,verified_worker_exit=True),'failed');self.assertIsNone(self.cp.next_step('single'))
    def test_rollback_conflict_caught_then_repeat(self):
        a,t=self.claimed();caught=[]
        def f(s,o):
            s.insert('events',{'item':o})
            try:s.insert('keys',{'k':o})
            except sqlite3.IntegrityError:caught.append('constraint')
            try:s.insert('events',{'item':o})
            except RuntimeError:caught.append('poisoned')
            return 1
        self.assertRaises(RuntimeError,self.cp.commit_local,a,t,f);self.assertEqual(caught,['constraint','poisoned']);self.assertEqual(self.count('events'),0);self.assertEqual(self.cp.receipt(a)['status'],'unknown');self.cp.recover_local(a,t,verified_worker_exit=True);_,u=self.claimed();self.cp.commit_local(a,u,lambda s,o:s.insert('events',{'item':o}));self.assertEqual(self.count('events'),1)
    def test_trigger_and_ddl_refused(self):
        a,t=self.claimed()
        with closing(sqlite3.connect(self.path)) as c:c.execute('CREATE TRIGGER bad AFTER INSERT ON changes BEGIN SELECT 1; END;');c.commit()
        self.assertRaises(ValueError,self.cp.commit_local,a,t,effect);self.assertEqual(self.count('changes'),0)
        with closing(sqlite3.connect(self.path)) as c:self.assertEqual(len(c.execute('PRAGMA table_info(ac_daily_usage)').fetchall()),2)
    def test_mutable_operations_snapshot(self):
        operations=['approved'];arrived=threading.Event();go=threading.Event()
        def clock():arrived.set();go.wait(3);return 1000
        self.cp.clock=clock
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            job=pool.submit(self.cp.create,'race',operations);self.assertTrue(arrived.wait(3));operations[0]='substituted';go.set();job.result(3)
        self.cp.clock=self.clock;self.cp.create('race',['approved']);self.assertEqual(self.cp.next_step('race')['operation'],'approved')
    def test_done_missing_receipt_unknown_everywhere(self):
        a,t=self.claimed();self.cp.commit_local(a,t,effect)
        with closing(sqlite3.connect(self.path)) as c:c.execute('DELETE FROM ac_local_effect WHERE op_id=?',(a,));c.commit()
        self.assertEqual(self.cp.receipt(a)['status'],'unknown');self.assertRaises(UnknownReceipt,self.cp.claim,a,self.cp.new_token());self.assertRaises(UnknownReceipt,self.cp.commit_local,a,t,effect);self.assertRaises(UnknownReceipt,self.cp.recover_local,a,t,verified_worker_exit=True)
    def test_external_metadata_inconsistency_fails_closed(self):
        with closing(sqlite3.connect(self.path)) as c:c.execute("UPDATE ac_step SET operation='substituted' WHERE workflow_id='r' AND n=0");c.commit()
        self.assertRaises(ValueError,self.cp.create,'r',['alpha','beta']);self.assertRaises(UnknownReceipt,self.cp.next_step,'r')
    def test_completed_workflow_missing_receipt(self):
        a,t=self.claimed();self.cp.commit_local(a,t,effect);b,u=self.claimed();self.cp.commit_local(b,u,effect)
        with closing(sqlite3.connect(self.path)) as c:c.execute('DELETE FROM ac_local_effect WHERE op_id=?',(a,));c.commit()
        self.assertRaises(UnknownReceipt,self.cp.workflow_status,'r');self.assertRaises(UnknownReceipt,self.cp.next_step,'r')
    def test_callback_error_observed_deadline_persists(self):
        a,t=self.claimed()
        def fn(s,o):effect(s,o);self.clock.value=5000;raise ValueError('failure after deadline')
        self.assertRaises(ValueError,self.cp.commit_local,a,t,fn);self.assertEqual(self.count('changes'),0);self.assertEqual(self.cp.receipt(a)['status'],'not_committed');self.clock.value=1005;self.assertRaises(ValueError,self.cp.next_step,'r')
    def floor(self):
        with closing(sqlite3.connect(self.path)) as c:return c.execute('SELECT last_clock FROM ac_config').fetchone()[0]
    def test_reopen_persists_observed_clock(self):
        self.clock.value=1200;self.cp=self.reopen();self.assertEqual(self.floor(),1200);self.clock.value=1100;self.assertRaises(ValueError,self.reopen)
    def test_failed_spec_and_unknown_workflow_persist_observed_clock(self):
        self.clock.value=1200;self.assertRaises(ValueError,self.cp.create,'r',['wrong']);self.assertEqual(self.floor(),1200)
        self.clock.value=1300;self.assertRaises(ValueError,self.cp.next_step,'missing');self.assertEqual(self.floor(),1300)
        self.clock.value=1250;self.assertRaises(ValueError,self.reopen)
    def test_repeated_token_failure_persists_observed_clock(self):
        a,t=self.claimed();self.cp.recover_local(a,t,verified_worker_exit=True);self.clock.value=1010;self.assertRaises(ValueError,self.cp.claim,a,t);self.assertEqual(self.floor(),1010);self.clock.value=1001;self.assertRaises(ValueError,self.cp.claim,a,self.cp.new_token())
    def test_failed_reopen_after_valid_clock_sample(self):
        values=iter([1300,OSError('clock provider temporarily unavailable')])
        def clock():
            value=next(values)
            if isinstance(value,Exception):raise value
            return value
        self.assertRaises(ClockUnavailable,Checkpoints,self.path,clock=clock,daily_limit=3,application_tables=TABLES);self.assertEqual(self.floor(),1300);self.clock.value=1250;self.assertRaises(ValueError,self.reopen)
    def test_deadline_observation_then_provider_failure(self):
        self.cp.create('short',['x'],ttl=10);a=self.cp.next_step('short')['op_id'];t=self.claim(a)['claim_token'];values=iter([1001,1002,1011,OSError('clock provider unavailable')])
        def clock():
            value=next(values)
            if isinstance(value,Exception):raise value
            return value
        self.cp.clock=clock;self.assertRaises(RuntimeError,self.cp.commit_local,a,t,effect);self.assertEqual(self.floor(),1011);self.assertEqual(self.count('changes'),0);self.assertEqual(self.cp.receipt(a)['status'],'not_committed');self.assertEqual(self.cp.workflow_status('short')['state'],'failed');self.clock.value=1005;self.cp.clock=self.clock;self.assertRaises(ValueError,self.cp.next_step,'r');self.clock.value=1012;self.assertIsNotNone(self.cp.next_step('r'))
    def test_clock_unavailable_before_commit_holds_claim(self):
        a,t=self.claimed();self.clock.value=1200;self.cp=self.reopen()
        def unavailable():raise OSError('temporary clock source failure')
        self.cp.clock=unavailable;calls=[];self.assertRaises(ClockUnavailable,self.cp.commit_local,a,t,lambda *_:calls.append(1));self.assertEqual(calls,[]);self.assertEqual(self.cp.receipt(a)['status'],'unknown');self.assertEqual(self.floor(),1200)
        self.cp.clock=self.clock;self.assertEqual(self.cp.recover_local(a,t,verified_worker_exit=True),'pending');_,u=self.claimed();self.cp.commit_local(a,u,effect);self.assertEqual(self.count('changes'),1)
    def test_clock_unavailable_during_callback_rolls_back(self):
        a,t=self.claimed();self.clock.value=1250
        def bad():raise OSError('clock unavailable')
        def fn(s,o):effect(s,o);self.cp.clock=bad;return 1
        self.assertRaises(ClockUnavailable,self.cp.commit_local,a,t,fn);self.assertEqual(self.count('changes'),0);self.assertEqual(self.floor(),1250);self.assertEqual(self.cp.receipt(a)['status'],'unknown');self.cp.clock=self.clock;self.assertRaises(ValueError,self.cp.commit_local,a,t,effect);self.assertEqual(self.cp.recover_local(a,t,verified_worker_exit=True),'pending')
    def test_prior_receipt_missing_blocks_successor_claim_and_status(self):
        a,t=self.claimed();self.cp.commit_local(a,t,effect);b=self.first()
        with closing(sqlite3.connect(self.path)) as c:c.execute('DELETE FROM ac_local_effect WHERE op_id=?',(a,));c.commit()
        self.assertRaises(UnknownReceipt,self.cp.next_step,'r');self.assertRaises(UnknownReceipt,self.cp.workflow_status,'r');self.assertRaises(UnknownReceipt,self.cp.claim,b,self.cp.new_token());self.assertEqual(self.cp.receipt(b)['status'],'unknown');self.assertEqual(self.count('changes'),1)
    def test_prior_receipt_inconsistent_after_claim_blocks_callback(self):
        a,t=self.claimed();self.cp.commit_local(a,t,effect);b,u=self.claimed();calls=[]
        with closing(sqlite3.connect(self.path)) as c:c.execute('UPDATE ac_local_effect SET result=? WHERE op_id=?',('null',a));c.commit()
        self.assertRaises(UnknownReceipt,self.cp.commit_local,b,u,lambda *_:calls.append(1));self.assertEqual(calls,[]);self.assertRaises(UnknownReceipt,self.cp.recover_local,b,u,verified_worker_exit=True);self.assertEqual(self.cp.receipt(b)['status'],'unknown');self.assertEqual(self.count('changes'),1)
    def test_floor_persistence_failure_holds_instance(self):
        self.clock.value=1200;original=self.cp._persist_floor
        def unavailable(now):raise sqlite3.OperationalError('synthetic storage unavailable')
        self.cp._persist_floor=unavailable
        with self.assertRaises(ClockUnavailable) as error:self.cp.create('r',['wrong'])
        self.assertEqual(error.exception.observed_floor,1200);self.assertRaises(ClockUnavailable,self.cp.next_step,'r');self.cp._persist_floor=original;self.clock.value=1300;self.assertEqual(self.cp.reconcile_clock(1200),1300);self.assertEqual(self.floor(),1300);self.assertIsNotNone(self.cp.next_step('r'))
    def test_canonical_json_tuple(self):
        a,t=self.claimed();self.assertEqual(self.cp.commit_local(a,t,lambda s,o:(1,2)),[1,2]);self.assertEqual(self.claim(a)['result'],[1,2]);self.assertEqual(self.cp.receipt(a)['result'],[1,2])
    def test_read_lock_unknown_bounded(self):
        a,t=self.claimed();start=time.monotonic()
        with closing(sqlite3.connect(self.path,isolation_level=None)) as c:
            c.execute('BEGIN EXCLUSIVE');r=self.cp.receipt(a);c.rollback()
        self.assertEqual(r['status'],'unknown');self.assertLess(time.monotonic()-start,2)
    def test_capability_restricts_ungranted_table_and_no_raw_sql(self):
        a,t=self.claimed()
        def f(s,o):s.insert('events',{'item':o});self.assertFalse(hasattr(s,'execute'));s.update('ac_step',{'operation':'x'},where={'op_id':a})
        self.assertRaises(ValueError,self.cp.commit_local,a,t,f);self.assertEqual(self.count('events'),0)
    def test_structured_update_delete_select(self):
        a,t=self.claimed()
        def f(s,o):s.insert('events',{'item':'old'});s.update('events',{'item':'new'},where={'item':'old'});out=s.select('events',['item'],where={'item':'new'});s.delete('events',where={'item':'new'});return out
        self.assertEqual(self.cp.commit_local(a,t,f),[{'item':'new'}]);self.assertEqual(self.count('events'),0)
if __name__=='__main__':unittest.main()
