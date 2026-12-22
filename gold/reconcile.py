"""Audit newline-delimited provider events. Report anomalies without posting fixes."""
import argparse
import json
from collections import defaultdict
from pathlib import Path


def reconcile(events):
    findings, seen, operations = [], {}, defaultdict(lambda: defaultdict(set))
    charge_orders = defaultdict(set)
    for number, item in enumerate(events, 1):
        fields = ("event_id", "user_id", "order_id", "charge_id", "type")
        if (not isinstance(item, dict) or not all(isinstance(item.get(f), str) and item[f] for f in fields)
                or item["type"] not in {"debit", "confirmation"}):
            raise ValueError(f"Invalid provider event on line {number}")
        eid, user, order, charge, kind = (item[k] for k in fields)
        if eid in seen:
            findings.append(dict(type="duplicate_event" if item == seen[eid] else "conflicting_event",
                                 event_id=eid, line=number))
            if item == seen[eid]:
                continue
        else:
            seen[eid] = item
        charges = operations[user, order][kind]
        if charge in charges:
            findings.append(dict(type="duplicate_"+kind, user_id=user, order_id=order, charge_id=charge, line=number))
        charges.add(charge)
        charge_orders[user, charge].add(order)

    for (user, order), records in sorted(operations.items()):
        debit, confirmed = records["debit"], records["confirmation"]
        if len(debit) > 1:
            findings.append(dict(type="double_charge", user_id=user, order_id=order, charge_ids=sorted(debit)))
        for missing in sorted(debit - confirmed):
            findings.append(dict(type="missing_confirmation", user_id=user, order_id=order, charge_id=missing))
        for extra in sorted(confirmed - debit):
            findings.append(dict(type="orphan_confirmation", user_id=user, order_id=order, charge_id=extra))
    for (user, charge), orders in sorted(charge_orders.items()):
        if len(orders) > 1:
            findings.append(dict(type="conflicting_charge", user_id=user, charge_id=charge, order_ids=sorted(orders)))
    return findings


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path)
    with cli.parse_args().path.open(encoding="utf-8") as f:
        print(json.dumps(reconcile(json.loads(line) for line in f), indent=2))
