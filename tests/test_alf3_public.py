"""Synthetic tests of the actor-visible boundary. Archived real keys are a separate audit."""
import inspect
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock,patch
from alf0_actor import FORMAT,parse,settle
from alf0_common import save
from alf0_model import generate,Technical
from alf1_run import act
from alf3_common import ARMS,system,sample_seed,schedule
from alf3_wire import Dialogue,ordinary
from alf3_state import Record,Turn,state_at,visible


class Isolation(unittest.TestCase):
    reset="Your task is to: put two testwidget in testcrate."
    def row(self,cmd,out,kind="action"):
        return dict(kind=kind,raw="ACTION: "+cmd if cmd is not None else "wrong",command=cmd,
                    after=dict(observation=out,won=False,admissible=["secret 99"],done=False,score=0))
    def test_boundary(self):
        a=self.row("go to desk 99","Nothing happens.");b=self.row("go to desk 99","Nothing happens.")
        b["after"].update(won=True,score=7,admissible=["future 18"],game_id="oracle")
        self.assertEqual(ordinary(a),ordinary(b))
        with self.assertRaises(TypeError): Record(a["after"])
        with self.assertRaises(TypeError): Record(self.reset).add(a)
        for e in (a,b):
            r=state_at(self.reset,[ordinary(e)]);self.assertNotIn("desk 99",r.seen);self.assertNotIn("desk 99",r.render())
    def test_wire(self):
        world={"observation":self.reset}
        for arm in ARMS:
            a=Dialogue(world,arm);aa=Dialogue(world,arm);b=Dialogue(world,"ST")
            _,block,info=a.prepared()
            self.assertEqual(a.raw[0]["content"],system("T" if "T" in arm else "O"))
            self.assertEqual(bool(block),"S" in arm)
            if block:self.assertEqual(block,b.prepared()[1])
            for item in [self.row("go to shelf 3","You arrive at shelf 3. On the shelf 3, you see a testwidget 2."),self.row("take testwidget 2 from shelf 3","You pick up the testwidget 2 from the shelf 3.")]:
                a.add(item);aa.add(item)
            self.assertEqual(a.prepared(),aa.prepared());self.assertNotIn("[CURRENT GAME RECORD]",str(a.raw))
            self.assertEqual(str(a.prepared()[0]).count("[CURRENT GAME RECORD]"),int("S" in arm))
            self.assertEqual(b.prepared()[1],Dialogue(world,"S").prepared()[1])
    def test_state_identity(self):
        r=Record(self.reset)
        self.assertIsNone(r.holding)
        r.add(Turn("action","inventory","You are not carrying anything."))
        self.assertEqual(r.holding[0],"empty")
        for i in (1,2,1):
            obj=f"testwidget {i}"
            r.add(Turn("action","take "+obj,f"You pick up the {obj} from the shelf 1."))
            self.assertNotIn(obj,r.placements)
            r.add(Turn("action","move "+obj,f"You move the {obj} to the testcrate 1."))
        self.assertEqual(len(r.place_history),3);self.assertEqual(len(r.placements),2)
        self.assertEqual(r.goal["quantity"],2)
        r.add(Turn("action","observe","No structured response."))
        self.assertEqual(r.feedback[0],"unparsed")
    def test_other_instance_and_two_orders(self):
        r=Record("Your task is to: put a clean testspoon in testcabinet.")
        r.add(Turn("action","clean testapple 1 with sink 1","You clean the testapple 1 using the sink 1."))
        self.assertEqual(r.goal["target"],"testspoon");self.assertNotIn(("testspoon 1","clean"),r.treatments)
        for order in [(0,1),(1,0)]:
            turns=[Turn("action","use lamp 4","You turn on the lamp 4."),Turn("action","take testnote 2","You pick up the testnote 2 from the table 3.")]
            r=state_at("Your task is to: examine the testnote with the lamp.",[turns[i] for i in order])
            self.assertEqual(r.holding[0],"testnote 2");self.assertEqual(r.lamps["lamp 4"][0],"on")
            r.add(Turn("action","use lamp 4","You turn off the lamp 4."))
            self.assertEqual(r.lamps["lamp 4"][0],"off")
    def test_future_and_sources(self):
        a=Turn("action","go to bed 5","You arrive at bed 5.")
        b=Turn("action","go to desk 9","Nothing happens.")
        r=state_at(self.reset,[a]);first=r.render()
        s=state_at(self.reset,[a,b]);s.add(Turn("format",None,FORMAT))
        self.assertEqual(first,r.render());self.assertNotIn("desk 9",s.render());self.assertEqual(s.location,("bed 5",1))
        self.assertEqual(set(s.evidence()),{"0","1","3"})
        self.assertIsNone(Record("Unrecognized goal.").goal["target"])
    def test_real_old_number_collision(self):
        from alf3_common import WR,read
        folder=WR/"episodes/C08-T";r=Record(read(folder/"reset.json")["observation"])
        for i in range(1,5):r.add(ordinary(read(folder/f"d{i:03}.event.json")))
        rejected=read(folder/"d004.event.json")["command"].removeprefix("go to ")
        self.assertIn(rejected,system("T"));self.assertNotIn(rejected,r.render());self.assertNotIn(rejected,r.seen)
    def test_dispatch_and_budget(self):
        self.assertEqual(parse({"message":{"content":"ACTION: look around"}}),("action","look around"))
        self.assertEqual(settle({"won":True,"done":True,"score":1},50,50,"action"),"won")
        self.assertEqual(settle({"won":False,"done":False},50,19,"format"),"budget_exhausted")
        with TemporaryDirectory() as tmp:
            folder=Path(tmp);w=Mock();w.call.return_value={"official":True}
            before={"ordinary":"test"}
            self.assertEqual(act(w,folder,"d001","format",None,before)[0],before)
            act(w,folder,"d002","action","look around",before)
            with self.assertRaises(Technical):act(w,folder,"d002","action","look around",before)
            w.call.assert_called_once_with("step",command="look around")
            save(folder/"m.dispatch.json",{"previous":True})
            with patch("alf0_model.server_request",side_effect=AssertionError("transport")):
                with self.assertRaises(Technical):generate(folder,"m",[],1,16384)
    def test_schedule_and_transport(self):
        from fd9_qwen_model import endpoint, server_request
        from alf0_model import SAMPLING
        self.assertFalse(SAMPLING["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(endpoint("/health"),"http://127.0.0.1:18082/health")
        with self.assertRaises(PermissionError):
            endpoint("https://unused.invalid")
        with patch("fd9_qwen_model.BASE_URL","http://unused.invalid"):
            with self.assertRaises(PermissionError):
                endpoint("/health")
        with patch("fd9_qwen_model.requests.Session") as session:
            sess=session.return_value.__enter__.return_value
            sess.request.return_value.status_code=302
            with self.assertRaises(PermissionError):server_request("/health")
            self.assertFalse(sess.trust_env)
            self.assertFalse(sess.request.call_args.kwargs["allow_redirects"])
        rows=schedule();self.assertEqual(len(rows),96)
        self.assertEqual(len({r["run"] for r in rows}),96)
        self.assertEqual(len({sample_seed("eval",r["case"],d)["actual"] for r in rows for d in range(1,51)}),1200)
        for a in ARMS:self.assertEqual(sum(r["arm"]==a for r in rows[::4]),6)
