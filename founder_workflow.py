"""Local, provider-independent founder decision records.

Records are user-supplied, not verified market facts or financial/legal advice.
The separate table avoids clobbering records when a TUI project JSON is replaced.
"""
import argparse
import json
import os
import sqlite3
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation

DOMAINS = {
    "customer": ("Problem/JTBD", "Interview target customers about their last real workaround."),
    "competition": ("Competition/positioning", "Compare existing alternatives and customer switching constraints."),
    "market": ("Market size", "Record reachable segment, unit count, price and bottom-up assumptions."),
    "product": ("Product/MVP", "Test the smallest workflow against a real customer task."),
    "distribution": ("GTM/channels/sales", "Run a bounded channel test and record responses versus effort."),
    "pricing": ("Pricing/revenue", "Test willingness to pay through a concrete offer without charging."),
    "economics": ("Unit economics/cash/runway", "Record explicit currency, cost, margin and cash-flow assumptions."),
    "operations": ("Operations/team", "Identify delivery bottleneck, owner and capacity."),
    "risk": ("Risk/legal/privacy", "List exposure, affected users and protective controls; obtain qualified advice as needed."),
    "traction": ("Traction/metrics", "Define a baseline, cohort and behavior metric; avoid vanity metrics."),
    "capital": ("Investor story", "Link the story to documented customer results and financing assumptions."),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS founder_records (
    project_name TEXT NOT NULL,
    record_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (project_name, record_id)
)
"""
KINDS = ("hypothesis", "evidence", "experiment", "result", "model", "stage", "brief")
STAGE_FOCUS = {"discovery": "Customer jobs, pain, alternatives and evidence quality before build.", "validation": "Test demand, willingness to pay and focused MVP before scaling.", "launch": "Measure activation, acquisition, delivery risks and cash.", "growth": "Review retention, channel economics, team capacity and financing assumptions."}
FRAMEWORK_VERSION = 1
MODEL_FIELDS = {
    "customer_job": ("customer", ("segment", "context", "job", "workaround", "pain", "desired_outcome")),
    "business_model": ("customer", ("segment", "value", "channel", "relationship", "revenue", "resources", "activities", "partners", "costs")),
    "alternatives": ("competition", ("alternative", "switching_cost", "differentiator", "proof_needed")),
    "market_size": ("market", ("currency", "total_customers", "reachable_customers", "initial_customers", "annual_price")),
    "mvp_priority": ("product", ("feature", "reach", "impact", "confidence", "effort_days")),
    "funnel": ("distribution", ("channel", "exposures", "leads", "sales", "acquisition_cost", "currency")),
    "unit_economics": ("economics", ("currency", "price_per_unit", "variable_cost_per_unit", "cash", "monthly_inflow", "monthly_outflow")),
    "activation_retention": ("traction", ("cohort", "period", "eligible_users", "activated_users", "returning_activated_users")),
    "operations": ("operations", ("activity", "owner", "capacity", "bottleneck")),
    "risk_register": ("risk", ("risk", "affected_users", "control", "review_needed")),
    "investor_story": ("capital", ("customer_problem", "evidence", "business_model", "milestone", "funding_need", "use_of_funds")),
    "pricing": ("pricing", ("buyer", "offer", "currency", "proposed_price", "price_test", "comparison")),
}
NUMERIC = {"total_customers","reachable_customers","initial_customers","annual_price","reach","impact","confidence","effort_days","exposures","leads","sales","acquisition_cost","price_per_unit","variable_cost_per_unit","cash","monthly_inflow","monthly_outflow","eligible_users","activated_users","returning_activated_users","proposed_price"}
COUNT_FIELDS = {"total_customers","reachable_customers","initial_customers","reach","exposures","leads","sales","eligible_users","activated_users","returning_activated_users"}

def model_values(model, raw):
    if model not in MODEL_FIELDS:
        raise ValueError("Unknown framework model")
    def unique_pairs(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise ValueError("Duplicate model field: "+key)
            result[key]=value
        return result
    try:
        data=json.loads(raw, parse_float=Decimal, parse_int=Decimal, object_pairs_hook=unique_pairs)
    except (ValueError,TypeError):
        raise ValueError("Model inputs must be a JSON object") from None
    if not isinstance(data,dict) or set(data)!=set(MODEL_FIELDS[model][1]):
        raise ValueError("Model inputs must contain exactly: "+", ".join(MODEL_FIELDS[model][1]))
    for k,v in data.items():
        if v is None:
            continue
        if k in NUMERIC:
            if not isinstance(v,Decimal) or not v.is_finite() or v<0 or v>Decimal("1e12"):
                raise ValueError(k+" must be a finite nonnegative number or null")
            if k in COUNT_FIELDS and v!=v.to_integral_value():
                raise ValueError(k+" must be an integer count")
        else:
            _text(v,k)
            if k=="currency" and (len(v)!=3 or not v.isalpha() or not v.isascii() or not v.isupper()):
                raise ValueError("Currency must be a three-letter uppercase code")
    def ordered(*keys):
        vals=[data[k] for k in keys if data[k] is not None]
        if vals!=sorted(vals,reverse=True):
            raise ValueError("Inconsistent nested counts: "+", ".join(keys))
    if model=="market_size": ordered("total_customers","reachable_customers","initial_customers")
    if model=="funnel": ordered("exposures","leads","sales")
    if model=="activation_retention": ordered("eligible_users","activated_users","returning_activated_users")
    if model=="mvp_priority" and data["confidence"] is not None and data["confidence"]>1:
        raise ValueError("confidence is a fraction between 0 and 1")
    return data

def model_outputs(model,data):
    def compute(fn,*keys):
        if any(data[k] is None for k in keys): return "unknown (missing input)"
        try:
            value=fn(*(data[k] for k in keys))
            return str(value.quantize(Decimal("0.01")))
        except (ZeroDivisionError,InvalidOperation):
            return "unknown (zero denominator or out-of-range result)"
    def calc(fn,*keys):
        if "currency" in data and data["currency"] is None: return "unknown (currency unspecified)"
        return compute(fn,*keys)
    mult=lambda a,b:a*b
    def ratio(a,b):
        if not b: raise ZeroDivisionError()
        return a/b
    if model=="market_size":
        return {n:calc(mult,k,"annual_price") for n,k in (("TAM annual","total_customers"),("SAM annual","reachable_customers"),("SOM annual","initial_customers"))}
    if model=="mvp_priority":
        return {"RICE-style ranking (reach × impact × confidence / effort days)":compute(lambda r,i,c,e:ratio(r*i*c,e),"reach","impact","confidence","effort_days")}
    if model=="funnel":
        return {"Lead conversion fraction":compute(ratio,"leads","exposures"),"Sales conversion fraction":compute(ratio,"sales","leads"),"Cost per acquired customer":calc(ratio,"acquisition_cost","sales")}
    if model=="unit_economics":
        out={"Contribution per unit":calc(lambda p,c:p-c,"price_per_unit","variable_cost_per_unit"),"Contribution margin fraction":calc(lambda p,c:ratio(p-c,p),"price_per_unit","variable_cost_per_unit"),"Monthly net burn":calc(lambda i,o:o-i,"monthly_inflow","monthly_outflow")}
        if data["cash"] is None or data["monthly_inflow"] is None or data["monthly_outflow"] is None or data["currency"] is None:
            out["Runway months"]="unknown (missing input)"
        elif data["monthly_inflow"]>=data["monthly_outflow"]:
            out["Runway months"]="not burning cash in this scenario; no finite estimate"
        else: out["Runway months"]=calc(lambda cash,i,o:ratio(cash,o-i),"cash","monthly_inflow","monthly_outflow")
        return out
    if model=="activation_retention":
        return {"Activation fraction":compute(ratio,"activated_users","eligible_users"),"Activated-cohort retention fraction":compute(ratio,"returning_activated_users","activated_users")}
    return {}

FIELDS = {
    "hypothesis": ("id", "domain", "claim", "impact"),
    "evidence": ("id", "hypothesis", "direction", "method", "source", "observed_on", "observation"),
    "experiment": ("id", "hypothesis", "method", "metric", "threshold", "deadline", "pass_action", "fail_action"),
    "result": ("id", "experiment", "observed_on", "measurement", "outcome", "source"),
    "model": ("id", "hypothesis", "framework", "inputs"),
    "stage": ("id", "stage"),
    "brief": ("id", "hypothesis", "audience", "problem", "hook", "before", "after", "action", "benefit", "cta", "caption", "source", "rights", "format", "owner", "next_date"),
}

def _text(value, key):
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        raise ValueError(f"{key} must be nonempty text of at most 2,000 characters")
    if any(ord(c) < 32 and c not in "\n\t\r" for c in value):
        raise ValueError(f"{key} contains control characters")
    return value.strip()

def _date(value, key):
    try:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be YYYY-MM-DD") from None

def table_exists(conn):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='founder_records'").fetchone())

def delete_ledger(conn, project_name):
    if table_exists(conn):
        conn.execute("DELETE FROM founder_records WHERE project_name=?", (project_name,))

def _records(conn, project_name):
    if not table_exists(conn):
        return []
    return [dict(json.loads(payload), kind=kind) for kind,payload in conn.execute(
        "SELECT kind,payload FROM founder_records WHERE project_name=? ORDER BY rowid", (project_name,))]

def read_ledger(db_path, project_name):
    with closing(sqlite3.connect(db_path)) as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE name=?", (project_name,)).fetchone():
            raise ValueError("Project not found")
        return _records(conn, project_name)

def append_record(db_path, project_name, kind, record):
    if kind not in KINDS or set(record) != set(FIELDS[kind]):
        raise ValueError("Invalid record kind or fields")
    record = {k: _text(v,k) for k,v in record.items()}
    if len(record["id"]) > 80 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in record["id"]):
        raise ValueError("id must contain 1–80 ASCII letters, digits, hyphens or underscores")
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM projects WHERE name=?", (project_name,)).fetchone():
            raise ValueError("Project not found")
        conn.execute(SCHEMA)
        previous = {r["id"]:r for r in _records(conn,project_name)}
        if record["id"] in previous:
            raise ValueError("Record ID already exists; append a new record instead")
        def reference(key, expected):
            if record[key] not in previous or previous[record[key]]["kind"] != expected:
                raise ValueError(f"{key} must reference an existing {expected} in this project")
        if kind == "hypothesis":
            if record["domain"] not in DOMAINS or record["impact"] not in ("low","medium","high"):
                raise ValueError("Unknown domain or impact")
        elif kind == "evidence":
            reference("hypothesis","hypothesis")
            if record["direction"] not in ("support","contradict","inconclusive"):
                raise ValueError("Invalid evidence direction")
            _date(record["observed_on"],"observed_on")
        elif kind == "experiment":
            reference("hypothesis","hypothesis")
            _date(record["deadline"],"deadline")
        elif kind == "brief":
            reference("hypothesis","hypothesis")
            _date(record["next_date"],"next_date")
        elif kind == "stage":
            if record["stage"] not in STAGE_FOCUS: raise ValueError("Unknown stage")
        elif kind == "model":
            reference("hypothesis","hypothesis")
            model_values(record["framework"],record["inputs"])
            if MODEL_FIELDS[record["framework"]][0] != previous[record["hypothesis"]]["domain"]:
                raise ValueError("Framework must match the hypothesis domain")
        else:
            reference("experiment","experiment")
            if record["outcome"] not in ("pass","fail","inconclusive"):
                raise ValueError("Invalid reported outcome")
            if any(r["kind"]=="result" and r["experiment"]==record["experiment"] for r in previous.values()):
                raise ValueError("Experiment already has a result; plan a follow-up experiment")
            _date(record["observed_on"],"observed_on")
        if kind=="model": record["framework_version"]=FRAMEWORK_VERSION
        conn.execute("INSERT INTO founder_records VALUES (?,?,?,?)",
                     (project_name, record["id"], kind, json.dumps(record, ensure_ascii=False)))

def _safe(text):
    # Markdown lines are informational, not executable commands.
    return " ".join(text.split()).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

def synthesize(records):
    """Compute evidence status from explicit links; never fabricate a validation score."""
    hypotheses = [r for r in records if r["kind"] == "hypothesis"]
    evidence = [r for r in records if r["kind"] == "evidence"]
    experiments = [r for r in records if r["kind"] == "experiment"]
    results = {r["experiment"]:r for r in records if r["kind"] == "result"}
    rows = []
    for h in hypotheses:
        linked = [e for e in evidence if e["hypothesis"] == h["id"]]
        tests = [e for e in experiments if e["hypothesis"] == h["id"]]
        directions = {e["direction"] for e in linked}
        directions.update({"pass":"support","fail":"contradict","inconclusive":"inconclusive"}[results[e["id"]]["outcome"]]
                          for e in tests if e["id"] in results)
        if {"support","contradict"} <= directions: status = "mixed"
        elif "contradict" in directions: status = "contradiction reported"
        elif "support" in directions: status = "support reported (not independently validated)"
        elif directions: status = "inconclusive"
        else: status = "untested"
        outstanding = [e for e in tests if e["id"] not in results]
        rows.append({"hypothesis":h,"status":status,"evidence":linked,"experiments":tests,"outstanding":outstanding,
                     "priority": ({"high":0,"medium":1,"low":2}[h["impact"]],
                                  0 if status in ("mixed","contradiction reported") else 1 if status in ("untested","inconclusive") else 2)})
    return sorted(rows,key=lambda row:(row["priority"],row["hypothesis"]["id"]))

def render_ledger(records):
    rows = synthesize(records)
    results = {r["experiment"]:r for r in records if r["kind"]=="result"}
    lines = ["Local founder decision ledger — user-reported observations only; no independent validation or automatic decision.", "",
             "### Prioritized next actions"]
    stages=[r["stage"] for r in records if r["kind"]=="stage"]
    lines.append("Stage: "+(stages[-1]+" — "+STAGE_FOCUS[stages[-1]] if stages else "Unspecified; set one to focus the review."))
    for row in rows:
        h = row["hypothesis"]
        gap = DOMAINS[h["domain"]][1]
        if row["status"] in ("mixed","contradiction reported"):
            proposed = "Resolve contradictory evidence before committing resources. "
        else:
            proposed = ""
        if row["outstanding"]:
            proposed += "Run/record planned experiment(s): "+", ".join(e["id"] for e in row["outstanding"])+"."
        else:
            completed=[e for e in row["experiments"] if e["id"] in results]
            if completed:
                e=completed[-1]; outcome=results[e["id"]]["outcome"]
                if outcome=="pass" and row["status"] not in ("mixed","contradiction reported"):
                    proposed += "Review predeclared pass action: "+_safe(e["pass_action"])+". "
                elif outcome=="fail":
                    proposed += "Review predeclared fail action: "+_safe(e["fail_action"])+". "
                else:
                    proposed += "Plan a follow-up experiment before advancing. "
            proposed += gap
        lines.append(f"- **{h['id']} ({h['impact']} impact)** — {row['status']}: {proposed}")
    if not rows: lines.append("- Add a testable hypothesis about the highest-risk unknown.")
    lines += ["", "### Coverage and open gaps"]
    for domain,(title,gap) in DOMAINS.items():
        group = [r for r in rows if r["hypothesis"]["domain"]==domain]
        lines.append(f"- **{title}:** "+("; ".join(r["hypothesis"]["id"]+": "+r["status"] for r in group) if group else "Not assessed — "+gap))
    lines += ["","### Evidence and experiment history"]
    for row in rows:
        h=row["hypothesis"]
        lines.append(f"- **{h['id']}:** {_safe(h['claim'])}")
        for e in row["evidence"]:
            lines.append(f"  - {e['id']} | {e['direction']} | {e['observed_on']} | {_safe(e['method'])} | source: {_safe(e['source'])} | {_safe(e['observation'])}")
        for e in row["experiments"]:
            lines.append(f"  - Experiment {e['id']} | {_safe(e['method'])} | metric: {_safe(e['metric'])} | threshold: {_safe(e['threshold'])} | deadline: {e['deadline']}")
            lines.append(f"    - Pass action: {_safe(e['pass_action'])}; fail action: {_safe(e['fail_action'])}")
            if e["id"] in results:
                r=results[e["id"]]
                lines.append(f"    - Result {r['id']} | reported {r['outcome']} | {r['observed_on']} | {_safe(r['measurement'])} | source: {_safe(r['source'])}")
            else: lines.append("    - Pending result.")
    lines += ["", f"### Structured frameworks (registry v{FRAMEWORK_VERSION})",
              "Model inputs are explicit user assumptions (null = unknown), not verified facts. Outputs are scenario arithmetic, not advice."]
    models=[r for r in records if r["kind"]=="model"]
    for key,(domain,fields) in MODEL_FIELDS.items():
        items=[r for r in models if r["framework"]==key]
        if not items:
            lines.append(f"- **{key}:** not entered; fields: "+", ".join(fields))
        for item in items:
            lines.append(f"- **{key} {item['id']}** (hypothesis {item['hypothesis']}, v{item.get('framework_version','unknown')})")
            if item.get("framework_version")!=FRAMEWORK_VERSION:
                lines.append("  - Unsupported registry version; retained without calculation.")
                continue
            raw=model_values(key,item["inputs"])
            for name,val in raw.items():
                lines.append(f"  - {name}: "+("unknown" if val is None else _safe(str(val))))
            for name,value in model_outputs(key,raw).items(): lines.append(f"  - **{name}:** {value}")
    lines += ["", "### Draft marketing/demo briefs — not published or submitted"]
    for b in (r for r in records if r["kind"]=="brief"):
        lines.append(f"- **Brief {b['id']}** (hypothesis {b['hypothesis']})")
        for key in FIELDS["brief"][2:]: lines.append(f"  - {key}: "+_safe(b[key]))
    lines.append("Views and engaged views are reach indicators, not leads, pilots, campaign approvals or payout.")
    return "\n".join(lines)

def cli(argv):
    parser = argparse.ArgumentParser(prog=("aicofounder" if __package__ else "python main.py") + " --founder", description="Work with a local evidence and decision ledger; no AI provider.")
    parser.add_argument("--db", help="Existing project database path (default: Venture workspace)")
    parser.add_argument("project")
    sub = parser.add_subparsers(dest="kind",required=True)
    init=sub.add_parser("init",help="Create an empty project without optional providers")
    for key in ("idea","audience","problem"): init.add_argument("--"+key,required=True)
    sub.add_parser("show",help="Show evidence, framework calculations and next actions")
    sub.add_parser("export",help="Save a new non-overwriting Markdown report")
    sub.add_parser("frameworks")
    for kind in KINDS:
        p=sub.add_parser(kind)
        for field in FIELDS[kind]:
            p.add_argument("--"+field.replace("_","-"),required=True)
    args=parser.parse_args(argv)
    db=args.db or os.path.join(os.path.expanduser("~"), ".venture", "projects.db")
    try:
        if args.kind not in ("frameworks","init") and not os.path.isfile(db):
            raise ValueError("Existing project database not found; create a Venture project first")
        if args.kind=="init":
            name=_text(args.project,"project")
            if name!=args.project: raise ValueError("Project name must not have surrounding whitespace")
            data={key:_text(getattr(args,key),key) for key in ("idea","audience","problem")}
            data["name"]=name
            if not args.db: os.makedirs(os.path.dirname(db),exist_ok=True)
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, data TEXT)")
                conn.execute("INSERT INTO projects (name,data) VALUES (?,?)",(name,json.dumps(data)))
            print("Created project "+name+".")
        elif args.kind=="frameworks":
            print(json.dumps({"version":FRAMEWORK_VERSION,"models":MODEL_FIELDS},indent=2))
        elif args.kind=="show":
            print(render_ledger(read_ledger(db,args.project)))
        elif args.kind=="export":
            if __package__:
                from .state_manager import StateManager
            else:
                from state_manager import StateManager
            manager=StateManager(args.db)
            result=manager.export_report(args.project)
            if result=="Project not found.": raise ValueError(result)
            print(result)
        else:
            append_record(db,args.project,args.kind,{field:getattr(args,field) for field in FIELDS[args.kind]})
            print(f"Saved {args.kind} {args.id}.")
        return 0
    except (ValueError,sqlite3.Error,OSError) as exc:
        parser.exit(2,f"Error: {exc}\n")
