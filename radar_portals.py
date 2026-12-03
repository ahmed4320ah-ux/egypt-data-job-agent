"""Read opted-in job-alert emails; never open a portal link or log credentials."""
from pathlib import Path
from html import unescape
from html.parser import HTMLParser
import datetime as dt
import email
import email.policy
import email.utils
import imaplib
import json
import os
import re
import ssl
from urllib.parse import urlsplit, urlunsplit, parse_qs, urlencode, unquote
import agent
import post_alerts

DOMAINS={"WUZZUF":"wuzzuf.net","Indeed":"indeed.com","Bayt":"bayt.com",
         "LinkedIn":"linkedin.com","Forasna":"forasna.com","Tanqeeb":"tanqeeb.com","Glassdoor":"glassdoor.com"}
AUTO={"WUZZUF","Indeed","Bayt","LinkedIn"}
LNK=re.compile(r"https?://[^\s<>\"']+",re.I)
MAX_MAIL=2_000_000
AGE=dt.timedelta(days=21)

def belongs(host,domain):
    return bool(host) and (host==domain or host.endswith("."+domain))

def sender_of(msg):
    return email.utils.parseaddr(str(msg.get("From","")))[1].lower()

def sender_platform(sender):
    host=sender.rsplit("@",1)[-1]
    for p,d in DOMAINS.items():
        if p in AUTO and belongs(host,d):
            return p
    return ""

def dest(raw):
    try:
        raw=unescape(raw.strip().rstrip(".,;)>"))
        p=urlsplit(raw)
        if p.scheme not in ("http","https") or not p.hostname or p.username or p.password or p.port is not None:
            return None
        host=p.hostname.lower()
        path=unquote(p.path).rstrip("/")
        qs=parse_qs(p.query,max_num_fields=40)
        if belongs(host,"wuzzuf.net"):
            m=re.fullmatch(r"/jobs/p/([A-Za-z0-9_-]{6,260})",path)
            if m: return "WUZZUF",m[1],"https://wuzzuf.net/jobs/p/"+m[1],m[1].replace("-"," ")
        if host in {"eg.indeed.com","indeed.com","www.indeed.com"} and path in ("/viewjob","/rc/clk","/pagead/clk"):
            k=(qs.get("jk") or [""])[0]
            if re.fullmatch(r"[0-9a-f]{12,30}",k,re.I):
                return "Indeed",k,"https://eg.indeed.com/viewjob?"+urlencode({"jk":k}),""
        if belongs(host,"bayt.com"):
            m=re.fullmatch(r"/(?:en|ar)/(?:[a-z-]+/)?jobs/([^/]+)-(\d{6,15})",path)
            if m: return "Bayt",m[2],urlunsplit(("https",host,p.path.rstrip("/")+"/","","")),m[1].replace("-"," ")
        if host in {"linkedin.com","www.linkedin.com","eg.linkedin.com"}:
            m=agent.LI_URL.match(raw+" ")
            if m:
                role=m[1].rsplit("-",1)[0].split("-at-")[0] if "-" in m[1] else ""
                return "LinkedIn",m[2],"https://www.linkedin.com/jobs/view/"+m[2],role.replace("-"," ")
        if belongs(host,"forasna.com") and re.fullmatch(r"/job/[^/]+",path):
            return "Forasna",path,urlunsplit(("https",host,p.path,"","")),""
        if belongs(host,"tanqeeb.com") and re.search(r"/jobs?/[^/]+/\d{5,16}$",path,re.I):
            return "Tanqeeb",path,urlunsplit(("https",host,p.path,"","")),""
        if belongs(host,"glassdoor.com") and path.startswith("/job-listing/"):
            ident=(qs.get("jl") or [""])[0]
            if ident.isdigit(): return "Glassdoor",ident,urlunsplit(("https",host,p.path,urlencode({"jl":ident}),"")),""
    except (TypeError,ValueError):
        return None
    return None

def match_title(title):
    t=agent.norm(title)
    return bool(t and not agent.SKIP.search(t) and not agent.SENIOR.search(t)
        and (agent.ENGINEERING_PRIORITY.search(t) or agent.ANALYTICS_PRIORITY.search(t) or agent.ROLES.search(t)))

def parse_mail(raw, exact_sender=""):
    if not raw or len(raw)>MAX_MAIL:
        return []
    msg=email.message_from_bytes(raw,policy=email.policy.default)
    sender=sender_of(msg)
    platform=exact_sender or sender_platform(sender)
    if not platform:
        return []
    received=agent.date(agent.date_from_header(msg.get("Date")))
    if received and (received<agent.utc()-AGE):
        return []
    out={}
    for part in msg.walk():
        if part.get_content_disposition()=="attachment" or part.get_content_type() not in ("text/html","text/plain"):
            continue
        try:
            body=part.get_content()
        except (LookupError,ValueError,UnicodeError):
            continue
        candidates=[]
        if part.get_content_type()=="text/html":
            h=post_alerts.Links()
            h.feed(body)
            candidates=h.items
        else:
            prev=""
            for line in body.splitlines():
                links=list(LNK.finditer(line))
                if len(links)==1:
                    url=links[0]
                    anchor=line[:url.start()].strip().rstrip("<(").strip() or prev
                    candidates.append((url[0],anchor,[]))
                if line.strip():
                    prev=line if not links else ""
        for href,title,near in candidates[:200]:
            found=dest(href)
            if not found or found[0]!=platform:
                continue
            source,k,url,slug=found
            near_text=agent.plain(" ".join(near) if isinstance(near,list) else str(near))[:380]
            t=agent.plain(title)[:150]
            if not match_title(t):
                t=agent.plain(slug)[:150]
            if not match_title(t):
                continue
            scope=agent.norm(t+" "+near_text)
            if post_alerts.FOREIGN.search(scope) and not agent.EGYPT.search(scope):
                continue
            loc="Egypt mentioned; verify" if agent.EGYPT.search(scope) else "Location not verified from alert"
            if k not in out or "Egypt" in loc:
                out[k]=agent.Job("Job alert - "+source,k,t,"",loc,url,near_text,review=True,score=45)
    return list(out.values())

def collect(root):
    local=root/"data"/"portal-alerts"
    cfg_path=root/"data"/"portal-mail.local.json"
    rows=[]
    states={}
    if local.is_dir():
        loaded=0
        for f in sorted(local.glob("*.eml"),key=lambda p:p.stat().st_mtime,reverse=True)[:150]:
            if not f.is_file() or f.is_symlink() or f.stat().st_size>MAX_MAIL:
                continue
            loaded+=1
            rows.extend(parse_mail(f.read_bytes()))
        if loaded: states["Local job-alert emails"]={"state":"OK","read":loaded,"matching":len(rows),"detail":"Matched leads require review"}
    if not cfg_path.is_file():
        return rows,states
    try:
        cfg=json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        folder=cfg["folder"]
        allow={k.lower():v for k,v in cfg["senders"].items() if v in AUTO and "@" in k}
        if not allow or not re.fullmatch(r"[A-Za-z0-9/_-]{1,80}",folder) or folder.lower()=="inbox":
            raise ValueError("Dedicated folder and exact confirmed sender addresses required")
        # Only the explicitly configured IMAP account and dedicated label are opened.
        with imaplib.IMAP4_SSL(cfg["host"],ssl_context=ssl.create_default_context(),timeout=15) as box:
            box.login(cfg["user"],cfg["app_password"])
            if box.select(folder,readonly=True)[0]!="OK":
                raise ValueError("Dedicated alert folder missing")
            recent=(agent.utc()-dt.timedelta(days=7)).strftime("%d-%b-%Y")
            code,data=box.uid("search",None,"SINCE",recent)
            if code!="OK":
                raise ValueError("Mailbox search failed")
            uids=data[0].split()[-80:]
            n=0
            start=len(rows)
            for uid in uids:
                code,head=box.uid("fetch",uid,"(BODY.PEEK[HEADER.FIELDS (FROM)])")
                if code!="OK": continue
                hdr=next((x[1] for x in head if isinstance(x,tuple)),b"")
                sender=sender_of(email.message_from_bytes(hdr,policy=email.policy.default))
                if sender not in allow: continue
                code,msg=box.uid("fetch",uid,"(BODY.PEEK[]<0.2000001>)")
                if code!="OK": continue
                body=next((x[1] for x in msg if isinstance(x,tuple)),b"")
                n+=1
                rows.extend(parse_mail(body,allow[sender]))
        states["Job alert inbox"]={"state":"OK","read":n,"matching":len(rows)-start,"detail":"Matched leads require review"}
    except (OSError,imaplib.IMAP4.error,ValueError,KeyError,TypeError) as e:
        states["Job alert inbox"]={"state":"Failed","read":None,"matching":None,"detail":type(e).__name__}
    return rows,states

def optional_jooble(cfg):
    # Accept an explicit environment override or a radar-only local file.
    key=os.getenv("RADAR_JOOBLE_API_KEY","").strip()
    if not key:
        local_key=Path(__file__).resolve().parent / "data" / "jooble-key.local"
        try:
            with local_key.open(encoding="utf-8") as handle:
                key=handle.read(256).strip()
        except FileNotFoundError:
            pass
        except (OSError, UnicodeError):
            return [],{"Jooble API (Egypt)":{"state":"Failed","read":None,"matching":None,"detail":"Cannot read local key file"}}
    if not key:
        return [],{}
    if not re.fullmatch(r"[A-Za-z0-9_-]{12,180}",key):
        return [],{"Jooble API (Egypt)":{"state":"Failed","read":None,"matching":None,"detail":"Invalid local key format"}}
    labels=list(cfg.get("jooble_keywords") or ["Data Engineer","Data Analyst","BI Analyst"])[:5]
    result=[]
    good=bad=total=0
    for query in labels:
        try:
            data=agent.request("https://eg.jooble.org/api/"+key,{"keywords":str(query),"location":"Egypt","page":"1"})
            allrows=list(agent.adapters("Jooble API (Egypt)","jooble",data))
            total+=len(allrows)
            result.extend(x for j in allrows if (x:=agent.normalize_job(j,cfg)) is not None)
            good+=1
        except Exception:
            bad+=1
    return result,{"Jooble API (Egypt)":{"state":"OK" if good else "Failed","read":total if good else None,"matching":len(result) if good else None,"detail":f"{bad} failed queries" if bad else ""}}