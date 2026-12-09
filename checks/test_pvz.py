import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Python"))
import pvz


class TestPickupPoint(unittest.TestCase):
    def setUp(self):
        self.state = pvz.create_state(("A-01", "A-02", "A-03"))
        self.t_receipt = datetime(2026, 11, 24, 10, 0, 0)
        self.t_place = datetime(2026, 11, 24, 10, 10, 0)
        self.deadline = datetime(2026, 11, 24, 12, 0, 0)

    def test_tc01_rejected_receipt_cannot_be_placed(self):
        status = pvz.register_receipt(self.state, "PVZ-1004", self.t_receipt, "Повреждена упаковка")
        self.assertEqual(status, pvz.REJECTED)
        self.assertEqual(self.state["operations"][-1]["note"], "Повреждена упаковка")
        with self.assertRaises(ValueError):
            pvz.place_in_cell(self.state, "PVZ-1004", "A-01", "0104", self.deadline, self.t_place)

    def test_tc02_duplicate_pickup_code_rejected(self):
        pvz.register_receipt(self.state, "PVZ-1001", self.t_receipt)
        pvz.register_receipt(self.state, "PVZ-1002", self.t_receipt)
        pvz.place_in_cell(self.state, "PVZ-1001", "A-01", "0101", self.deadline, self.t_place)
        with self.assertRaises(ValueError):
            pvz.place_in_cell(self.state, "PVZ-1002", "A-02", "0101", self.deadline, self.t_place)

    def test_tc03_leading_zero_in_code_is_significant(self):
        pvz.register_receipt(self.state, "PVZ-1001", self.t_receipt)
        pvz.place_in_cell(self.state, "PVZ-1001", "A-01", "0101", self.deadline, self.t_place)
        with self.assertRaises(ValueError):
            pvz.find_for_issue(self.state, "101", datetime(2026, 11, 24, 11, 0, 0))

    def test_tc04_issue_and_reject_repeat_handover(self):
        pvz.register_receipt(self.state, "PVZ-1001", self.t_receipt)
        pvz.place_in_cell(self.state, "PVZ-1001", "A-01", "0101", self.deadline, self.t_place)
        t_issue = datetime(2026, 11, 24, 11, 30, 0)
        pvz.confirm_issue(self.state, "PVZ-1001", "0101", t_issue)
        self.assertEqual(self.state["shipments"]["PVZ-1001"]["status"], pvz.ISSUED)
        self.assertIsNone(self.state["shipments"]["PVZ-1001"]["cell"])
        with self.assertRaises(ValueError):
            pvz.confirm_issue(self.state, "PVZ-1001", "0101", t_issue)

    def test_tc05_deadline_expired_between_lookup_and_confirm(self):
        pvz.register_receipt(self.state, "PVZ-1002", self.t_receipt)
        pvz.place_in_cell(self.state, "PVZ-1002", "A-01", "0102", self.deadline, self.t_place)
        found = pvz.find_for_issue(self.state, "0102", datetime(2026, 11, 24, 11, 59, 59))
        self.assertEqual(found["cell"], "A-01")
        with self.assertRaises(ValueError):
            pvz.confirm_issue(self.state, "PVZ-1002", "0102", self.deadline)
        expired = pvz.list_expired_shipments(self.state, self.deadline)
        self.assertEqual([s["number"] for s in expired], ["PVZ-1002"])

    def test_tc06_two_step_return_preserves_then_clears_cell(self):
        pvz.register_receipt(self.state, "PVZ-1002", self.t_receipt)
        pvz.place_in_cell(self.state, "PVZ-1002", "A-01", "0102", self.deadline, self.t_place)
        pvz.prepare_return(self.state, "PVZ-1002", self.deadline)
        self.assertEqual(self.state["shipments"]["PVZ-1002"]["status"], pvz.RETURN_PENDING)
        self.assertEqual(self.state["shipments"]["PVZ-1002"]["cell"], "A-01")
        pvz.confirm_return(self.state, "PVZ-1002", datetime(2026, 11, 24, 12, 5, 0))
        self.assertEqual(self.state["shipments"]["PVZ-1002"]["status"], pvz.RETURNED)
        self.assertIsNone(self.state["shipments"]["PVZ-1002"]["cell"])


if __name__ == "__main__":
    unittest.main(verbosity=2)