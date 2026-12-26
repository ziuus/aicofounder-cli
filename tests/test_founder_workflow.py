import ast
import asyncio
import json
import types
from unittest.mock import patch
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from state_manager import StateManager
from founder_workflow import append_record, read_ledger, synthesize, render_ledger, model_values, model_outputs, MODEL_FIELDS

ROOT = Path(__file__).resolve().parents[1]

class FounderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "projects.db"
        self.state = StateManager(str(self.db))
        self.state.save_project("Demo", {"idea":"existing idea","audience":"owner","unknown_field":{"a":1}})
        self.state.save_project("Other", {"idea":"other"})
    def add(self, kind, record, project="Demo"):
        append_record(str(self.db),project,kind,record)
    def records(self, project="Demo"):
        return read_ledger(str(self.db),project)
    def hypothesis(self, id="h1",domain="customer",impact="high"):
        self.add("hypothesis",{"id":id,"domain":domain,"claim":"Test a synthetic hypothesis", "impact":impact})
    def evidence(self,id,direction,hypothesis="h1"):
        return {"id":id,"hypothesis":hypothesis,"direction":direction,"method":"synthetic interview","source":"fixture","observed_on":"2026-01-01","observation":"Synthetic observation"}
    def experiment(self):
        return {"id":"x1","hypothesis":"h1","method":"test","metric":"responses","threshold":"3 of 5","deadline":"2026-01-15","pass_action":"prototype","fail_action":"revise"}
    def test_legacy_project_and_no_mutation_on_show(self):
        self.assertEqual(self.records(),[])
        self.assertIn("Not assessed",render_ledger(self.records()))
        self.assertEqual(self.state.load_project("Demo")["unknown_field"],{"a":1})
        with sqlite3.connect(self.db) as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='founder_records'").fetchone())
    def test_mixed_evidence_not_validated(self):
        self.hypothesis()
        self.add("evidence",self.evidence("e1","support"))
        self.add("evidence",self.evidence("e2","contradict"))
        self.assertEqual(synthesize(self.records())[0]["status"],"mixed")
        report=render_ledger(self.records())
        self.assertIn("Resolve contradictory evidence",report)
        self.assertIn("e1",report); self.assertIn("e2",report)
    def test_missing_support_is_not_validation(self):
        self.hypothesis()
        self.assertEqual(synthesize(self.records())[0]["status"],"untested")
        self.add("evidence",self.evidence("e1","support"))
        self.assertIn("not independently validated",synthesize(self.records())[0]["status"])
    def test_duplicate_and_cross_project_records_rejected_atomically(self):
        self.hypothesis()
        with self.assertRaises(ValueError): self.hypothesis()
        with self.assertRaises(ValueError): self.add("evidence",self.evidence("e1","support"),"Other")
        with self.assertRaises(ValueError): self.add("evidence",self.evidence("e1","nonsense"))
        self.assertEqual(len(self.records()),1); self.assertEqual(self.records("Other"),[])
    def test_invalid_date_and_reference(self):
        self.hypothesis()
        with self.assertRaises(ValueError): self.add("evidence",dict(self.evidence("e1","support"), observed_on="2026-02-30"))
        with self.assertRaises(ValueError): self.add("evidence",self.evidence("e1","support","missing"))
        with self.assertRaises(ValueError): self.add("hypothesis",{"id":"bad id","domain":"customer","claim":"x","impact":"high"})
        self.assertEqual(len(self.records()),1)
    def test_experiment_result_and_next_action(self):
        self.hypothesis()
        self.add("experiment",self.experiment())
        self.assertIn("Run/record planned experiment(s): x1",render_ledger(self.records()))
        result={"id":"r1","experiment":"x1","observed_on":"2026-01-16","measurement":"1 of 5","outcome":"fail","source":"synthetic test"}
        self.add("result",result)
        with self.assertRaises(ValueError): self.add("result",dict(result,id="r2"))
        self.assertEqual(synthesize(self.records())[0]["status"],"contradiction reported")
        self.assertIn("Fail action: revise".lower(),render_ledger(self.records()).lower())
    def test_prioritizes_critical_contradiction(self):
        self.hypothesis("low",impact="low"); self.hypothesis("high"); self.hypothesis("mixed")
        self.add("evidence",self.evidence("e1","contradict","mixed"))
        self.assertEqual([r["hypothesis"]["id"] for r in synthesize(self.records())],["mixed","high","low"])
    def test_normal_project_save_retains_ledger_and_export_includes_it(self):
        self.hypothesis(); self.state.save_project("Demo",{"idea":"changed","unknown_field":42})
        self.assertEqual(len(self.records()),1)
        report=Path(self.state.export_report("Demo")).read_text()
        self.assertIn("Evidence & founder decisions",report); self.assertIn("h1",report); self.assertIn("changed",report)
    def test_delete_and_recreate_no_orphan(self):
        self.hypothesis(); self.state.delete_project("Demo")
        self.state.save_project("Demo",{"idea":"new"})
        self.assertEqual(self.records(),[])
    def test_market_sizing_unknown_and_invalid(self):
        d={"currency":"INR","total_customers":1000,"reachable_customers":200,"initial_customers":20,"annual_price":100}
        raw=model_values("market_size",json.dumps(d))
        self.assertEqual(model_outputs("market_size",raw),{"TAM annual":"100000.00","SAM annual":"20000.00","SOM annual":"2000.00"})
        d["annual_price"]=None
        self.assertIn("unknown",model_outputs("market_size",model_values("market_size",json.dumps(d)))["SOM annual"])
        with self.assertRaises(ValueError): model_values("market_size",json.dumps(dict(d,initial_customers=300)))
        with self.assertRaises(ValueError): model_values("market_size",json.dumps(dict(d,total_customers=True)))
    def test_unit_economics_runway(self):
        d={"currency":"INR","price_per_unit":100,"variable_cost_per_unit":40,"cash":10000,"monthly_inflow":2000,"monthly_outflow":4000}
        out=model_outputs("unit_economics",model_values("unit_economics",json.dumps(d)))
        self.assertEqual(out["Runway months"],"5.00");self.assertEqual(out["Contribution margin fraction"],"0.60")
        d["price_per_unit"]=0;d["monthly_outflow"]=1000
        out=model_outputs("unit_economics",model_values("unit_economics",json.dumps(d)))
        self.assertIn("zero denominator",out["Contribution margin fraction"]);self.assertIn("not burning",out["Runway months"])
        d["cash"]=None;self.assertIn("unknown",model_outputs("unit_economics",model_values("unit_economics",json.dumps(d)))["Runway months"])
    def test_mvp_funnel_retention_math(self):
        m={"feature":"x","reach":100,"impact":2,"confidence":0.5,"effort_days":5}
        self.assertEqual(list(model_outputs("mvp_priority",model_values("mvp_priority",json.dumps(m))).values()),["20.00"])
        f={"channel":"fixture","exposures":0,"leads":0,"sales":0,"acquisition_cost":0,"currency":"INR"}
        self.assertTrue(all("unknown" in v for v in model_outputs("funnel",model_values("funnel",json.dumps(f))).values()))
        a={"cohort":"fixture","period":"7d","eligible_users":20,"activated_users":10,"returning_activated_users":5}
        self.assertEqual(model_outputs("activation_retention",model_values("activation_retention",json.dumps(a))),{"Activation fraction":"0.50","Activated-cohort retention fraction":"0.50"})
    def test_all_frameworks_record_validated_and_linked(self):
        for i,(key,(domain,fields)) in enumerate(MODEL_FIELDS.items()):
            hid=f"h{i}"; self.hypothesis(hid,domain)
            self.add("model",{"id":f"m{i}","hypothesis":hid,"framework":key,"inputs":json.dumps(dict.fromkeys(fields))})
        self.assertEqual(len(self.records()),2*len(MODEL_FIELDS))
        report=render_ledger(self.records())
        self.assertIn("registry v1",report);self.assertIn("unknown (missing input)",report)
        with self.assertRaises(ValueError): self.add("model",{"id":"bad","hypothesis":"h0","framework":"market_size","inputs":json.dumps(dict.fromkeys(MODEL_FIELDS["market_size"][1]))})
        with self.assertRaises(ValueError): model_values("customer_job",'{"job":"x","job":"y"}')
    def test_real_entrypoint_no_provider(self):
        def run(*args):
            return subprocess.run([sys.executable,str(ROOT/"main.py"),"--founder","--db",str(self.db),"Demo",*args],cwd=self.tmp.name,capture_output=True,text=True,timeout=10)
        r=run("frameworks");self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(json.loads(r.stdout)["version"],1)
        r=run("hypothesis","--id","h1","--domain","customer","--claim","synthetic","--impact","high")
        self.assertEqual(r.returncode,0,r.stderr)
        r=run("show");self.assertEqual(r.returncode,0,r.stderr);self.assertIn("h1",r.stdout)
        r=run("hypothesis","--id","h1","--domain","customer","--claim","duplicate","--impact","high")
        self.assertEqual(r.returncode,2,r.stderr)
        self.assertEqual(len(self.records()),1)
    def test_concurrent_cli_appends_preserve_all_records(self):
        commands=[[sys.executable,str(ROOT/"main.py"),"--founder","--db",str(self.db),"Demo","hypothesis","--id",f"parallel{i}","--domain","product","--claim","synthetic","--impact","medium"] for i in range(8)]
        procs=[subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for cmd in commands]
        for p in procs:
            output,error=p.communicate(timeout=15)
            self.assertEqual(p.returncode,0,error)
        self.assertEqual({r["id"] for r in self.records()},{f"parallel{i}" for i in range(8)})
    def test_stage_history_and_focused_actions(self):
        self.add("stage",{"id":"s1","stage":"discovery"})
        self.add("stage",{"id":"s2","stage":"launch"})
        self.assertIn("Stage: launch",render_ledger(self.records()))
        with self.assertRaises(ValueError): self.add("stage",{"id":"s3","stage":"unknown"})
        self.assertEqual(len(self.records()),2)
    def test_fictional_crois_flow_through_fresh_cli_processes(self):
        db=Path(self.tmp.name)/"crois.db"
        def run(project,*args):
            result=subprocess.run([sys.executable,str(ROOT/"main.py"),"--founder","--db",str(db),project,*args],cwd=self.tmp.name,text=True,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            return result.stdout
        def record(project,kind,fields):
            return run(project,kind,*[part for k,v in fields.items() for part in ("--"+k.replace("_","-"),v)])
        source="https://example.invalid/fictional-crois-workflow"
        run("Crois fictional","init","--idea","Quote change desk","--audience","Consenting tour operators","--problem","Supplier confirmation rechecks")
        run("Unrelated","init","--idea","Unrelated","--audience","Other","--problem","Other")
        record("Crois fictional","stage",{"id":"s1","stage":"validation"})
        record("Crois fictional","hypothesis",{"id":"h1","domain":"customer","claim":"One date change forces five supplier and quote rechecks","impact":"high"})
        record("Crois fictional","evidence",{"id":"e0","hypothesis":"h1","direction":"inconclusive","method":"fictional public workflow context","source":source,"observed_on":"2026-01-01","observation":"Synthetic public context only; not an actual customer interview"})
        record("Crois fictional","evidence",{"id":"e1","hypothesis":"h1","direction":"support","method":"fictional operator interview","source":"synthetic interview fixture","observed_on":"2026-01-01","observation":"A fictional consenting operator described manual rechecks; no real interview"})
        record("Crois fictional","evidence",{"id":"e2","hypothesis":"h1","direction":"inconclusive","method":"fictional outreach","source":"synthetic fixture","observed_on":"2026-01-02","observation":"Silence is not rejection"})
        record("Crois fictional","experiment",{"id":"x1","hypothesis":"h1","method":"Invite five consenting fictional operators","metric":"Walkthrough requests","threshold":"At least 2 of 5 request a walkthrough","deadline":"2026-01-15","pass_action":"Proceed to pilot discussion","fail_action":"Revise positioning and repeat bounded test"})
        record("Crois fictional","brief",{"id":"b1","hypothesis":"h1","audience":"Tour operators","problem":"One date change triggers five rechecks","hook":"One date change. Five things to recheck","before":"0–5s synthetic quote approved","after":"5–10s synthetic changed date and affected supplier checks","action":"10–13s confirm one visible supplier","benefit":"Show coordinated rechecks; no measured savings claim","cta":"13–15s request a walkthrough","caption":"Fictional workflow; ask for walkthrough","source":source,"rights":"Synthetic UI; original assets; no music; verify release consent","format":"15s editable vertical 1080x1920, Content Factory review checklist","owner":"Demo owner (fictional)","next_date":"2026-01-16"})
        record("Crois fictional","result",{"id":"r1","experiment":"x1","observed_on":"2026-01-16","measurement":"1 of 5 fictional operators requested walkthrough","outcome":"fail","source":"synthetic fixture"})
        output=run("Crois fictional","show")
        for expected in ("mixed","Resolve contradictory evidence","Revise positioning","1 of 5","At least 2 of 5","One date change. Five things to recheck","15s editable","Demo owner (fictional)","2026-01-16",source,"not leads, pilots"):
            self.assertIn(expected,output)
        self.assertNotIn("One date change",run("Unrelated","show"))
        first=Path(run("Crois fictional","export").strip()); before=first.read_bytes()
        second=Path(run("Crois fictional","export").strip())
        self.assertNotEqual(first,second); self.assertEqual(first.read_bytes(),before)
        self.assertEqual(first.parent,db.parent/"reports"); self.assertEqual(second.parent,first.parent)
        self.assertIn("Revise positioning",second.read_text())
        # Save a generated, clearly fictional report only when a test caller requests it.
        target=os.environ.get("FOUNDER_FIXTURE_OUTPUT")
        if target: Path(target).write_text(output)
    def test_startup_dispatch_help_and_source_only_advisory_gate(self):
        # Optional dependencies are not installed: exercise dispatch with inert modules, never import a provider.
        import main
        calls=[]
        async def fake_minimal(): calls.append("minimal")
        fake_tui=types.ModuleType("venture_tui");fake_tui.main=lambda: calls.append("tui")
        fake_minimal_module=types.ModuleType("venture_minimal");fake_minimal_module.run_minimal=fake_minimal
        with patch.dict(sys.modules,{"venture_tui":fake_tui,"venture_minimal":fake_minimal_module}):
            with patch.object(sys,"argv",["main.py"]): main.main()
            with patch.object(sys,"argv",["main.py","--minimal"]): main.main()
        self.assertEqual(calls,["tui","minimal"])
        r=subprocess.run([sys.executable,str(ROOT/"main.py"),"--help"],text=True,capture_output=True)
        self.assertEqual(r.returncode,0);self.assertIn("Offline founder commands",r.stdout)
        tree=ast.parse((ROOT/"venture_tui.py").read_text())
        screen=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="BasePhaseScreen")
        initializer=next(n for n in screen.body if isinstance(n,ast.FunctionDef) and n.name=="__init__")
        annotation=initializer.args.args[2].annotation
        self.assertEqual(annotation.id,"VentureAgentManager")
        main_screen=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="MainScreen")
        handler=next(n for n in main_screen.body if isinstance(n,ast.FunctionDef) and n.name=="on_button_pressed")
        handler_source=ast.unparse(handler)
        self.assertIn("chat_send",handler_source); self.assertIn("render_ledger",handler_source)
        provider_tree=ast.parse((ROOT/"agent_manager.py").read_text())
        engine=next(n for n in provider_tree.body if isinstance(n,ast.ClassDef) and n.name=="LightweightGeminiEngine")
        method=next(n for n in engine.body if isinstance(n,ast.FunctionDef) and n.name=="_run_gemini_cli")
        error_type=next(n for n in provider_tree.body if isinstance(n,ast.ClassDef) and n.name=="ProviderError")
        isolated=ast.Module(body=[error_type,method],type_ignores=[])
        ns={};exec(compile(isolated,"isolated","exec"),ns)
        with self.assertRaisesRegex(RuntimeError,"read-only tool permissions"): ns["_run_gemini_cli"](None,"synthetic prompt")
        self.assertNotIn("Pushed to venture-web",(ROOT/"venture_minimal.py").read_text())
    def test_missing_db_no_creation(self):
        missing=Path(self.tmp.name)/"absent.db"
        r=subprocess.run([sys.executable,str(ROOT/"main.py"),"--founder","--db",str(missing),"Demo","show"],capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,2);self.assertFalse(missing.exists())

if __name__=="__main__": unittest.main()
