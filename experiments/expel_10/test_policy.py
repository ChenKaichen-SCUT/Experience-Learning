"""Protocol tests only. No interaction, experience generation or evaluation labels."""
import unittest
import numpy as np
import common10
from joint_policy import decide
from engineering.temporal import input_only
class Protocol(unittest.TestCase):
    def test_disagreement_and_order(self):
        e={"p_no_effect":.1,"progress_score":.2};p={"p_no_effect":.6,"progress_score":.8}
        for bias,k in ((0.,e),(1.,p),(-1.,e)):
            m=dict(coef=np.zeros(3),mu=np.zeros(3),sd=np.ones(3),bias=bias)
            for candidates in ([e,p],[p,e]):
                d=decide(candidates,m)
                self.assertIs(candidates[d["E"]],e);self.assertIs(candidates[d["P"]],p);self.assertIs(candidates[d["J"]],k)
    def test_agreement_and_tie(self):
        e=dict(p_no_effect=.1,progress_score=.8);p=dict(p_no_effect=.5,progress_score=.2)
        self.assertEqual(decide([p,e],{})["J"],1)
        self.assertEqual(decide([p,dict(e,progress_score=.2)],{})["J"],0)
        self.assertEqual(decide([p,dict(e,p_no_effect=.5)],{})["J"],0)
    def test_future_rejected(self):
        b=dict(task="test",initial_observation="initial",latest_observation="initial",executed_history=[])
        a={"dispatched_command":"x"};self.assertEqual(input_only(b,a)["action"],a)
        with self.assertRaises(AssertionError):input_only(dict(b,after="future"),a)
        with self.assertRaises(AssertionError):input_only(b,dict(a,feedback="future"))
if __name__=="__main__":
    unittest.main()

