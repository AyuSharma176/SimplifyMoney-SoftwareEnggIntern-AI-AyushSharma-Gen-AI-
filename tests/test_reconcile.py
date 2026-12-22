import json
from pathlib import Path
from unittest import TestCase
from gold.reconcile import reconcile


class Reconciliation(TestCase):
    def test_find_all(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "provider.jsonl"
        results = reconcile(map(json.loads, path.read_text().splitlines()))
        self.assertEqual([r["type"] for r in results],
                         ["duplicate_event", "double_charge", "missing_confirmation"])
        self.assertEqual(results[-1]["charge_id"], "d3")

    def test_not_order_sensitive(self):
        debit = dict(event_id="d", user_id="a", order_id="o", charge_id="c", type="debit")
        confirm = dict(debit, event_id="ack", type="confirmation")
        self.assertEqual(reconcile([confirm, debit]), [])
        self.assertEqual(len(reconcile([confirm, dict(debit, user_id="b")])), 2)
        self.assertEqual(reconcile([confirm, debit, dict(debit, event_id="new")])[0]["type"],
                         "duplicate_debit")

    def test_conflicting_charge_and_event(self):
        debit = dict(event_id="d", user_id="a", order_id="o", charge_id="c", type="debit")
        findings = reconcile([debit, dict(debit, order_id="another"),
                              dict(debit, event_id="ack", order_id="another", type="confirmation")])
        self.assertEqual({r["type"] for r in findings},
                         {"conflicting_event", "missing_confirmation", "conflicting_charge"})
        self.assertEqual(findings[-1]["order_ids"], ["another", "o"])
