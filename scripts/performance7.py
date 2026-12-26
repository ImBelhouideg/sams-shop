"""Run k6 on the temporary Compose network. Persist only aggregate metrics."""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import statistics
import subprocess
import threading

import lab6 as lab
from lab7 import isolated, save, OUT
from fresh6 import docker, run, clock, sleep, ready, http, wait

REV = "4a5b588620cb7618f67d3faa25f57cbdd49df7c6"
K6 = "grafana/k6:1.4.2"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def stats(names, output, stop):
    while not stop.is_set():
        start = now()
        try:
            lines = docker("stats", "--no-stream", "--format", "{{json .}}", *names, timeout=25)
            point = {}
            for line in lines.splitlines():
                row = json.loads(line)
                key = row["Name"].removeprefix(lab.project + "-")
                point[key] = [float(row["CPUPerc"].strip("%")), row["MemUsage"].split(" / ")[0]]
            output.append(dict(start=start, end=now(), containers=point))
        except (RuntimeError, ValueError, subprocess.TimeoutExpired):
            output.append(dict(start=start, error="stats_unavailable"))
        stop.wait(.4)


def db_sample(db):
    row = db.execute("""SELECT
        (SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()),
        (SELECT count(*) FROM outbox_events WHERE status <> 'published'),
        (SELECT count(*) FROM notifications WHERE status <> 'completed'),
        (SELECT count(*) FROM notifications WHERE status='completed')""").fetchone()
    return [now(), *row, lab.cache.info("memory")["used_memory"]]


def order_metrics(db, first, result, workers, before):
    rows = db.execute("""SELECT o.id, n.attempts, e.attempts, n.status, n.notification_id,
             extract(epoch from n.completed_at-e.created_at)*1000, e.created_at,n.completed_at
             FROM orders o LEFT JOIN notifications n ON o.id=n.order_id
             LEFT JOIN outbox_events e USING(notification_id)
             WHERE o.id>%s ORDER BY o.id""", (first,)).fetchall()
    done = [r for r in rows if r[3] == "completed"]
    created = len({r[0] for r in rows})
    delays = [round(float(r[5]), 2) for r in done]
    window = (max(r[7] for r in done) - min(r[6] for r in rows)).total_seconds() if done else None
    processed = [len(lab.records(w,"notification_completed")) - old for w, old in zip(workers,before)]
    return dict(orders=created, generated=sum(r[4] is not None for r in rows), completed=len(done),
                incomplete=created-len(done), duplicate_completed=len(done)-len({r[0] for r in done}),
                extra_attempts=sum(max(0,(r[1] or 0)-1) for r in rows),
                extra_publications=sum(max(0,(r[2] or 0)-1) for r in rows),
                per_worker=processed, order_rps=created*1000/result["elapsed_ms"],
                notification_rps=len(done)/window if window else 0, window_s=window, delays_ms=delays)


def measure(db, report, args, kind, vus, seconds, webs, workers, repetition=1):
    checkout = kind == "checkout"
    script = "checkout" if checkout else "scaling" if kind in ("scale", "arrival") else "catalog"
    row = dict(kind=kind, vus=vus, seconds=seconds, web=webs, workers=workers, repetition=repetition,
               p95_limit=args.checkout_p95 if checkout else args.p95, error_limit=args.error_rate)
    if kind == "arrival":
        row["offered_rps"] = args.rate
    names = [lab.name("web", i+1) for i in range(webs)]
    pool = [lab.name("worker", i+1) for i in range(workers)]
    lab.images(*names, *pool, lab.dispatcher)
    for _ in range(10):
        assert http(lab.proxy, "/")[0] == 200
    if checkout:
        assert db_sample(db)[2:4] == [0, 0]
        first = db.execute("SELECT coalesce(max(id),0) FROM orders").fetchone()[0]
        before = [len(lab.records(w, "notification_completed")) for w in pool]
    key = lab.project + "-k6"
    params = dict(TYPE=kind,VUS=vus,SECONDS=seconds,TARGET=args.target,RATE=args.rate,
                  ORDERS=args.orders,P95=row["p95_limit"],ERROR_RATE=args.error_rate)
    cmd = ["docker","run","--rm","--name",key,"--network",lab.project+"_default",
           "--mount",f"type=bind,source={Path('load-tests').resolve()},target=/suite,readonly"]
    for k,v in params.items():
        cmd += ["-e", f"{k}={v}"]
    cmd += [K6, "run","--quiet","/suite/"+script+".js"]
    stats_names = names + pool + [lab.name(s) for s in ("nginx","redis","postgres","dispatcher","broker")]
    stop = threading.Event()
    resources, samples = [], []
    thread = threading.Thread(target=stats, args=(stats_names,resources,stop), daemon=True)
    row["started"] = now()
    start = clock()
    thread.start()
    try:
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
            try:
                while proc.poll() is None and clock()-start < seconds+60:
                    samples.append(db_sample(db))
                    sleep(.25 if checkout else 1)
                stdout = proc.communicate(timeout=12)[0].decode()
            except BaseException:
                subprocess.run(["docker","rm","-f",key],capture_output=True,timeout=20)
                proc.kill()
                raise
        row["exit"] = proc.returncode
        row["http_end"] = now()
        if proc.returncode not in (0,99) or "LAB_RESULT " not in stdout:
            raise RuntimeError("k6", proc.returncode, kind)
        result = json.loads(stdout.split("LAB_RESULT ")[-1].splitlines()[0])
        row.update(result)
        row["success"] = result["requests"] - result["failed"]
        row["target_met"] = proc.returncode == 0
        if checkout:
            end = clock()
            while clock()-end < 120:
                point = db_sample(db)
                samples.append(point)
                if point[2:4] == [0,0]:
                    break
                sleep(.25)
            row["drain_s"] = round(clock()-end, 3)
            row["async"] = order_metrics(db, first, result, pool, before)
            failures = sum(len(lab.records(w,"notification_retry")) for w in pool)
            row["retry_events_cumulative"] = failures
            row["target_met"] &= (result["confirmed"] == row["async"]["orders"] ==
                                  row["async"]["completed"] == args.orders and
                                  not row["async"]["duplicate_completed"])
    finally:
        stop.set()
        thread.join(27)
    row["resources"] = resources
    row["db"] = samples
    row["peaks"] = [max(s[i] for s in samples) for i in (1,2,3,5)]
    report["runs"].append(row)
    save(args.output,report)
    print(kind, vus, webs, workers, repetition, result["requests"], result["failed"],
          round(result["rps"],2), "p95", round((result["checkout"] or result["latency"])["p(95)"],2),
          "exit", proc.returncode, "stats", len(resources), row.get("async",""))


def suite(db, report):
    report.update(k6=docker("run","--rm","--network","none", K6, "version"),
                  host=docker("info","--format","{{.NCPU}} {{.MemTotal}}"),
                  db_fields=["utc","connections","unpublished","pending","completed","redis_bytes"],
                  stat_fields=["cpu_percent","memory"],runs=[])
    assert db.execute("select count(*) from products").fetchone()[0] == 6
    kind = args.scenario
    if kind in ("all","catalog"):
        for workload,n,sec in [("smoke",1,4),("warmup",5,6),("constant",10,args.seconds),
                               ("ramp",25,args.seconds),("stress",50,args.seconds)]:
            measure(db,report,args,workload,n,sec,1,1)
    if kind in ("all","scaling"):
        for n in (1,2,3):
            lab.compose("up","-d","--scale",f"web={n}","web")
            sleep(6)
            ready(lab.proxy)
            for trial in range(1,4):
                measure(db,report,args,"scale",args.vus,args.seconds,n,1,trial)
            measure(db,report,args,"arrival",args.vus,args.seconds,n,1)
    if kind in ("all","checkout"):
        lab.compose("up","-d","--scale","web=2","web")
        sleep(7)
        ready(lab.proxy)
        for n in (1,2):
            lab.compose("up","-d","--scale",f"worker={n}","worker")
            wait(lambda: lab.records(lab.name("worker",n),"process_started"))
            measure(db,report,args,"checkout",min(4,args.vus),max(30,args.seconds),2,n)
    if kind not in ("all","catalog","scaling","checkout"):
        measure(db,report,args,kind,args.vus,args.seconds,1,1)
    if not all(r["target_met"] for r in report["runs"]):
        raise SystemExit(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario",default="all",choices=["all","catalog","scaling","checkout","constant","ramp","arrival","smoke","stress"])
    parser.add_argument("--vus",type=int,default=25,choices=range(1,101))
    parser.add_argument("--seconds",type=int,default=10,choices=range(3,121))
    parser.add_argument("--orders",type=int,default=10,choices=range(1,31))
    parser.add_argument("--rate",type=int,default=40,choices=range(1,501))
    parser.add_argument("--target",default="http://nginx:8080")
    parser.add_argument("--p95",type=int,default=500)
    parser.add_argument("--checkout-p95",type=int,default=1000)
    parser.add_argument("--error-rate",type=float,default=.01)
    parser.add_argument("--output",type=Path,default=Path("test-results/load.json"))
    args = parser.parse_args()
    if not re.fullmatch(r"http://(nginx|web):8080/?", args.target):
        parser.error("Use a service on the isolated network")
    args.target = args.target.rstrip("/")
    if args.output.exists() or args.output.suffix != ".json":
        parser.error("Specify a new .json result path")
    isolated(REV,suite,load=True)
