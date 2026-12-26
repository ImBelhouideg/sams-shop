"""Run from repository root with the project's Python environment."""
import collections
import concurrent.futures
import http.client
import json
import os
import pathlib
import secrets
import statistics
import subprocess
import sys
import time
from urllib.parse import urlsplit

import psycopg
import redis

clock = time.monotonic
sleep = time.sleep
project = 'f9' + secrets.token_hex(5)
image = 'sams-shop:11433a6a7e110993710fb02660b193c2757110d6'
fixture = urlsplit(next(line.split('"')[3] for line in pathlib.Path('test_app.py').read_text().splitlines()
                        if line.startswith('os.environ["DATABASE_URL"]')))
user = fixture.username
env = dict(APP_ENV='prod', PORT='8080', SECRET_KEY=secrets.token_hex(32),
           DATABASE_URL=f'postgresql://{fixture.netloc.split("@")[0]}@postgres/shop9',
           REDIS_URL='redis://redis:6379/0', CELERY_BROKER_URL='redis://broker:6379/1',
           CELERY_VISIBILITY_TIMEOUT='30', EMAIL_SIMULATION_DELAY='5')
def service(name, port, **kw):
    return dict(image=name, ports=[f'127.0.0.1:{port}'], **kw)

services = dict(
    postgres=service('postgres:17.6','15432:5432', environment=dict(
        POSTGRES_DB=fixture.path[1:], POSTGRES_USER=user, POSTGRES_PASSWORD=fixture.password)),
    redis=service('redis:7.4.2','16379:6379'),
    broker=service('redis:7.4.2','26379:6379'),
    web=service(image,'18081-18082:8080',environment=env),
    nginx=service('nginx:1.27.5','18080:8080',volumes=['./nginx.conf:/etc/nginx/nginx.conf:ro']),
    dispatcher=dict(image=image,environment=env,command='python dispatcher.py'),
    worker=dict(image=image,environment=env,command='celery -A tasks.celery_app worker --loglevel=INFO --concurrency=2 --time-limit=25 --soft-time-limit=20'))
def docker(*args, data=None):
    p = subprocess.run((['docker-compose',*args[1:]] if data else ['docker',*args]),input=data,capture_output=True,timeout=100)
    if p.returncode:
        raise RuntimeError(args, p.stderr.decode(errors='replace')[-400:] .replace(fixture.password,'***').replace(env['SECRET_KEY'],'***'))
    return p.stdout.decode().strip()

def compose(*args):
    return docker('compose','-p',project,'-f','-',*args,data=json.dumps(dict(services=services)).encode())

def name(s):
    return project+'-'+s+'-1'

def wait(fn, timeout=40):
    end=clock()+timeout
    while clock()<end:
        try:
            result=fn()
            if result:
                return result
        except (OSError,http.client.HTTPException,psycopg.OperationalError,redis.ConnectionError):
            pass
        sleep(.05)
    raise TimeoutError(fn.__name__)

def setup():
    print(project)
    compose('up','-d','--pull','never','postgres','redis','broker')
    wait(lambda: docker('inspect','-f','{{.State.Running}}',name('postgres'))=='true')
    wait(lambda: psycopg.connect(fixture.geturl(),connect_timeout=2)).close()
    wait(redis.Redis(port=16379).ping)
    wait(broker.ping)
    testenv={k:v for k,v in os.environ.items() if not k.startswith('SAM_SHOP_TEST_')}
    p=subprocess.run([sys.executable,'-m','unittest','discover'],env=testenv,capture_output=True,timeout=120)
    print(p.stderr.decode(errors='replace').splitlines()[-3:])
    assert p.returncode==0
    docker('exec',name('postgres'),'createdb','-U',user,'shop9')
    compose('run','--rm','--no-deps','web','python','init_db.py')
    compose('up','-d','--scale','web=2','web','nginx')
    compose('create','worker','dispatcher')
    for c in [web,project+'-web-2',worker,dispatcher]:
        assert docker('inspect','-f','{{.Image}}',c)==docker('image','inspect','-f','{{.Id}}',image)
    print('images OK')

web,worker,dispatcher=map(name,['web','worker','dispatcher'])
broker=redis.Redis(port=26379,db=1)
# scenarios
def fetch(port,path,cookie='',body=None):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=15 if body else 2)
    conn.request('POST' if body is not None else 'GET',path,body,
                 {'Cookie':cookie,'Content-Type':'application/x-www-form-urlencoded'})
    r=conn.getresponse()
    data=r.read()
    conn.close()
    return r.status,r.getheader('Set-Cookie','').split(';')[0],r.getheader('X-Instance-ID'),data

def add(port):
    status,cookie,*_=fetch(port,'/cart/add/1',body='')
    assert status==302 and cookie
    return cookie

def checkout(port,cookie):
    t=clock()
    status=fetch(port,'/checkout',cookie,'customer_name=Lab&customer_email=test%40example.org')[0]
    print('checkout',status,ms(t))
    assert status==302

def ms(t):
    return round(1000*(clock()-t))

def ready(port):
    wait(lambda:fetch(port,'/health/ready')[0]==200)

def log(c):
    return subprocess.run(['docker','logs',c],stderr=subprocess.STDOUT,stdout=subprocess.PIPE).stdout

def verify():
    db=psycopg.connect(fixture._replace(path='/shop9').geturl(),autocommit=True)
    def sql(q):
        return db.execute(q).fetchall()
    def state(i):
        rows=sql(f"""select e.status,e.attempts,n.status,n.attempts from notifications n
                     join outbox_events e using(notification_id) where n.order_id={i}""")
        assert len(rows)==1 and sql('select count(*) from orders')[0][0]==i
        return rows[0]
    def done(i):
        wait(lambda:state(i)[2]=='completed',120)
        print(i,state(i),sql('select count(*) from order_items'))
        assert state(i)[0]=='published'
    def start(c,check):
        t=clock()
        docker('start',c)
        wait(check)
        elapsed=ms(t)
        print(c,elapsed)
        return elapsed

    a=int(docker('port',web,'8080/tcp').split(':')[-1])
    b=int(docker('port',project+'-web-2','8080/tcp').split(':')[-1])
    ready(b)
    times=[[],[],[]]
    for i in range(1,4):
        docker('stop',web)
        times[0].append(start(web,lambda:fetch(a,'/health/ready')[0]==200))
        checkout(a,add(a))
        print(state(i))
        times[1].append(start(dispatcher,lambda:state(i)[0]=='published'))
        times[2].append(start(worker,lambda:state(i)[2]=='processing'))
        done(i)
        if i<3:
            docker('stop','-t','45',worker,dispatcher)
    for series in times:
        print(series,min(series),statistics.median(series),max(series))

    saved=add(a)
    def cart(port):
        status,cookie,instance,data=fetch(port,'/cart',saved)
        if status==200:
            assert cookie==saved and b'quantity_1' in data and b'Canvas Tote Bag' in data
        return status,instance
    assert cart(a)[0]==200
    customer=add(a); previous=log(web).lower().count(b'handling signal: term')
    pool=concurrent.futures.ThreadPoolExecutor(2)
    with db.transaction():
        db.execute('LOCK TABLE orders IN ACCESS EXCLUSIVE MODE')
        request=pool.submit(checkout,a,customer)
        wait(lambda:sql("select 1 from pg_locks where relation='orders'::regclass and mode='RowExclusiveLock' and not granted"))
        stop=pool.submit(docker,'stop','-t','35',web)
        wait(lambda:log(web).lower().count(b'handling signal: term')>previous,10)
        sleep(3)
        assert not request.done()
    request.result()
    stop.result()
    print('exit',docker('inspect','-f','{{.State.ExitCode}}',web),cart(b),state(4))
    print(sql('select id,total,quantity from orders join (select order_id,quantity from order_items) x on id=order_id order by id'))
    docker('start',web)
    ready(a)
    done(4)
    sleep(11)
    ready(18080)
    ids={p:{fetch(p,'/health/live')[2] for _ in range(30)} for p in (a,b)}
    print(ids)
    counts=collections.Counter()
    successes=[]
    t=clock()
    for j in range(180):
        if clock()-t>55:
            break
        if j==40:
            stop=pool.submit(docker,'stop','-t','35',web)
        try:
            result=cart(18080)
            if result[0]==200:
                successes.append(clock())
        except (OSError,http.client.HTTPException):
            result='connection'
        counts[result]+=1
        sleep(.06)
    stop.result()
    print(counts,ms(t),round(max(y-x for x,y in zip(successes,successes[1:]))*1000),cart(18080))
    docker('start',web)
    ready(a)
    print(cart(a))

    checkout(b,add(b))
    wait(lambda:state(5)[2]=='processing')
    print(state(5),broker.hlen('unacked'))
    t=clock()
    docker('kill','-s','SIGKILL',worker)
    print('kill',ms(t),state(5),broker.hlen('unacked'),docker('inspect','-f','{{.State.ExitCode}}',worker))
    restart=clock()
    docker('start',worker)
    done(5)
    print('recovery',ms(t),ms(restart),broker.hlen('unacked'))
    ready(b)
    print('redis',redis.Redis(port=16379).ping(),broker.ping())
    docker('stop',name('broker'))
    checkout(b,add(b))
    print(state(6),cart(b))
    wait(lambda:state(6)[0]=='publishing')
    print(state(6))
    wait(lambda:state(6)[0]=='pending' and state(6)[1]>0,90)
    print('failed',state(6))
    t=clock()
    docker('start',name('broker'))
    wait(lambda:state(6)[0]=='published',90)
    print('published',ms(t),state(6))
    done(6)
    print('recovered',ms(t),sql("select order_id,count(*) from notifications where status='completed' group by order_id"))
    sleep(1)
    logs=log(worker)
    for token in [b'Connection to broker lost',b'Cannot connect',b'Connected to',b'received',b'succeeded']:
        print(token,logs.count(token))
    print('dispatcher log bytes',len(log(dispatcher)))

# entry
if __name__=='__main__':
    try:
        setup()
        verify()
    finally:
        compose('down','-v')
