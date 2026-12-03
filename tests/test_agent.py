import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
from email.message import EmailMessage
import agent as a

CFG=json.loads((a.ROOT/"config.json").read_text())
class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=a.Store(Path(self.tmp.name)/"jobs.db")
        self.addCleanup(self.db.db.close)
    def job(self,**overrides):
        d=dict(source="Lever - Example",source_id="AB1",title="Data Analyst",company="Example",
               location="Maadi, Egypt",url="https://jobs.example.com/ab1?utm_source=origin",
               description="1 year of experience with SQL and Power BI.")
        return a.Job(**(d|overrides))
    def test_filters(self):
        self.assertGreaterEqual(a.normalize_job(self.job(),CFG).score,55)
        for title in ["Data Entry Clerk","Senior Data Analyst","Sales Representative","Operations Specialist"]:
            self.assertIsNone(a.normalize_job(self.job(title=title),CFG))
        self.assertIsNone(a.normalize_job(self.job(location="Remote",remote=True,description="We have a global team."),CFG))
        self.assertIsNone(a.normalize_job(self.job(location="Remote",remote=True,description="Remote worldwide. Must be based in the United States."),CFG))
        self.assertIsNotNone(a.normalize_job(self.job(location="Remote",remote=True,description="Remote worldwide. Python and SQL."),CFG))
        self.assertIsNone(a.normalize_job(self.job(published_at="2000-01-01"),CFG))
        self.assertIsNotNone(a.normalize_job(self.job(title="محلل بيانات",location="القاهرة"),CFG))
    def test_sources(self):
        for kind,body in [
            ("lever",[dict(id="1",text="Data Analyst",categories={"location":"Cairo"},hostedUrl="https://jobs.example.com/ab1",createdAt=1700000000000)]),
            ("arbeitnow",{"data":[dict(slug="id",title="Data Analyst",company_name="Example",location="Egypt",url="https://jobs.example.com/ab1")]}),
            ("jooble",{"jobs":[dict(id="id",title="Data Analyst",company="Example",location="Egypt",link="https://jobs.example.com/ab1")]}),
            ("jobicy",{"jobs":[dict(id="id",jobTitle="Data Analyst",companyName="Example",jobGeo="Worldwide",url="https://jobs.example.com/ab1")]}),
            ("workable",{"jobs":[dict(shortcode="X",title="Data Analyst",locations=[{"city":"Maadi","country":"Egypt","hidden":False}],url="https://apply.workable.com/j/X")]}),
            ("greenhouse",{"jobs":[dict(id="id",title="Data Analyst",location={"name":"Cairo"},absolute_url="https://jobs.example.com/ab1")]})]:
            with self.subTest(kind=kind):
                self.assertEqual(list(a.adapters("test",kind,body))[0].title,"Data Analyst")
    def test_email_alert_no_network(self):
        m=EmailMessage()
        m["From"]="LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>"
        m["Subject"]="Your Data Analyst job alert"
        m.set_content("https://www.linkedin.com/comm/jobs/view/12345678?trackingId=mail")
        m.add_alternative('<a href="https://www.linkedin.com/jobs/view/data-analyst-at-example-12345678?trk=mail">Data Analyst</a><a href="https://example.net/12345678">Unrelated</a>',subtype="html")
        with patch.object(a,"request",side_effect=AssertionError("no network allowed")):
            jobs=a.email_jobs(m.as_bytes())
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0].url,"https://www.linkedin.com/jobs/view/12345678")
        self.assertEqual(jobs[0].title,"Data Analyst")
        self.assertTrue(jobs[0].review)
        m.replace_header("From","Spoof <linkedin.com@unrelated.net>")
        self.assertEqual(a.email_jobs(m.as_bytes()),[])
        self.assertEqual(a.canon("https://linkedin.com.example.net/jobs/view/99"),"https://linkedin.com.example.net/jobs/view/99")
    def test_canonical_workable_paths(self):
        self.assertEqual(a.canon("https://apply.workable.com/nawy-real-estate/j/EFC54A2EB9/apply?utm_source=abc"),
                         a.canon("https://apply.workable.com/j/EFC54A2EB9"))
    def test_cross_source_and_replay(self):
        j=a.normalize_job(self.job(),CFG)
        other=a.normalize_job(self.job(source="Jooble",source_id="j-2",url="https://boards.example.org/j-2",location="Cairo, Egypt"),CFG)
        self.assertTrue(self.db.upsert(j))
        self.assertFalse(self.db.upsert(other))
        self.assertFalse(self.db.upsert(j))
        self.assertEqual(len(self.db.rows()),1)
        self.assertEqual(json.loads(self.db.rows()[0][1])["source"],j.source)
    def test_telegram_delivery_and_replay(self):
        self.db.upsert(a.normalize_job(self.job(),CFG))
        with patch.dict("os.environ",{"TELEGRAM_BOT_TOKEN":"123:"+("A"*24),"TELEGRAM_CHAT_ID":"789"}),patch.object(a,"request",return_value={"ok":True}) as http:
            self.assertEqual(a.telegram(self.db,CFG),1)
            self.assertEqual(a.telegram(self.db,CFG),0)
            self.assertEqual(http.call_count,1)
            self.assertTrue(http.call_args.args[1]["link_preview_options"]["is_disabled"])
    def test_no_resend_ambiguous(self):
        self.db.upsert(a.normalize_job(self.job(),CFG))
        with patch.dict("os.environ",{"TELEGRAM_BOT_TOKEN":"123:"+("A"*24),"TELEGRAM_CHAT_ID":"789"}),patch.object(a,"request",side_effect=TimeoutError):
            self.assertEqual(a.telegram(self.db,CFG),0)
            self.assertEqual(a.telegram(self.db,CFG),0)
        self.assertEqual(self.db.rows()[0][4],"uncertain")
    def test_retry_rejected_telegram(self):
        self.db.upsert(a.normalize_job(self.job(),CFG))
        exc=urllib.error.HTTPError("https://example.com",429,"rate limited",None,None)
        with patch.dict("os.environ",{"TELEGRAM_BOT_TOKEN":"123:"+("A"*24),"TELEGRAM_CHAT_ID":"789"}),patch.object(a,"request",side_effect=[exc,{"ok":True}]):
            self.assertEqual(a.telegram(self.db,CFG),0)
            self.assertEqual(self.db.rows()[0][4],"pending")
            self.assertEqual(a.telegram(self.db,CFG),1)
    def test_csv_migration_and_manual_status(self):
        path=Path(self.tmp.name)/"legacy.csv"
        path.write_text("title,company,location,url,application_status\nData Analyst,Example,Cairo,https://jobs.example.com/ab1,Applied\n")
        self.assertEqual(a.import_csv(self.db,path),1)
        self.assertEqual(a.import_csv(self.db,path),0)
        self.assertEqual(self.db.rows()[0][4:6],("imported","Applied"))
        self.db.application(1,"Interview")
        output=Path(self.tmp.name)/"export.csv"
        a.export_csv(self.db,output)
        with output.open(encoding="utf-8-sig") as f:
            self.assertEqual(next(csv.DictReader(f))["application_status"],"Interview")
    def test_ai_grounding(self):
        fixture={"results":[{"profile":"Ahmed","score":85,"summary_ar":"مناسب","evidence":["Used SQL","Made up"],"missing":["Airflow"]}]}
        mock={"candidates":[{"content":{"parts":[{"text":json.dumps(fixture)}]}}]}
        with patch.dict("os.environ",{"GEMINI_API_KEY":"test"}),patch.object(a,"request",return_value=mock):
            out=a.match(a.asdict(self.job()),[{"profile":"Ahmed","evidence":"Used SQL for reporting"}],CFG)
            self.assertEqual(out[0]["evidence"],["Used SQL"])
            self.assertEqual(out[0]["score"],85)
            out=a.match(a.asdict(self.job()),[{"profile":"Ahmed","evidence":"Used Python"}],CFG)
            self.assertIsNone(out[0]["score"])
    def test_public_henkel_only(self):
        with patch.object(a,"request",side_effect=AssertionError("did not allow that URL")):
            self.assertEqual(a.henkel_description(self.job(url="https://evil.com/jobs/henkel")),"")
        body='<script type="application/ld+json">{"@type":"JobPosting","description":"<p>Power BI</p>"}</script>'
        with patch.object(a,"request",return_value=body):
            self.assertEqual(a.henkel_description(self.job(url="https://www.henkel.com/jobs-and-application/123")),"Power BI")
if __name__=="__main__":
    unittest.main()
