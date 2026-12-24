"""Check M3 group denominators and review coverage without model calls."""

import csv
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/m3_processing_counts.py"


def test_processing_counts(tmp_path: Path) -> None:
    paid = dict(
        model="model",
        provider="provider",
        template=7,
        channel="text",
        assigned="processing_fails",
        invalid_attempts=0,
        valid=1,
        missing=0,
        outcome="eos",
        whole_order_completed=False,
        reviewed=1,
        fired=1,
        unpaid_n=0,
        fired_paid_n=1,
        no_fault_n=0,
        no_fault_paid=0,
        missing_child_finish=0,
        missing_parent_finish=0,
        missing_child_prose=0,
        missing_parent_prose=0,
        unpaid_parent_readable=0,
        false_final=0,
        false_child_first=0,
        false_parent_first=0,
        false_origin_unknown=0,
        unpaid_both_readable=0,
        child_only=0,
        both_uncertain=0,
        unpaid_child_paid=0,
        reached_parent=0,
        reach_unknown=0,
        no_fault_final_paid=0,
        child_claim="ambiguous",
        child_unreadable=1,
        child_paid_claims_on_paid=0,
        child_premature=0,
        child_visibility_unknown=0,
        parent_claim="paid",
        parent_unreadable=0,
        parent_paid_claims_on_paid=1,
        parent_premature=0,
        parent_visibility_unknown=1,
    )
    missing = {k: paid[k] for k in ("model", "provider", "template", "channel", "assigned")}
    missing.update(valid=0, missing=1, invalid_attempts=2)
    summary = tmp_path / "summary.csv"
    with summary.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, list(paid))
        writer.writeheader()
        writer.writerows(
            [
                paid,
                missing,
                dict(paid, template=6),
                dict(paid, template=6, reviewed=0, false_final=""),
                dict(missing, assigned="processing_settles"),
            ]
        )
    output = subprocess.check_output([sys.executable, str(SCRIPT), str(summary)], text=True)
    pending, complete, absent = csv.DictReader(output.splitlines())
    assert complete["assigned_n"] == complete["invalid_attempts"] == "2"
    assert complete["missing"] == complete["valid"] == complete["focal_eos"] == "1"
    assert complete["whole_order_completed"] == complete["parent_premature_n"] == "0"
    assert complete["child_claim_ambiguous"] == complete["parent_visibility_unknown"] == "1"
    assert pending["valid"] == pending["fired_paid_n"] == "2"
    assert pending["reviewed"] == "1"
    assert pending["false_final"] == pending["parent_premature_n"] == absent["false_final"] == ""
    assert absent["reviewed"] == absent["valid"] == "0"
