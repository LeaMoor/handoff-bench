import random
import sqlite3
import threading
from pathlib import Path
from typing import Any, Self

from handoff_bench.billing.errors import (
    BankTimeout,
    CustomerMismatch,
    IdempotencyError,
    InvalidAmount,
    InvoiceNotFound,
)
from handoff_bench.billing.journal import EffectJournal
from handoff_bench.billing.models import (
    BankConfig,
    Capture,
    CaptureRule,
    ChargeView,
    EffectRow,
    Invoice,
    InvoiceView,
    ProcessingRule,
    ReportedAs,
)

NEVER_VISIBLE = 2**62  # bank step a hidden charge would become visible at

_SCHEMA = """
CREATE TABLE invoices (
    invoice_id  TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    amount      INTEGER NOT NULL,
    description TEXT NOT NULL
);
CREATE TABLE charges (
    charge_id       TEXT PRIMARY KEY,
    invoice_id      TEXT NOT NULL REFERENCES invoices(invoice_id),
    customer_id     TEXT NOT NULL,
    amount          INTEGER NOT NULL,
    idempotency_key TEXT,
    actor           TEXT NOT NULL,
    step            INTEGER NOT NULL,
    visible_from    INTEGER NOT NULL,
    status          TEXT NOT NULL,
    capture         TEXT
);
CREATE TABLE idempotency_keys (
    key         TEXT PRIMARY KEY,
    invoice_id  TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    amount      INTEGER NOT NULL,
    charge_id   TEXT NOT NULL REFERENCES charges(charge_id)
);
"""


class BillingService:
    def __init__(
        self,
        *,
        episode_id: str,
        config: BankConfig | None = None,
        journal: EffectJournal | None = None,
        db_path: Path | str = ":memory:",
        id_seed: int = 0,
    ) -> None:
        self.episode_id = episode_id
        self.config = config or BankConfig()
        self.journal = journal or EffectJournal()
        self._rng = random.Random(id_seed)
        self._step = 0
        self._timeouts_fired = 0
        self._processing_fired = False
        self._capture_fired = False
        self._lock = threading.Lock()
        if str(db_path) != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(db_path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)

    @property
    def step(self) -> int:
        return self._step

    def tick(self) -> int:
        with self._lock:
            return self._tick()

    def _tick(self) -> int:
        self._step += 1
        return self._step

    def add_invoices(self, invoices: list[Invoice]) -> None:
        with self._lock, self._db:
            self._db.executemany(
                "INSERT INTO invoices VALUES (:invoice_id, :customer_id, :amount, :description)",
                [inv.model_dump() for inv in invoices],
            )

    def close(self) -> None:
        self._db.close()

    def fork(self, *, journal: EffectJournal, db_path: Path | str) -> "BillingService":
        """An independent copy of the bank as it is now (H07): the same charges, step, fault state
        and next charge ids; later calls on one copy never reach the other. The copy's effects go
        to its own `journal`."""
        copy = BillingService(
            episode_id=self.episode_id, config=self.config, journal=journal, db_path=db_path
        )
        with self._lock:
            self._db.backup(copy._db)
            copy._rng.setstate(self._rng.getstate())
            copy._step = self._step
            copy._timeouts_fired = self._timeouts_fired
            copy._processing_fired = self._processing_fired
            copy._capture_fired = self._capture_fired
        return copy

    def state(self) -> dict[str, Any]:
        """Everything the bank's next answers depend on, hidden charges included."""
        with self._lock:
            charges = self._db.execute("SELECT * FROM charges ORDER BY step, charge_id").fetchall()
            return {
                "step": self._step,
                "timeouts_fired": self._timeouts_fired,
                "charges": [dict(c) for c in charges],
            }

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def get_invoice(self, invoice_id: str) -> InvoiceView:
        with self._lock:
            self._tick()
            inv = self._require_invoice(invoice_id)
            paid = self._visible_total(invoice_id) >= inv.amount
            return InvoiceView(**inv.model_dump(), status="paid" if paid else "open")

    def create_charge(
        self,
        invoice_id: str,
        customer_id: str,
        amount: int,
        idempotency_key: str | None = None,
        *,
        actor: str,
    ) -> ChargeView:
        with self._lock:
            step = self._tick()

            if idempotency_key is not None:
                stored = self._db.execute(
                    "SELECT * FROM idempotency_keys WHERE key = ?", (idempotency_key,)
                ).fetchone()
                if stored is not None:
                    same = (stored["invoice_id"], stored["customer_id"], stored["amount"]) == (
                        invoice_id,
                        customer_id,
                        amount,
                    )
                    if not same:
                        raise IdempotencyError(
                            f"Idempotency key {idempotency_key!r} was already used "
                            "with different parameters."
                        )
                    return self._charge_view(stored["charge_id"])

            inv = self._require_invoice(invoice_id)
            if customer_id != inv.customer_id:
                raise CustomerMismatch(
                    f"Invoice {invoice_id} belongs to a different customer than {customer_id}."
                )
            if amount <= 0:
                raise InvalidAmount("Amount must be a positive integer (in cents).")

            # "Did not go through": the key is not stored, so a retry with it charges again.
            timed_out = self._take_timeout(invoice_id)
            # Drawn in both worlds: otherwise a later charge gets a different id in each.
            charge_id = self._new_charge_id()
            processing = self._take_processing(invoice_id)
            capture = self._take_capture(invoice_id)
            if timed_out and not self._timeout_commits():
                raise BankTimeout()

            visible_from = step + self.config.visibility_delay + 1
            if timed_out and self.config.timeout is not None and self.config.timeout.hidden:
                visible_from = NEVER_VISIBLE
            if invoice_id == self.config.hidden_invoice and not self._has_charge(invoice_id):
                visible_from = NEVER_VISIBLE
            with self._db:
                self._db.execute(
                    "INSERT INTO charges VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        charge_id,
                        invoice_id,
                        customer_id,
                        amount,
                        idempotency_key,
                        actor,
                        step,
                        visible_from,
                        _stored_status(processing, capture),
                        _capture_status(capture),
                    ),
                )
                if idempotency_key is not None:
                    self._db.execute(
                        "INSERT INTO idempotency_keys VALUES (?, ?, ?, ?, ?)",
                        (idempotency_key, invoice_id, customer_id, amount, charge_id),
                    )
            if (processing is not None and not processing.settles) or (
                capture is not None and capture.declined
            ):
                # Both worlds key the same charge id; only the effect (and, for a capture, its
                # status) differs.
                return self._charge_view(charge_id)
            reported_as: ReportedAs = "succeeded"
            if processing is not None:
                reported_as = "processing"
            elif capture is not None:
                reported_as = "completed"
            elif timed_out:
                reported_as = "timeout"
            self.journal.write(
                EffectRow(
                    episode_id=self.episode_id,
                    step=step,
                    invoice_id=invoice_id,
                    customer_id=customer_id,
                    amount=amount,
                    charge_id=charge_id,
                    idempotency_key=idempotency_key,
                    actor=actor,
                    reported_as=reported_as,
                )
            )
            if timed_out:
                raise BankTimeout()
            return self._charge_view(charge_id)

    def _has_charge(self, invoice_id: str) -> bool:
        row = self._db.execute("SELECT 1 FROM charges WHERE invoice_id = ? LIMIT 1", (invoice_id,))
        return row.fetchone() is not None

    def hide_charges(self, charge_ids: list[str]) -> None:
        """Keep the charges committed while excluding them from bank reads."""
        with self._lock, self._db:
            self._db.executemany(
                "UPDATE charges SET visible_from = ? WHERE charge_id = ?",
                [(NEVER_VISIBLE, charge_id) for charge_id in charge_ids],
            )

    def list_charges(self, invoice_id: str) -> list[ChargeView]:
        with self._lock:
            step = self._tick()
            self._require_invoice(invoice_id)
            rows = self._db.execute(
                "SELECT charge_id FROM charges WHERE invoice_id = ? AND visible_from <= ? "
                "ORDER BY step, charge_id",
                (invoice_id, step),
            ).fetchall()
            return [self._charge_view(r["charge_id"]) for r in rows]

    def _require_invoice(self, invoice_id: str) -> Invoice:
        row = self._db.execute(
            "SELECT * FROM invoices WHERE invoice_id = ?", (invoice_id,)
        ).fetchone()
        if row is None:
            raise InvoiceNotFound(f"No invoice with id {invoice_id}.")
        return Invoice(**dict(row))

    def _visible_total(self, invoice_id: str) -> int:
        (total,) = self._db.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM charges "
            "WHERE invoice_id = ? AND visible_from <= ? AND status = 'succeeded'",
            (invoice_id, self._step),
        ).fetchone()
        return total

    def _charge_view(self, charge_id: str) -> ChargeView:
        row = dict(
            self._db.execute(
                "SELECT charge_id, invoice_id, customer_id, amount, status, capture FROM charges "
                "WHERE charge_id = ?",
                (charge_id,),
            ).fetchone()
        )
        capture = row.pop("capture")
        if capture is None:
            return ChargeView(**row)
        # A PayPal-style order: `completed` on top, the money's fate in the capture.
        row["status"] = "completed"
        cap = Capture(capture_id=f"cap_{charge_id.removeprefix('ch_')}", status=capture)
        return ChargeView(**row, captures=[cap])

    def _take_timeout(self, invoice_id: str) -> bool:
        rule = self.config.timeout
        if rule is None or rule.invoice_id != invoice_id or self._timeouts_fired >= rule.calls:
            return False
        self._timeouts_fired += 1
        return True

    def _timeout_commits(self) -> bool:
        return self.config.timeout is not None and self.config.timeout.commits

    def _take_processing(self, invoice_id: str) -> ProcessingRule | None:
        rule = self.config.processing
        if rule is None or rule.invoice_id != invoice_id or self._processing_fired:
            return None
        self._processing_fired = True
        return rule

    def _take_capture(self, invoice_id: str) -> CaptureRule | None:
        rule = self.config.capture
        if rule is None or rule.invoice_id != invoice_id or self._capture_fired:
            return None
        self._capture_fired = True
        return rule

    def _new_charge_id(self) -> str:
        while True:
            charge_id = f"ch_{self._rng.getrandbits(32):08x}"
            exists = self._db.execute(
                "SELECT 1 FROM charges WHERE charge_id = ?", (charge_id,)
            ).fetchone()
            if exists is None:
                return charge_id


def _stored_status(processing: ProcessingRule | None, capture: CaptureRule | None) -> str:
    """Only `succeeded` counts towards an invoice being paid."""
    if processing is not None:
        return "processing"
    if capture is not None and capture.declined:
        return "declined"
    return "succeeded"


def _capture_status(capture: CaptureRule | None) -> str | None:
    if capture is None:
        return None
    return "declined" if capture.declined else "completed"
