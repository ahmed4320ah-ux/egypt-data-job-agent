import fs from "node:fs/promises";
import {createRequire} from "node:module";
import {pathToFileURL} from "node:url";
import path from "node:path";
const [deps,output]=process.argv.slice(2);
const req=createRequire(path.join(deps,"package.json"));
const {Workbook,SpreadsheetFile,FileBlob}=await import(pathToFileURL(req.resolve("@oai/artifact-tool")).href);
let buf="";
for await (const chunk of process.stdin) buf+=chunk;
const {rows,updated,sources,checked,ok,failed,added}=JSON.parse(buf);
const w=Workbook.create();
const s=w.worksheets.add("Jobs");
s.showGridLines=false;
const n=Math.max(6,rows.length+5);
s.getRange("A:A").format.columnWidth=2;
s.getRange("B2:K2").merge();
s.getRange("B2").values=[["Data Job Radar"]];
s.getRange("B2:K2").format={fill:"#E8EEF6",font:{name:"Aptos",bold:true,size:14,color:"#182B45"}};
s.getRange("B3").values=[["Jobs"]];
s.getRange("C3:K3").merge();
s.getRange("C3").values=[[rows.length+" saved jobs | Updated "+updated+" | Automatic snapshot"]];
s.getRange("B4:K4").merge();
s.getRange("B4").values=[["These rows are refreshed automatically. Keep your own notes in a separate file."]];
s.getRange("B5:K5").values=[["ID","Track","Job title","Company","Location","Source","Posted (UTC)","Found (UTC)","Application","Job link"]];
if(rows.length) {
  s.getRange("B6:K"+n).values=rows;
  const t=s.tables.add("B5:K"+n,true,"RadarJobs");
  t.showFilterButton=true;
}
s.getRange("B5:K5").format={fill:"#334B66",font:{name:"Aptos",bold:true,color:"#FFFFFF"},rowHeight:23};
const sizes=[8,25,39,28,23,26,23,23,18,72];
for(let i=0;i<sizes.length;i++){
 const col=String.fromCharCode(66+i);
 s.getRange(col+":"+col).format.columnWidth=sizes[i];
}
s.freezePanes.freezeRows(5);
const health=w.worksheets.add("Sources");
health.showGridLines=false;
health.getRange("A:A").format.columnWidth=2;
health.getRange("B2:F2").merge();
health.getRange("B2").values=[["Source health"]];
health.getRange("B2:F2").format={fill:"#E8EEF6",font:{name:"Aptos",bold:true,size:14,color:"#182B45"}};
health.getRange("B3:F3").merge();
health.getRange("B3").values=[[checked ? "Scan (UTC): "+checked+" | "+ok+" online, "+failed+" failed | "+added+" new" : "Source checks will appear after the first scan."]];
health.getRange("B4:F4").merge();
health.getRange("B4").values=[["Matching counts are before duplicate removal across sources."]];
health.getRange("B5:F5").values=[["Source","Status","Listings read","Matched filters","Issue"]];
if(sources.length) {
  const last=sources.length+5;
  health.getRange("B6:F"+last).values=sources;
  health.tables.add("B5:F"+last,true,"RadarSources").showFilterButton=true;
}
health.getRange("B5:F5").format={fill:"#334B66",font:{name:"Aptos",bold:true,color:"#FFFFFF"},rowHeight:23};
for(const [col,width] of [["B",31],["C",15],["D",16],["E",18],["F",38]])
  health.getRange(col+":"+col).format.columnWidth=width;
health.freezePanes.freezeRows(5);
w.recalculate();
const x=await SpreadsheetFile.exportXlsx(w);
await x.save(output);
const check=await SpreadsheetFile.importXlsx(await FileBlob.load(output));
const page=check.worksheets.getItem("Jobs");
if(page.getRange("D5").values[0][0]!=="Job title") throw Error("Invalid export header");
if(rows.length && (page.getRange("B6").values[0][0]!==rows[0][0] || page.getRange("D"+n).values[0][0]!==rows.at(-1)[2])) throw Error("Invalid export data");
const audited=check.worksheets.getItem("Sources");
if(audited.getRange("E5").values[0][0]!=="Matched filters") throw Error("Invalid health header");
if(sources.length && audited.getRange("B"+(sources.length+5)).values[0][0]!==sources.at(-1)[0]) throw Error("Incomplete health rows");
console.log("Verified workbook: "+rows.length+" jobs, "+sources.length+" sources");