import tempfile,time,resource,os
from durable import Store
from audit_003c import tick
for n in (1000,5000,10000):
    with tempfile.TemporaryDirectory() as d:
        s=Store(d+'/bench.db','binance')
        start=time.perf_counter()
        for i in range(n): tick(s,1261+i,121 if i%2==0 else 123)
        print('BENCH',n,'seconds',round(time.perf_counter()-start,3),'rss_kib',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'snapshot_bytes',len(str(s.snapshot())),flush=True)
        s.close()
