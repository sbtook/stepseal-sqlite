from pathlib import Path
from contextlib import closing
import sqlite3
import tempfile
from stepseal_sqlite import Checkpoints


def effect(sql,operation):
    sql.insert('processed',{'item':operation})
    return {'processed':operation}


def one(cp,workflow):
    step=cp.next_step(workflow)
    if step is None:return None
    # A real host must persist this token before dispatching a worker. This synchronous demo
    # keeps the token in its own stack and does not dispatch any independent worker.
    token=cp.new_token();claim=cp.claim(step['op_id'],token)
    if claim['status']!='claimed':raise RuntimeError(claim['status'])
    cp.commit_local(step['op_id'],token,effect)
    return cp.receipt(step['op_id'])


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:
        path=Path(root)/'example.sqlite'
        with closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE processed(item TEXT PRIMARY KEY)');db.commit()
        a=Checkpoints(path,application_tables=('processed',));a.create('sample',['record-a','record-b','record-c'])
        print(one(a,'sample'));print(one(a,'sample'));del a
        b=Checkpoints(path,application_tables=('processed',));print(one(b,'sample'));assert one(b,'sample') is None;assert b.workflow_status('sample')['state']=='done'
        with closing(sqlite3.connect(path)) as db:print('Final application rows:',db.execute('SELECT item FROM processed ORDER BY item').fetchall())
