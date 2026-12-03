"""Portable public-feed health, backup and snapshot helpers."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import datetime as dt
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import urllib.error
import agent
import radar_portals
import radar_api

HOUR=60*60

def snapshot_json(path,payload):
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        json.dump(payload,f,ensure_ascii=False,indent=2)
        f.write("\n")
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def date_text(v):
    d=agent.date(v)
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M") if d else ""

def sort_source(job):
    return (job.review,not job.source.startswith(("Lever","Workable","Greenhouse")),-job.score)

def public_scan(cfg):
    # No inbox/Jooble keys consumed by this job. Only configured public feed adapters.
    clean=dict(cfg,linkedin_imap=False,jooble_keywords=[])
    specs=list(agent.feed_specs(clean))
    health={}
    jobs=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures={pool.submit(agent.read_feed,s):s[0] for s in specs}
        for f in as_completed(futures):
            name=futures[f]
            try:
                found=f.result()
                matches=[x for j in found if (x:=agent.normalize_job(j,clean)) is not None]
                jobs.extend(matches)
                health[name]={"state":"OK","read":len(found),"matching":len(matches),"detail":""}
            except Exception as e:
                reason="HTTP "+str(e.code) if isinstance(e,urllib.error.HTTPError) else type(e).__name__
                health[name]={"state":"Failed","read":None,"matching":None,"detail":reason}
    for add in (radar_api.remote_scan,radar_portals.optional_jooble):
        try:
            extra,status=add(cfg)
            jobs.extend(extra)
            health.update(status)
        except Exception as e:
            health[add.__name__]={"state":"Failed","read":None,"matching":None,"detail":type(e).__name__}
    jobs.sort(key=sort_source)
    good=sum(x["state"]=="OK" for x in health.values())
    return jobs,{"when_utc":agent.iso(),"ok":good,"failed":len(health)-good,"sources":dict(sorted(health.items()))}

def db_jobs(db):
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=20)) as con:
        raw=con.execute("SELECT id,data,first_seen,application FROM jobs").fetchall()
    out=[]
    for i,body,first_seen,a in raw:
        j=json.loads(body)
        expiry=agent.date(j.get("expires_at"))
        if expiry and expiry<=agent.utc():
            continue
        out.append((i,j,first_seen,a))
    return sorted(out,key=lambda r:(agent.rank_job(r[1])[0],-r[0]))

def backup(db,folder,now=None):
    """Crash-safe SQLite snapshot using the online backup API, including committed WAL."""
    now=now or dt.datetime.now(dt.timezone.utc)
    folder.mkdir(exist_ok=True)
    # Rotate a dedicated slot on this application's behalf. Do not touch other files.
    stamp=now.strftime("%Y-%m-%d")
    dst=folder/("radar-slot-"+str(now.date().toordinal()%14).zfill(2)+".sqlite3")
    tag=dst.with_suffix(".json")
    if dst.exists() and tag.exists():
        try:
            if json.loads(tag.read_text(encoding="utf-8")).get("day")==stamp:
                return dst
        except (OSError,ValueError):
            pass
    with tempfile.TemporaryDirectory(prefix=".snapshot-",dir=folder) as name:
        tmp=Path(name)/"jobs.sqlite3"
        with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True,timeout=20)) as src,closing(sqlite3.connect(tmp)) as out:
            src.backup(out)
            if out.execute("PRAGMA quick_check").fetchone()[0]!="ok":
                raise RuntimeError("snapshot integrity check failed")
            raw=out.execute("SELECT id,application FROM jobs").fetchall()
        os.replace(tmp,dst)
    snapshot_json(tag,{"day":stamp,"when_utc":now.isoformat(),"jobs":len(raw)})
    return dst