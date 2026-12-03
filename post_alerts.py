"""Parse Google Alerts for LinkedIn post leads, without visiting any links."""
from dataclasses import dataclass
import email
import email.policy
import email.utils
import html
from html.parser import HTMLParser
import re
from urllib import parse as url

SOURCE = "Google Alerts - LinkedIn Posts"
SENDER = "googlealerts-noreply@google.com"
URL_RE = re.compile(r"https?://[^\s<>\"']+",re.I)
ACTIVITY = re.compile(r"(?:[-_:]activity[-:])(\d{10,24})(?=[/-]|$)",re.I)
POST_ROUTE = re.compile(r"/posts/([a-z0-9_%\u0080-\uffff-]{5,430})/?",re.I)
FEED_ROUTE = re.compile(r"/feed/update/(urn:li:(?:activity|ugcPost|share):\d{10,24})/?",re.I)
HIRING = re.compile(r"\b(?:hiring|we are hiring|vacan(?:cy|cies)|join our team|looking (?:to hire|for (?:an?|our next))|recruiting|job opening|apply (?:now|here)|hiring for|job opportunity|open position)\b|توظيف|مطلوب|فرصة عمل|فرص عمل|وظيفة شاغرة|نبحث عن")
SEEKER = re.compile(r"\b(?:open to work|seeking (?:a |new )?(?:job|role|opportunities)|looking for (?:a|my next) (?:job|role|opportunity)|i am looking for (?:my next |a )?(?:job|role|opportunity)|actively seeking)\b|ابحث عن عمل|ابحث عن وظيفة|باحث عن عمل")
TITLE = re.compile(r"\b(?:(?:junior|senior|entry level|associate|graduate|lead|intern) )?(?:data (?:analyst|engineer|scientist|analytics intern|quality analyst)|business intelligence(?: (?:analyst|engineer|developer))?|bi (?:analyst|engineer|developer)|power bi (?:analyst|developer)|analytics (?:analyst|engineer|intern)|reporting analyst|machine learning (?:engineer|intern)|ai (?:engineer|intern))\b|محلل بيانات|هندسة بيانات|مهندس بيانات|ذكاء الاعمال|علم البيانات")
FOREIGN = re.compile(r"\b(?:riyadh|saudi arabia|dubai|abu dhabi|uae|qatar|doha|kuwait|oman|bahrain|jordan|london|united states|united kingdom|india|pakistan|germany|canada|us only|eu only|uk only)\b|الرياض|السعودية|دبي|الامارات|قطر|الكويت|الاردن")
GOOGLE_HOST = re.compile(r"(?:www\.)?google\.(?:com|com\.eg|co\.uk|ca|ae|de|fr)",re.I)

@dataclass(frozen=True)
class Lead:
    url: str
    ident: str
    text: str
    hint: str
    subject: str
    date_header: str
    slug: str

class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items=[]
        self.current=None
        self.last=None
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            self.current=[dict(attrs).get("href") or "",[]]
            self.last=None
        elif tag in ("hr", "tr", "table"):
            self.last=None
    def handle_data(self,value):
        if self.current is not None:
            self.current[1].append(value)
        elif self.last is not None and len(self.last[2])<4:
            if value.strip():
                self.last[2].append(value[:450])
    def handle_endtag(self,tag):
        if tag=="a" and self.current is not None:
            self.last=[self.current[0]," ".join(self.current[1]),[]]
            self.items.append(self.last)
            self.current=None
        elif tag in ("tr","table"):
            self.last=None

def safe_target(value):
    try:
        candidate=html.unescape(value.strip().rstrip(".,;)}>"))
        part=url.urlsplit(candidate)
        if part.scheme.lower() not in ("http","https") or part.username or part.password or part.port is not None:
            return None
        if GOOGLE_HOST.fullmatch(part.hostname or "") and part.path=="/url":
            q=url.parse_qs(part.query,max_num_fields=40)
            target=(q.get("url") or q.get("q") or [""])[0]
            part=url.urlsplit(target)
        if part.scheme.lower() not in ("http","https") or part.username or part.password or part.port is not None:
            return None
        if not re.fullmatch(r"(?:www\.|[a-z]{2}\.)?linkedin\.com",part.hostname or "",re.I):
            return None
        path=url.unquote(part.path)
        pm=POST_ROUTE.fullmatch(path)
        fm=FEED_ROUTE.fullmatch(path)
        if pm:
            slug=pm[1]
            activity=ACTIVITY.search(path)
            ident="activity:"+activity[1] if activity else "post:"+slug.casefold()
            normalized="https://www.linkedin.com/posts/"+url.quote(slug,safe="-_")
        elif fm:
            ident=fm[1].lower().removeprefix("urn:li:")
            slug=""
            normalized="https://www.linkedin.com/feed/update/"+fm[1]+"/"
        else:
            return None
        return normalized,ident,slug
    except (TypeError,ValueError):
        return None

def read(raw):
    if len(raw)>2_000_000:
        return []
    message=email.message_from_bytes(raw,policy=email.policy.default)
    sender=email.utils.parseaddr(str(message.get("From","")))[1].casefold()
    if sender!=SENDER:
        return []
    subject=str(message.get("Subject",""))[:300]
    stamp=str(message.get("Date",""))[:120]
    out=[]
    for part in message.walk():
        if part.get_content_disposition()=="attachment" or part.get_content_type() not in ("text/plain","text/html"):
            continue
        try:
            body=part.get_content()
        except (ValueError, UnicodeError, LookupError):
            continue
        candidates=[]
        if part.get_content_type()=="text/html":
            links=Links()
            links.feed(body)
            candidates=[(href, text, " ".join(extra)) for href,text,extra in links.items]
        else:
            prev=""
            for line in body.splitlines():
                matches=list(URL_RE.finditer(line))
                if len(matches)==1:
                    m=matches[0]
                    title=line[:m.start()].strip().rstrip("<(").strip() or prev
                    candidates.append((m[0],title,""))
                if line.strip():
                    prev=line.strip() if not matches else ""
        for href,anchor,hint in candidates:
            result=safe_target(href)
            if result:
                canonical,ident,slug=result
                out.append(Lead(canonical,ident," ".join(anchor.split())[:350],
                    " ".join(hint.split())[:500],subject,stamp,slug))
    return out
