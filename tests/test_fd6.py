"""FD6 public contracts; private sealed-data assertions run only when the local study is installed."""
import json
import os
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from common import canonical,read,sha
from fd6_paths import FD,HIST,LEARN,P,REPLAY,digest
from fd6_control import MAX_OUTPUT,payload,money
from fd6_sandbox import check_source
from fd6_runner import EMPTY,experience,schema_for,begin
from fd6_assets import assemble
from fd6_cases import boundary,packet
from fd6_learn import contract_fixed
from fd6_sample import selection

class Contracts(unittest.TestCase):
    def test_budget_and_cost(self):
        body=payload([{"role":"user","content":"sample"}])
        self.assertEqual(body["max_tokens"],393216)
        self.assertEqual(money([1000000,1000000,1000000],"USD",1),0.753)
        self.assertEqual(money([0,0,1000000],"CNY",2),8)
    def test_workflow_preserves_nonterminal_contract(self):
        self.assertFalse(contract_fixed({"case":"F04","decisions":[{"fixed":True,"pending":2,"turn":2}],"ops":[],"final":""}))
        self.assertTrue(contract_fixed({"case":"F04","decisions":[{"fixed":True,"pending":2,"turn":2},{}],
                                        "ops":[{"turn":2,"ok":True},{"turn":2,"ok":True}],"final":"visible reply"}))
    def test_experience_edit_removal(self):
        asset={**EMPTY,"experience":["verify source"],"edits":[{"old":"verify","new":"check"}]}
        self.assertEqual(experience("manual",asset),"manual\n\ncheck source")
        self.assertEqual(experience("",EMPTY),"")
    def test_isolated_menus(self):
        orig=[{"type":"function","function":{"name":"search"}}]
        self.assertEqual(schema_for(orig,"O",EMPTY),orig)
        self.assertEqual([t["function"]["name"] for t in schema_for(orig,"P",EMPTY)],["search","run_python"])
        self.assertEqual([t["function"]["name"] for t in schema_for(orig,"H",EMPTY)],["search","read_document"])
    def test_no_host_execution(self):
        for src in ["import os\ndef run(a,g): return 1","def run(a,g): return open('x').read()"]:
            with self.assertRaises(ValueError): check_source(src)
    def test_held_cases_unavailable(self):
        for case in ("F03","F05","F02","N01"):
            with self.assertRaises(ValueError): packet(case)

@unittest.skipUnless((FD/"system/sandbox.json").exists(),"needs secured local FD6 environment")
class Installed(unittest.TestCase):
    def test_real_sandbox_grant(self):
        from fd6_sandbox import execute
        src="def run(args,get_seen_document):\n    return get_seen_document(args['d'])[::-1]"
        ok=execute(src,{"d":"a"},{"a"},{"a":"réel Ω"}.__getitem__)
        self.assertEqual(ok["result"],"Ω leér")
        denied=execute(src,{"d":"b"},{"a"},lambda d:self.fail("host consulted for unseen document"))
        self.assertIn("error",denied)
    def test_true_boundaries(self):
        for c in HIST:
            b=boundary(c)
            self.assertEqual(b,begin(c))
            self.assertEqual(digest(b["wire"]),read(P/"history.lock.json")[c]["prefix_sha256"])
    def test_review_isolation(self):
        def inspect(v):
            if isinstance(v,dict):
                self.assertFalse(set(v)&{"reasoning_content","target","correct_answer","golden_answers","grade"})
                for x in v.values(): inspect(x)
            elif isinstance(v,list):
                for x in v: inspect(x)
        for c in LEARN:
            p=read(FD/"cases"/(c+".packet.json"));inspect(p)
            self.assertNotIn("reader.py",p["harness_sources"])
            self.assertEqual(len(p["trajectory"]),read(P/"history.lock.json")[c]["packet_events"])
    def test_gold_and_permission_rejected(self):
        with self.assertRaises(ValueError):
            assemble(EMPTY,{"experience":read(FD/"scoring/T03.gold.json")["target"]},"A","T03")
        with self.assertRaises(ValueError): assemble(EMPTY,{"workflow":{"code":"def run(a,g): return 1"}},"A","T03")
    def test_frozen_sample(self):
        records,used,_=selection()
        frozen=read(P/"sample_manifest.redacted.json")["cases"]
        self.assertEqual(len(set(x["qid"] for x in records)),6)
        self.assertFalse(used&{x["qid"] for x in records})
        self.assertEqual([sha(x["qid"].encode()) for x in records],[x["qid_sha256"] for x in frozen])
    def test_old_stop_unknown(self):
        p=FD/"runs/learn-F04-O.json"
        if not p.exists(): self.skipTest("source not run")
        r=read(p);self.assertEqual(r["status"],"unknown")
        self.assertEqual(r["final"],"")
        self.assertEqual(r["operations"],0)
    def test_normal_visible_final(self):
        p=FD/"runs/learn-T02-O.json"
        if not p.exists(): self.skipTest("source not run")
        r=read(p);self.assertTrue(r["final"])
        self.assertEqual(r["status"],"completed")
        d=read(FD/"http"/(r["decisions"][-1]["id"]+".response.json"))
        self.assertEqual(r["final"],d["choices"][0]["message"]["content"])
