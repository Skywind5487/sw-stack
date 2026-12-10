"""reasoning-chain shape checks.

Tested through the check entry point only: a review folder in, one result out.
Each test writes the deliverables in order (accepting the earlier ones first), so the
chain check runs on the deliverable under test, exactly as an Agent's submission would.
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "forms"))

from test_forms_262 import COMMON, Folder, minimal  # noqa: E402

REF = {"file": "t.py", "line": 3, "text": "assert x"}


def step(code, basis_codes=None, basis_refs=None):
    return {"code": code, "statement": f"推出 {code}",
            "basis_codes": basis_codes or [],
            "basis_refs": basis_refs if basis_refs is not None else ([] if basis_codes else [REF])}


def judged(steps, route=None):
    """Write locate, expect, actual (with the given route) and a judgment whose proof is
    `steps`; return the check result of whichever deliverable was rejected, or of the
    judgment if everything passed."""
    f = Folder()
    for name in ["locate", "expect"]:
        f.write(name, minimal(name))
        assert f.check()["result"] == "通過"
    actual = minimal("actual")
    if route is not None:
        actual["route"] = route
    f.write("actual", actual)
    out = f.check()
    if out["result"] != "通過":
        return out  # the actual deliverable itself was rejected; its errors are the answer
    judgment = minimal("judgment")
    judgment["invariant"] = {"statement": "輸出一定是字串", "steps": steps}
    f.write("judgment", judgment)
    return f.check()


def kinds(out):
    return [e["type"] for e in out["errors"]]


class ProofShape(unittest.TestCase):
    def test_valid_proof_passes(self):
        out = judged([step("I1", basis_refs=[REF]), step("I2", basis_codes=["I1"])])
        self.assertEqual(out["result"], "通過", out)

    def test_duplicate_code_is_caught(self):
        out = judged([step("I1", basis_refs=[REF]), step("I1", basis_refs=[REF])])
        self.assertEqual(out["result"], "退件")
        self.assertIn("chain_duplicate_code", kinds(out))

    def test_cited_code_that_does_not_exist_is_caught(self):
        out = judged([step("I1", basis_codes=["I9"])])
        self.assertEqual(out["result"], "退件")
        self.assertIn("chain_missing_code", kinds(out))

    def test_step_without_any_basis_is_caught(self):
        out = judged([step("I1", basis_refs=[REF]), step("I2", basis_refs=[])])
        self.assertEqual(out["result"], "退件")
        self.assertIn("chain_no_basis", kinds(out))

    def test_self_cycle_is_caught(self):
        out = judged([step("I1", basis_codes=["I1"])])
        self.assertIn("chain_cycle", kinds(out))
        self.assertIn("I1 → I1", out["errors"][0]["zh"])

    def test_direct_cycle_is_caught(self):
        out = judged([step("I1", basis_codes=["I2"]), step("I2", basis_codes=["I1"])])
        self.assertIn("chain_cycle", kinds(out))

    def test_indirect_cycle_through_three_steps_is_caught(self):
        out = judged([step("I1", basis_codes=["I2"]),
                      step("I2", basis_codes=["I3"]),
                      step("I3", basis_codes=["I1"])])
        self.assertIn("chain_cycle", kinds(out))
        self.assertEqual(out["result"], "退件")

    def test_cycle_is_reported_once_not_once_per_entry_point(self):
        out = judged([step("I1", basis_codes=["I2"]),
                      step("I2", basis_codes=["I3"]),
                      step("I3", basis_codes=["I1"])])
        self.assertEqual(kinds(out).count("chain_cycle"), 1)


class RouteShape(unittest.TestCase):
    def _route(self, *steps):
        return [dict(s) for s in steps]

    def test_route_from_conclusion_to_one_end_passes(self):
        route = self._route({**REF, "terminal": False},
                            {"file": "t.py", "line": 1, "text": "x = 1", "terminal": True})
        out = judged([step("I1", basis_refs=[REF])], route=route)
        self.assertEqual(out["result"], "通過", out)

    def test_route_not_starting_at_conclusion_is_caught(self):
        route = [{"file": "t.py", "line": 9, "text": "y", "terminal": True}]
        out = judged([step("I1", basis_refs=[REF])], route=route)
        self.assertEqual(out["result"], "退件")
        self.assertIn("route_not_from_conclusion", kinds(out))

    def test_route_without_any_end_is_caught(self):
        route = self._route({**REF, "terminal": False},
                            {"file": "t.py", "line": 1, "text": "x = 1", "terminal": False})
        out = judged([step("I1", basis_refs=[REF])], route=route)
        self.assertIn("route_no_end", kinds(out))

    def test_end_that_is_not_the_last_line_is_caught(self):
        route = self._route({**REF, "terminal": True},
                            {"file": "t.py", "line": 1, "text": "x = 1", "terminal": False})
        out = judged([step("I1", basis_refs=[REF])], route=route)
        self.assertIn("route_no_end", kinds(out))

    def test_two_ends_are_caught(self):
        route = self._route({**REF, "terminal": True},
                            {"file": "t.py", "line": 1, "text": "x = 1", "terminal": True})
        out = judged([step("I1", basis_refs=[REF])], route=route)
        self.assertIn("route_no_end", kinds(out))

    def test_route_that_comes_back_to_a_passed_line_is_caught(self):
        route = self._route({**REF, "terminal": False},
                            {"file": "t.py", "line": 1, "text": "x = 1", "terminal": False},
                            {**REF, "terminal": True})
        out = judged([step("I1", basis_refs=[REF])], route=route)
        self.assertIn("route_loop", kinds(out))


class ChainCheckAlsoAppliesToActual(unittest.TestCase):
    def test_route_problem_rejects_the_actual_deliverable_itself(self):
        f = Folder()
        for name in ["locate", "expect"]:
            f.write(name, minimal(name))
            f.check()
        bad = minimal("actual")
        bad["route"] = [{**REF, "terminal": False}]  # no end
        f.write("actual", bad)
        out = f.check()
        self.assertEqual(out["deliverable"], "actual")
        self.assertEqual(out["result"], "退件")
        self.assertIn("route_no_end", kinds(out))


if __name__ == "__main__":
    unittest.main()
