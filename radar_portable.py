"""Single-run Linux entry point. No automatic deployment or credentials in the repository."""
from contextlib import contextmanager
from pathlib import Path
import argparse
import json
import os
import re
import sys
import agent
import radar_quality as radar
import radar_portals as portals

ROOT=Path(__file__).resolve().parent
DB=ROOT/"data"/"jobs.sqlite3"
HEAD=["ID","Track","Job title","Company","Location","Source","Posted (UTC)","Found (UTC)","Application","Job link"]
TAB="RadarJobs (auto)"

def values(db):
    return [HEAD]+[[i,agent.rank_job(j)[1],j.get("title",""),j.get("company",""),j.get("location",""),j.get("source",""),
                   radar.date_text(j.get("published_at")),radar.date_text(d),s,j.get("url","")]
                   for i,j,d,s in radar.db_jobs(db)]

def sync(db,cred,ident):
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,150}",ident):
        raise ValueError("Invalid spreadsheet ID")
    key=Path(cred).expanduser()
    if not key.is_file() or (os.name!="nt" and key.stat().st_mode&0o077):
        raise ValueError("credential file missing or not private")
    import gspread
    c=gspread.service_account(filename=str(key),scopes=["https://www.googleapis.com/auth/spreadsheets"])
    c.set_timeout((8,30))
    sheet=c.open_by_key(ident)
    try:
        tab=sheet.worksheet(TAB)
    except gspread.WorksheetNotFound:
        tab=sheet.add_worksheet(title=TAB,rows=500,cols=len(HEAD))
    existing=tab.get("A:J")
    if existing and existing[0]!=HEAD:
        raise ValueError("refusing to overwrite an existing tab with different headers")
    data=values(db)
    # Avoid stale rows after rollbacks, while leaving other tabs and columns untouched.
    data.extend([[""]*len(HEAD) for _ in range(max(0,len(existing)-len(data)))])
    if len(data)>tab.row_count or len(HEAD)>tab.col_count:
        tab.resize(rows=max(len(data),tab.row_count),cols=max(len(HEAD),tab.col_count))
    tab.update(range_name="A1:J"+str(len(data)),values=data,value_input_option="RAW")
    uploaded=tab.get("A1:J"+str(len(data)))
    expected=sum(bool(r[0]) for r in data[1:])
    if not uploaded or uploaded[0]!=HEAD or sum(bool(r and r[0]) for r in uploaded[1:])!=expected:
        raise ValueError("Google Sheets row count did not reconcile")
    return expected

@contextmanager
def once_lock(path):
    if os.name!="posix":
        raise RuntimeError("Scheduled portable mode is for Linux only.")
    import fcntl
    with path.open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another radar process is already running.") from None
        yield

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--check",action="store_true",help="validate local artifacts without network")
    ap.add_argument("--scan-only",action="store_true",help="don't access Google")
    ap.add_argument("--sync-only",action="store_true",help="don't fetch from job boards")
    args=ap.parse_args()
    cfg=json.loads((ROOT/"config.json").read_text(encoding="utf-8-sig"))
    if args.check:
        cfg["jooble_keywords"]=[]
        print("Configured public sources:",len(list(agent.feed_specs(cfg)))+int(bool(cfg.get("himalayas") and cfg.get("remote_eligible"))))
        print("Saved jobs and statuses:",len(values(DB))-1 if DB.is_file() else 0)
        return 0
    if args.scan_only and args.sync_only:
        ap.error("Choose only one mode.")
    if not DB.is_file() and not args.scan_only:
        raise RuntimeError("Restore the existing SQLite snapshot first. No blank production DB will be created.")
    key=os.getenv("RADAR_GOOGLE_CREDENTIALS")
    ident=os.getenv("RADAR_GOOGLE_SHEET_ID")
    if not args.scan_only and not (key and ident):
        raise RuntimeError("Google Sheets credentials and exact spreadsheet ID are not configured.")
    DB.parent.mkdir(parents=True,exist_ok=True)
    with once_lock(ROOT/"data"/"hourly.lock"):
        failed=False
        if not args.sync_only:
            jobs,state=radar.public_scan(cfg)
            leads,mail_status=portals.collect(ROOT)
            jobs.extend(leads)
            state["sources"].update(mail_status)
            state["ok"]=sum(x["state"]=="OK" for x in state["sources"].values())
            state["failed"]=len(state["sources"])-state["ok"]
            state["added"]=0
            if state["ok"]:
                store=agent.Store(DB)
                try:
                    state["added"]=sum(store.upsert(j) for j in jobs)
                finally:
                    store.db.close()
                radar.backup(DB,ROOT/"data"/"backups")
            else:
                failed=True
            radar.snapshot_json(ROOT/"data"/"radar-health.json",state)
            print("Public scan:",state["ok"],"OK,",state["failed"],"failed,",state["added"],"new")
        if not args.scan_only:
            print("Google Sheets verified:",sync(DB,key,ident),"rows")
        return 2 if failed else 0

if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # Never log service-account key material, API response bodies or user data.
        print("Radar stopped:",type(e).__name__,file=sys.stderr)
        sys.exit(1)