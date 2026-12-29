"""Ordered local SQLite effects with explicit claim fencing and narrow SQL capability.

Trusted-host library, not an untrusted Python sandbox or external effect executor.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import re
import sqlite3
import time
import secrets
import threading


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _identifier(value):
    if type(value) is not str or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}',value):
        raise ValueError('invalid SQL identifier')
    return '"'+value+'"'


def _table(value):
    _identifier(value)
    if value.casefold().startswith(('ac_','sqlite_')):raise ValueError('reserved table')
    return value


def _id(value):
    if type(value) is not str or not 1<=len(value)<=100:raise ValueError('invalid ID')
    return value


def _token(value):
    if type(value) is not str or not re.fullmatch(r'[0-9a-f]{32}',value):raise ValueError('use a fresh host-generated claim token')
    return value


class UnknownReceipt(RuntimeError):
    """A durable result is inconsistent or unavailable; do not infer rollback."""


class ClockUnavailable(RuntimeError):
    """Trusted clock could not be read or its observation could not be persisted."""
    def __init__(self,message,*,observed_floor=None):
        super().__init__(message);self.observed_floor=observed_floor


class LocalSQL:
    """A narrow same-connection application-table capability, for trusted Python only.

    No arbitrary SQL, DDL, transaction controls or connection/cursor exposure. Any failed
    operation poisons the whole callback, including when user code catches the exception.
    """
    def __init__(self,connection,tables):
        self.__conn=connection;self.__tables=frozenset(tables);self.__failed=False;self.__active=True

    def _ready(self):
        if not self.__active or self.__failed or not self.__conn.in_transaction:
            self.__failed=True;raise RuntimeError('local SQL capability poisoned or closed')

    def _perform(self,fn):
        try:
            self._ready();r=fn();self._ready();return r
        except BaseException:
            self.__failed=True;raise

    def _allowed(self,table):
        if _table(table) not in self.__tables:raise ValueError('table not granted')
        return _identifier(table)

    @staticmethod
    def _mapping(values,*,empty=False):
        if type(values)is not dict or (not values and not empty) or len(values)>64:raise ValueError('invalid column mapping')
        for name,value in values.items():
            _identifier(name)
            if type(value) not in (str,int,float,bytes,type(None)):raise ValueError('invalid SQL value')
            if type(value)is float and not math.isfinite(value):raise ValueError('nonfinite SQL value')
        return dict(values)

    def _where(self,where,*,empty=False):
        w=self._mapping(where,empty=empty);terms=[];params=[]
        for k,v in w.items():
            terms.append(_identifier(k)+(' IS NULL' if v is None else ' = ?'))
            if v is not None:params.append(v)
        return (' WHERE '+' AND '.join(terms) if terms else ''),params

    def select(self,table,columns,*,where=None,limit=100):
        def op():
            if type(columns) not in (list,tuple) or not 1<=len(columns)<=64 or len(set(columns))!=len(columns) or type(limit)is not int or not 1<=limit<=1000:raise ValueError('bounded selection required')
            cols=','.join(_identifier(x) for x in columns);q,p=self._where({} if where is None else where,empty=True)
            return [dict(x) for x in self.__conn.execute('SELECT '+cols+' FROM '+self._allowed(table)+q+' LIMIT ?',(*p,limit))]
        return self._perform(op)

    def insert(self,table,values):
        def op():
            v=self._mapping(values);cols=','.join(_identifier(x) for x in v);marks=','.join('?' for _ in v)
            return self.__conn.execute('INSERT OR ABORT INTO '+self._allowed(table)+' ('+cols+') VALUES ('+marks+')',tuple(v.values())).rowcount
        return self._perform(op)

    def update(self,table,values,*,where):
        def op():
            v=self._mapping(values);q,p=self._where(where);sets=','.join(_identifier(x)+' = ?' for x in v)
            return self.__conn.execute('UPDATE OR ABORT '+self._allowed(table)+' SET '+sets+q,(*v.values(),*p)).rowcount
        return self._perform(op)

    def delete(self,table,*,where):
        def op():
            q,p=self._where(where);return self.__conn.execute('DELETE FROM '+self._allowed(table)+q,p).rowcount
        return self._perform(op)

    def _finish(self):
        self._ready();self.__active=False

    def _close(self):self.__active=False


class Checkpoints:
    """Persistent ordered local tasks. A host must store the token *before* starting a worker."""
    def __init__(self,path,*,clock=time.time,daily_limit=100,application_tables=()):
        if type(daily_limit)is not int or not 1<=daily_limit<=100000:raise ValueError('invalid daily limit')
        self.path=os.fspath(path)
        if type(self.path)is not str or not self.path.strip() or self.path==':memory:':raise ValueError('use a persistent database path')
        if type(application_tables) not in (list,tuple):raise ValueError('explicit application table list required')
        tables=tuple(application_tables)
        if len(tables)>64 or len({x.casefold() for x in map(_table,tables)})!=len(tables):raise ValueError('invalid table grant')
        self._tables=tuple(sorted(tables));self.clock=clock;self._observations=ContextVar('clock_observations',default=None);self._clock_lock=threading.Lock();self._memory_floor=None;self._clock_hold=False
        with self._tx() as c:
            for statement in (
                "CREATE TABLE IF NOT EXISTS ac_workflow(id TEXT PRIMARY KEY,spec TEXT NOT NULL,deadline REAL NOT NULL,status TEXT NOT NULL CHECK(status IN ('active','done','failed')))",
                "CREATE TABLE IF NOT EXISTS ac_step(op_id TEXT PRIMARY KEY,workflow_id TEXT NOT NULL REFERENCES ac_workflow(id),n INTEGER NOT NULL,operation TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('pending','running','done','failed')),attempts INTEGER NOT NULL DEFAULT 0,max_attempts INTEGER NOT NULL,claim_token TEXT UNIQUE,started INTEGER NOT NULL DEFAULT 0,result TEXT,reason TEXT,UNIQUE(workflow_id,n))",
                "CREATE TABLE IF NOT EXISTS ac_claim_history(token TEXT PRIMARY KEY,op_id TEXT NOT NULL REFERENCES ac_step(op_id))",
                "CREATE TABLE IF NOT EXISTS ac_local_effect(op_id TEXT PRIMARY KEY REFERENCES ac_step(op_id),result TEXT NOT NULL)",
                "CREATE TABLE IF NOT EXISTS ac_daily_usage(day TEXT PRIMARY KEY,attempts INTEGER NOT NULL)",
                "CREATE TABLE IF NOT EXISTS ac_config(id INTEGER PRIMARY KEY CHECK(id=1),schema_version INTEGER NOT NULL,daily_limit INTEGER NOT NULL,last_clock REAL NOT NULL,application_tables TEXT NOT NULL)",
            ):c.execute(statement)
            # No legacy schema migration or silent replacement.
            cols={r['name'] for r in c.execute('PRAGMA table_info(ac_config)')}
            if 'application_tables' not in cols:raise ValueError('unsupported schema; new candidate requires new DB')
            c.execute('INSERT OR IGNORE INTO ac_config(id,schema_version,daily_limit,last_clock,application_tables) VALUES(1,2,?,?,?)',(daily_limit,self._now(),_json(self._tables)))
            if tuple(c.execute('SELECT schema_version,daily_limit,application_tables FROM ac_config WHERE id=1').fetchone())!=(2,daily_limit,_json(self._tables)):raise ValueError('database configuration mismatch')
            self._time(c)
            self._check_tables(c)

    @staticmethod
    def new_token():return secrets.token_hex(16)

    @contextmanager
    def _tx(self,*,read=False):
        if not read and self._clock_hold:raise ClockUnavailable('prior clock floor persistence unavailable; host reconciliation required',observed_floor=self._memory_floor)
        c=sqlite3.connect(self.path,timeout=.25 if read else 5,isolation_level=None,cached_statements=0)
        c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON')
        observed=[];marker=self._observations.set(observed)
        try:
            c.execute('BEGIN' if read else 'BEGIN IMMEDIATE')
            yield c
            if observed and not read:c.execute('UPDATE ac_config SET last_clock=max(last_clock,?) WHERE id=1',(max(observed),))
            c.commit()
        except BaseException as exc:
            c.rollback()
            # A failed business/configuration transaction must not erase a clock value
            # already observed. Only update an existing valid config; do not initialize
            # a failed/foreign schema. The raw second transaction makes no new observation.
            if observed:
                try:self._persist_floor(max(observed))
                except (sqlite3.Error,ClockUnavailable) as err:
                    self._clock_hold=True
                    raise ClockUnavailable('clock floor persistence failed; suspend mutation and reconcile',observed_floor=max(observed)) from err
            raise
        finally:self._observations.reset(marker);c.close()

    def _persist_floor(self,now):
        c=sqlite3.connect(self.path,timeout=5,isolation_level=None,cached_statements=0)
        try:
            c.execute('BEGIN IMMEDIATE')
            cols={r[1] for r in c.execute('PRAGMA table_info(ac_config)')};persisted=None
            if {'id','schema_version','last_clock','application_tables'}<=cols:
                row=c.execute('SELECT schema_version FROM ac_config WHERE id=1').fetchone()
                if row is not None and row[0]==2:
                    c.execute('UPDATE ac_config SET last_clock=max(last_clock,?) WHERE id=1',(now,));persisted=c.execute('SELECT last_clock FROM ac_config WHERE id=1').fetchone()[0]
            c.commit();return persisted
        except BaseException:c.rollback();raise
        finally:c.close()

    def _now(self):
        try:now=self.clock()
        except Exception as exc:raise ClockUnavailable('trusted clock unavailable; suspend mutation') from exc
        if type(now) not in (int,float) or not math.isfinite(now) or not 0<=now<=253402300799:raise ClockUnavailable('invalid trusted clock; suspend mutation')
        value=float(now);observed=self._observations.get()
        if observed is not None:observed.append(value)
        with self._clock_lock:
            if self._memory_floor is not None and value<self._memory_floor:raise ValueError('clock moved backwards')
            self._memory_floor=value
        return value

    def reconcile_clock(self,minimum_observed):
        """Trusted host supplies its retained minimum clock observation after persistence failure.

        Does not alter claims or authorize retry. If no floor evidence survived a failed
        persistence, stop and reconcile manually rather than guessing a lower time.
        """
        if type(minimum_observed) not in (int,float) or not math.isfinite(minimum_observed) or minimum_observed<0:raise ValueError('valid retained clock floor required')
        now=self._now()
        if now<minimum_observed:raise ClockUnavailable('clock below retained observation',observed_floor=minimum_observed)
        try:persisted=self._persist_floor(now)
        except sqlite3.Error as exc:raise ClockUnavailable('clock floor still unavailable',observed_floor=now) from exc
        if persisted is None or now<persisted:raise ClockUnavailable('clock or configuration not reconciled',observed_floor=persisted)
        self._clock_hold=False
        return now

    def _time(self,c,now=None):
        now=self._now() if now is None else now;floor=c.execute('SELECT last_clock FROM ac_config WHERE id=1').fetchone()[0]
        if now<floor:raise ValueError('clock moved backwards')
        c.execute('UPDATE ac_config SET last_clock=? WHERE id=1',(now,));return now

    def _check_tables(self,c):
        # Fail closed on views/virtual tables/triggers and FK cascades in the grant. No DDL in callbacks.
        names=[]
        grant=tuple(json.loads(c.execute('SELECT application_tables FROM ac_config WHERE id=1').fetchone()[0]))
        for name in grant:
            _table(name)
            row=c.execute("SELECT type,sql FROM sqlite_master WHERE name=?",(name,)).fetchone()
            if not row or row['type']!='table' or not row['sql'] or not re.match(r'(?i)^CREATE TABLE\s',row['sql']):raise ValueError('grant requires precreated ordinary tables')
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name=?",(name,)).fetchone():raise ValueError('triggers not supported in granted tables')
            if c.execute('PRAGMA foreign_key_list('+_identifier(name)+')').fetchone():raise ValueError('foreign key effects not supported in granted tables')
            names.append(name)
        # Authorizer also refuses any ungranted-table operation from an inbound FK/trigger.
        return frozenset(names)

    def create(self,run_id,operations,*,ttl=3600,max_attempts=3):
        _id(run_id)
        if type(operations)is not list:raise ValueError('operations list required')
        snapshot=tuple(operations)
        if not 1<=len(snapshot)<=100 or any(type(x)is not str or not 1<=len(x)<=300 for x in snapshot) or type(ttl) not in (int,float) or not 0<ttl<=604800 or type(max_attempts)is not int or not 1<=max_attempts<=10:raise ValueError('invalid workflow')
        ttl=float(ttl);spec=_json([snapshot,ttl,max_attempts])
        with self._tx() as c:
            now=self._time(c);old=c.execute('SELECT spec FROM ac_workflow WHERE id=?',(run_id,)).fetchone()
            ids=[hashlib.sha256(_json([run_id,n,op]).encode()).hexdigest() for n,op in enumerate(snapshot)]
            if old:
                actual=[tuple(r) for r in c.execute('SELECT op_id,n,operation,max_attempts FROM ac_step WHERE workflow_id=? ORDER BY n',(run_id,))]
                expected=[(ids[n],n,op,max_attempts) for n,op in enumerate(snapshot)]
                if old['spec']!=spec or actual!=expected:raise ValueError('workflow ID or stored steps mismatch')
                self._check_history(c,run_id)
                return
            c.execute('INSERT INTO ac_workflow VALUES(?,?,?,?)',(run_id,spec,now+ttl,'active'))
            for n,op in enumerate(snapshot):c.execute('INSERT INTO ac_step(op_id,workflow_id,n,operation,status,max_attempts) VALUES(?,?,?,?,?,?)',(ids[n],run_id,n,op,'pending',max_attempts))

    @staticmethod
    def _check_steps(c,run_id,spec):
        try:
            operations,ttl,max_attempts=json.loads(spec)
            if type(operations)is not list or not 1<=len(operations)<=100 or any(type(x)is not str or not 1<=len(x)<=300 for x in operations) or type(max_attempts)is not int or not 1<=max_attempts<=10:raise ValueError('invalid stored specification')
            expected=[(hashlib.sha256(_json([run_id,n,op]).encode()).hexdigest(),n,op,max_attempts) for n,op in enumerate(operations)]
            actual=[tuple(r) for r in c.execute('SELECT op_id,n,operation,max_attempts FROM ac_step WHERE workflow_id=? ORDER BY n LIMIT 101',(run_id,))]
            if actual!=expected:raise ValueError('stored steps mismatch')
        except (TypeError,ValueError) as exc:raise UnknownReceipt('inconsistent workflow specification') from exc

    def _check_history(self,c,run_id):
        unfinished=False
        for row in c.execute('SELECT * FROM ac_step WHERE workflow_id=? ORDER BY n',(run_id,)):
            if row['status']=='done':
                if unfinished:raise UnknownReceipt('inconsistent completed step order')
                self._checked_result(c,row)
            else:
                unfinished=True
                if row['result'] is not None or c.execute('SELECT 1 FROM ac_local_effect WHERE op_id=?',(row['op_id'],)).fetchone():
                    raise UnknownReceipt('inconsistent unfinished receipt')

    def _expire(self,c,run_id,now):
        w=c.execute('SELECT * FROM ac_workflow WHERE id=?',(run_id,)).fetchone()
        if not w:raise ValueError('unknown workflow')
        self._check_steps(c,run_id,w['spec']);self._check_history(c,run_id)
        if w['status']=='done':self._check_done_workflow(c,run_id)
        if w['status']=='active' and w['deadline']<=now:
            c.execute("UPDATE ac_workflow SET status='failed' WHERE id=?",(run_id,));c.execute("UPDATE ac_step SET status='failed',claim_token=NULL,reason='workflow deadline' WHERE workflow_id=? AND status IN ('pending','running')",(run_id,));return True
        return w['status']!='active'

    def next_step(self,run_id):
        _id(run_id)
        with self._tx() as c:
            if self._expire(c,run_id,self._time(c)):return None
            r=c.execute("SELECT op_id,workflow_id,n,operation,status,attempts,max_attempts FROM ac_step WHERE workflow_id=? AND status!='done' ORDER BY n LIMIT 1",(run_id,)).fetchone()
            return dict(r) if r and r['status']=='pending' else None

    def workflow_status(self,run_id):
        _id(run_id)
        with self._tx(read=True) as c:
            w=c.execute('SELECT status,deadline,spec FROM ac_workflow WHERE id=?',(run_id,)).fetchone()
            if not w:raise ValueError('unknown workflow')
            self._check_steps(c,run_id,w['spec']);self._check_history(c,run_id)
            if w['status']=='done':self._check_done_workflow(c,run_id)
            first=c.execute("SELECT op_id,status,reason FROM ac_step WHERE workflow_id=? AND status!='done' ORDER BY n LIMIT 1",(run_id,)).fetchone()
            return {'state':w['status'],'deadline':w['deadline'],'unfinished':dict(first) if first else None,'qualification':'persisted state; next_step or claim applies deadline'}

    @staticmethod
    def _checked_result(c,r):
        e=c.execute('SELECT result FROM ac_local_effect WHERE op_id=?',(r['op_id'],)).fetchone()
        if r['status']!='done' or e is None or r['result'] is None or e['result']!=r['result']:raise UnknownReceipt('inconsistent durable receipt')
        try:return json.loads(r['result'])
        except (ValueError,TypeError) as exc:raise UnknownReceipt('invalid durable result') from exc

    def _check_done_workflow(self,c,run_id):
        rows=c.execute('SELECT * FROM ac_step WHERE workflow_id=? ORDER BY n',(run_id,)).fetchall()
        if not rows:raise UnknownReceipt('completed workflow has no steps')
        for row in rows:self._checked_result(c,row)

    def claim(self,op_id,token):
        _id(op_id);_token(token)
        with self._tx() as c:
            r=c.execute('SELECT * FROM ac_step WHERE op_id=?',(op_id,)).fetchone()
            if not r:raise ValueError('unknown operation')
            self._check_history(c,r['workflow_id'])
            if r['status']=='done':return {'status':'cached','result':self._checked_result(c,r)}
            if c.execute('SELECT 1 FROM ac_local_effect WHERE op_id=?',(op_id,)).fetchone():raise UnknownReceipt('inconsistent unfinished receipt')
            now=self._time(c)
            if self._expire(c,r['workflow_id'],now):return {'status':'inactive workflow'}
            if r['status']!='pending':return {'status':'not pending'}
            if c.execute("SELECT op_id FROM ac_step WHERE workflow_id=? AND status!='done' ORDER BY n LIMIT 1",(r['workflow_id'],)).fetchone()['op_id']!=op_id:return {'status':'prior step not finished'}
            if r['attempts']>=r['max_attempts']:self._fail(c,r,'durable attempts exhausted');return {'status':'attempts exhausted'}
            day=datetime.fromtimestamp(now,timezone.utc).date().isoformat();limit=c.execute('SELECT daily_limit FROM ac_config WHERE id=1').fetchone()[0];usage=c.execute('SELECT attempts FROM ac_daily_usage WHERE day=?',(day,)).fetchone()
            if usage and usage[0]>=limit:return {'status':'daily budget exhausted'}
            if c.execute('SELECT 1 FROM ac_claim_history WHERE token=?',(token,)).fetchone():raise ValueError('claim token previously used')
            c.execute('INSERT INTO ac_claim_history VALUES(?,?)',(token,op_id));c.execute('INSERT INTO ac_daily_usage(day,attempts) VALUES(?,1) ON CONFLICT(day) DO UPDATE SET attempts=attempts+1',(day,));c.execute("UPDATE ac_step SET status='running',attempts=attempts+1,claim_token=?,started=0 WHERE op_id=?",(token,op_id));return {'status':'claimed','claim_token':token}

    @staticmethod
    def _fail(c,r,reason):
        c.execute("UPDATE ac_step SET status='failed',claim_token=NULL,reason=? WHERE op_id=?",(reason,r['op_id']));c.execute("UPDATE ac_workflow SET status='failed' WHERE id=?",(r['workflow_id'],));c.execute("UPDATE ac_step SET status='failed',reason='prior step failed' WHERE workflow_id=? AND status='pending'",(r['workflow_id'],))

    def commit_local(self,op_id,token,effect):
        _id(op_id);_token(token)
        # Durably consume the right to invoke callback before executing it. Even a rolled back
        # callback or crash before its first SQL requires verified recovery and a new claim.
        with self._tx() as c:
            r=c.execute('SELECT * FROM ac_step WHERE op_id=?',(op_id,)).fetchone()
            if not r:raise ValueError('unknown operation')
            self._check_history(c,r['workflow_id'])
            if r['status']=='done':return self._checked_result(c,r)
            if c.execute('SELECT 1 FROM ac_local_effect WHERE op_id=?',(op_id,)).fetchone():raise UnknownReceipt('inconsistent unfinished receipt')
            if r['status']!='running' or r['claim_token']!=token or r['started']:raise ValueError('stale or already consumed claim')
            expired=self._expire(c,r['workflow_id'],self._time(c))
            if not expired:c.execute('UPDATE ac_step SET started=1 WHERE op_id=?',(op_id,))
        if expired:raise RuntimeError('workflow deadline; no local effect committed')
        observed=None;why='local callback failed; verified recovery required';expired=False
        try:
            with self._tx() as c:
                r=c.execute('SELECT * FROM ac_step WHERE op_id=?',(op_id,)).fetchone()
                if r['status']!='running' or r['claim_token']!=token or r['started']!=1:raise ValueError('stale claim before callback')
                w=c.execute('SELECT * FROM ac_workflow WHERE id=?',(r['workflow_id'],)).fetchone();self._check_steps(c,r['workflow_id'],w['spec']);self._check_history(c,r['workflow_id'])
                observed=self._now();floor=c.execute('SELECT last_clock FROM ac_config WHERE id=1').fetchone()[0]
                if observed<floor:raise ValueError('clock moved backwards')
                deadline=c.execute('SELECT deadline FROM ac_workflow WHERE id=?',(r['workflow_id'],)).fetchone()[0]
                if observed>=deadline:expired=True;raise RuntimeError('workflow deadline before callback')
                tables=self._check_tables(c);cap=LocalSQL(c,tables)
                allowed={sqlite3.SQLITE_READ,sqlite3.SQLITE_INSERT,sqlite3.SQLITE_UPDATE,sqlite3.SQLITE_DELETE}
                def guard(action,arg1,arg2,db,trigger):
                    if not c.in_transaction or trigger is not None:return sqlite3.SQLITE_DENY
                    if action==sqlite3.SQLITE_SELECT:return sqlite3.SQLITE_OK
                    if action in allowed and db=='main' and arg1 in tables and not any(isinstance(x,str) and x.casefold().startswith(('ac_','sqlite_')) for x in (arg1,arg2)):
                        return sqlite3.SQLITE_OK
                    return sqlite3.SQLITE_DENY
                c.set_authorizer(guard)
                try:
                    result=effect(cap,r['operation']);cap._finish()
                finally:cap._close();c.set_authorizer(lambda *_:sqlite3.SQLITE_OK)
                if not c.in_transaction:raise RuntimeError('callback transaction lost')
                end=self._now();observed=max(observed,end)
                if end<floor or end<observed:raise ValueError('clock moved backwards during callback')
                if end>=deadline:expired=True;raise RuntimeError('workflow expired during callback')
                encoded=_json(result)
                if len(encoded.encode('utf8'))>65536:raise ValueError('receipt exceeds 64 KiB')
                self._time(c,end);c.execute('INSERT INTO ac_local_effect VALUES(?,?)',(op_id,encoded));c.execute("UPDATE ac_step SET status='done',claim_token=NULL,result=?,reason=NULL WHERE op_id=?",(encoded,op_id));
                if c.execute("SELECT 1 FROM ac_step WHERE workflow_id=? AND status!='done'",(r['workflow_id'],)).fetchone() is None:c.execute("UPDATE ac_workflow SET status='done' WHERE id=?",(r['workflow_id'],))
                return json.loads(encoded)
        except BaseException:
            # Application transaction is rolled back. Persist already observed clock and failure
            # separately; consumed claim remains fenced even if this bookkeeping is interrupted.
            try:
                failed_at=self._now()
                observed=failed_at if observed is None else max(observed,failed_at)
            except (ClockUnavailable,ValueError):pass
            with self._tx() as c:
                current=c.execute('SELECT * FROM ac_step WHERE op_id=?',(op_id,)).fetchone()
                if observed is not None:
                    c.execute('UPDATE ac_config SET last_clock=max(last_clock,?) WHERE id=1',(observed,))
                if current and current['status']=='running' and current['claim_token']==token:
                    if observed is not None:
                        deadline_now=c.execute('SELECT deadline FROM ac_workflow WHERE id=?',(current['workflow_id'],)).fetchone()[0]
                        expired=expired or observed>=deadline_now
                    if expired:self._fail(c,current,'workflow deadline; local transaction rolled back')
                    else:c.execute('UPDATE ac_step SET reason=? WHERE op_id=?',(why,op_id))
            raise

    def receipt(self,op_id):
        _id(op_id)
        try:
            with self._tx(read=True) as c:
                row=c.execute('SELECT * FROM ac_step WHERE op_id=?',(op_id,)).fetchone()
                if row is None:return {'op_id':op_id,'status':'missing'}
                self._check_history(c,row['workflow_id'])
                if row['status']=='done':return {'op_id':op_id,'status':'committed','result':self._checked_result(c,row)}
                e=c.execute('SELECT 1 FROM ac_local_effect WHERE op_id=?',(op_id,)).fetchone()
                if e or row['status']=='running':return {'op_id':op_id,'status':'unknown','step_state':row['status'],'reason':row['reason']}
                return {'op_id':op_id,'status':'not_committed','step_state':row['status'],'reason':row['reason']}
        except (sqlite3.OperationalError,UnknownReceipt):return {'op_id':op_id,'status':'unknown','reason':'receipt unavailable or inconsistent'}

    def recover_local(self,op_id,token,*,verified_worker_exit=False):
        _id(op_id);_token(token)
        if verified_worker_exit is not True:raise ValueError('old worker exit not verified')
        with self._tx() as c:
            r=c.execute('SELECT * FROM ac_step WHERE op_id=?',(op_id,)).fetchone()
            if not r:raise ValueError('unknown operation')
            self._check_history(c,r['workflow_id'])
            if r['status']=='done':self._checked_result(c,r);return 'committed'
            if r['status']!='running' or r['claim_token']!=token:raise ValueError('stale or invalid claim')
            if c.execute('SELECT 1 FROM ac_local_effect WHERE op_id=?',(op_id,)).fetchone():return 'unknown'
            if self._expire(c,r['workflow_id'],self._time(c)):return 'expired'
            if r['attempts']>=r['max_attempts']:self._fail(c,r,'durable attempts exhausted');return 'failed'
            c.execute("UPDATE ac_step SET status='pending',claim_token=NULL,started=0,reason='interrupted local transaction' WHERE op_id=?",(op_id,));return 'pending'
