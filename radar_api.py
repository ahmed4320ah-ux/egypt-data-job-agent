"""Public API adapter for remote vacancies that accept applicants in Egypt."""
from dataclasses import dataclass
from urllib.parse import urlencode,urlsplit
import urllib.error
import agent

@dataclass
class HimalayasJob(agent.Job):
    expires_at: str = ""

def candidates(data,cfg):
    rows=data["jobs"]
    if not isinstance(rows,list):
        raise ValueError("wrong Himalayas response shape")
    for raw in rows[:20]:
        if not isinstance(raw,dict): continue
        country={agent.norm(x) for x in raw.get("locationRestrictions") or []}
        alert_timezones=raw.get("timezoneRestrictions") or []
        sen={agent.norm(x) for x in raw.get("seniority") or []}
        if country and not (country&{"egypt","eg"}):
            continue
        if alert_timezones and 2 not in alert_timezones:
            continue
        if sen and not (sen&{"entry level","mid level"}):
            continue
        expiry=agent.date(raw.get("expiryDate"))
        if not expiry or expiry<=agent.utc():
            continue
        original=raw.get("applicationLink") or ""
        origin=raw.get("guid") or ""
        a=urlsplit(original)
        g=urlsplit(origin)
        if a.scheme!="https" or a.hostname!="himalayas.app" or a.username or a.port or not a.path.startswith("/companies/"):
            continue
        if g.hostname!="himalayas.app" or g.path!=a.path:
            continue
        j=HimalayasJob("Himalayas",origin,raw.get("title"),raw.get("companyName"),"Remote - Egypt eligible",
           original,raw.get("excerpt") or "",raw.get("pubDate"),True,"Remote",expires_at=expiry.isoformat())
        got=agent.normalize_job(j,cfg)
        if got:
            # The API's apply URL is displayed unmodified and visibly identifies Himalayas.
            got.url=original
            yield got

def remote_scan(cfg):
    if not cfg.get("himalayas",False) or not cfg.get("remote_eligible",False):
        return [],{}
    got={}
    ok=0
    raw_count=0
    issues=[]
    for query in ("data engineer","data analyst"):
        try:
            q=urlencode({"q":query,"country":"EG","sort":"recent","ai_training":"hide","seniority":"Entry-level,Mid-level"})
            result=agent.request("https://himalayas.app/jobs/api/search?"+q)
            parsed=list(candidates(result,cfg))
            raw_count+=len(result["jobs"])
            got.update({r.source_id:r for r in parsed})
            ok+=1
        except Exception as e:
            issues.append("HTTP "+str(e.code) if isinstance(e,urllib.error.HTTPError) else type(e).__name__)
            if isinstance(e,urllib.error.HTTPError) and e.code==429:
                break
    return list(got.values()),{"Himalayas API (Egypt eligible)":{"state":"OK" if ok else "Failed",
        "read":raw_count if ok else None,"matching":len(got) if ok else None,"detail":", ".join(issues)}}