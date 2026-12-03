from __future__ import annotations
import argparse
import contextlib
import datetime as dt
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
import types

import agent
import radar_quality as quality
import radar_portals as portals

ROOT=Path(__file__).resolve().parent
DB=ROOT/"data"/"jobs.sqlite3"
OUT=ROOT/"Radar-Jobs.xlsx"
DEPS=os.environ.get("RADAR_NODE_DEPS",str(ROOT))
NODE=os.environ.get("RADAR_NODE","node")
LOG=logging.getLogger("hourly-radar")
HEALTH=ROOT/"data"/"radar-health.json"
BACKUPS=ROOT/"data"/"backups"

def safe(value):
    t=re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]","",str(value or ""))[:2500]
    return "'"+t if t.lstrip().startswith(("=","+","-","@")) else t

def export():
    decoded=quality.db_jobs(DB)
    rows=[]
    for i,j,d,a in decoded:
        rows.append([i,safe(agent.rank_job(j)[1]),safe(j.get("title")),safe(j.get("company")),
            safe(j.get("location")),safe(j.get("source")),quality.date_text(j.get("published_at")),
            quality.date_text(d),safe(a),safe(j.get("url"))])
    try:
        state=json.loads(HEALTH.read_text(encoding="utf-8"))
    except (OSError,ValueError):
        state={}
    stats=[[safe(name),safe(item["state"]),item["read"],item["matching"],safe(item["detail"])]
           for name,item in state.get("sources",{}).items()]
    data=json.dumps({"rows":rows,"updated":dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z"),
        "sources":stats,"checked":quality.date_text(state.get("when_utc")),"ok":state.get("ok"),
        "failed":state.get("failed"),"added":state.get("added")},ensure_ascii=False)
    work=tempfile.TemporaryDirectory(prefix=".radar-work-",dir=ROOT)

    tmp=Path(work.name)/"jobs.xlsx"
    try:
        ret=subprocess.run([NODE,str(ROOT/"radar_excel.mjs"),DEPS,str(tmp)],input=data,
            encoding="utf-8",errors="replace",capture_output=True,timeout=120,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if ret.returncode:
            LOG.error("Workbook export error: %s",ret.stderr[:800])
            return 3
        try:
            os.replace(tmp,OUT)
        except PermissionError:
            pending=ROOT/"Radar-Jobs-pending.xlsx"
            os.replace(tmp,pending)
            LOG.warning("Excel has the main file open. Latest snapshot: %s. The next run retries the main file.",pending.name)
            return 4
        LOG.info("%s; %s",OUT.name,ret.stdout.strip())
        return 0
    finally:
        work.cleanup()

def application_menu():
    rows=quality.db_jobs(DB)
    if not rows:
        print("No saved jobs yet.")
        return 0
    for i,j,_,status in rows[:50]:
        print(f'{i:4}  {status:14}  {j["title"]} | {j["company"]}')
    options=("New","Shortlisted","Applied","Interview","Rejected","Closed")
    try:
        raw=input("Job ID (or Enter to cancel): ").strip()
        if not raw:
            return 0
        ident=int(raw)
        if ident not in {r[0] for r in rows}:
            raise ValueError()
        for i,status in enumerate(options,1):
            print(f'{i}: {status}')
        choice=int(input("New application status number: ").strip())
        if not 1<=choice<=len(options):
            raise ValueError()
        state=options[choice-1]
        if input(f"Save ID {ident} as {state}? [y/N] ").strip().lower()!="y":
            return 0
        store=agent.Store(DB)
        try:
            store.application(ident,state)
        finally:
            store.db.close()
        print("Saved. Refreshing the Excel snapshot.")
        code=export()
        if code==4:
            print("Main Excel file is open. Latest result: Radar-Jobs-pending.xlsx")
        return 0 if code==4 else code
    except (ValueError,EOFError):
        print("No change. Please enter a valid number.")
        return 2

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--export-only",action="store_true")
    parser.add_argument("--application-menu",action="store_true")
    args=parser.parse_args()
    if args.application_menu:
        return application_menu()
    h=RotatingFileHandler(ROOT/"radar-hourly.log",maxBytes=350000,backupCount=2,encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.INFO)
    LOG.info("Start: %s","export-only" if args.export_only else "public scan and export")
    scan=0
    try:
        if not args.export_only:
            cfg=json.loads((ROOT/"config.json").read_text(encoding="utf-8-sig"))
            cfg["linkedin_imap"]=False
            for n in ("GOOGLE_ALERTS_FOLDER","JOOBLE_API_KEY"):
                os.environ.pop(n,None)
            got,state=quality.public_scan(cfg)
            try:
                leads,mail_status=portals.collect(ROOT)
                got.extend(leads)
                state["sources"].update(mail_status)
            except (OSError,ValueError) as e:
                state["sources"]["Job-alert files"]={"state":"Failed","read":None,"matching":None,"detail":type(e).__name__}
            state["ok"]=sum(x["state"]=="OK" for x in state["sources"].values())
            state["failed"]=len(state["sources"])-state["ok"]
            ok,errors=state["ok"],state["failed"]
            state["added"]=0
            if ok:
                store=agent.Store(DB)
                try: added=sum(store.upsert(j) for j in got)
                finally: store.db.close()
                state["added"]=added
                LOG.info("Scan result: %s new, %s sources OK, %s failed",added,ok,errors)
                try:
                    quality.backup(DB,BACKUPS)
                except (OSError,sqlite3.Error,RuntimeError) as e:
                    LOG.warning("Database backup failed: %s",type(e).__name__)
            else:
                LOG.warning("No public sources available; keeping saved jobs")
                scan=2
            quality.snapshot_json(HEALTH,state)
        return export() or scan
    except Exception as e:
        LOG.error("Run failed: %s",type(e).__name__)
        return 1
    finally:
        LOG.info("End")

if __name__=="__main__":
    raise SystemExit(main())