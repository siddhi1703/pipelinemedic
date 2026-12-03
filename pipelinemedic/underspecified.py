"""Under-specified contract suite: faults the source contract does NOT document.

In the pilot and held-out suites every fault is documented (the contract lists
the alias or the new date format), so the documented-rule baseline already
solves them. Here the contract is silent or stale:

* a column is renamed and no alias is documented;
* dates change format but the contract still claims ISO;
* several of these at once, plus an exact replay.

Each family states what a careful operator should do with the evidence that
exists. ``repair`` means the data alone determines the fix (types tell the
columns apart, exactly one date reading fits every value). ``review`` means the
evidence cannot decide it: two renamed numeric columns are interchangeable by
type, so only their names suggest the mapping, and a verifier must not confirm
a guess from names; dates in two formats at once cannot be read with one rule.

Gold is computed only from the clean base (see ``evaluate.py``) and is never
passed to a controller, the agent or the verifier.
"""
import copy
from datetime import datetime

from .data import DATE_COLUMNS, ISO

PAYMENT_VALUE_ALIASES = ["amount_brl", "valor_pago", "txn_amount", "paid_value_brl"]
ITEM_PAIR_ALIASES = [("unit_price_brl", "shipping_fee_brl"), ("preco", "frete"),
                     ("item_amount", "freight_amount"), ("list_price", "carrier_fee")]
TYPED_ALIASES = [("pay_method", "num_installments"), ("forma_pagamento", "parcelas"),
                 ("tender_type", "installment_count"), ("instrument", "n_parcels")]
MIXED_COLUMNS = ["order_delivered_customer_date", "order_purchase_timestamp",
                 "order_approved_at", "order_estimated_delivery_date"]
STALE_FORMATS = ["%d/%m/%Y %H:%M:%S", "%m-%d-%Y %H:%M:%S", "%d.%m.%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S"]

# family -> expected handling given only the evidence a pipeline can see
FAMILIES = {
    "undoc_rename_payments": "repair",
    "stale_date_orders": "repair",
    "undoc_rename_typed": "repair",
    "undoc_combined": "repair",
    "undoc_rename_item_pair": "review",
    "stale_date_mixed": "review",
}


def _rename(rows, old, new):
    for row in rows:
        row[new] = row.pop(old)


def _reformat(rows, columns, fmt, only=None):
    for row in rows:
        for c in columns:
            if row.get(c) and (only is None or only(row[c])):
                row[c] = datetime.strptime(row[c], ISO).strftime(fmt)


def inject_underspecified(base, kind, variant=0):
    """Return a deep-copied bundle whose fault the contract does not describe."""
    if kind not in FAMILIES:
        raise ValueError(f"Unknown under-specified family: {kind}")
    b = copy.deepcopy(base)

    def rows(table):
        return next(x for x in b["batches"] if x["table"] == table)["rows"]

    if kind in {"undoc_rename_payments", "undoc_combined"}:
        _rename(rows("payments"), "payment_value", PAYMENT_VALUE_ALIASES[variant % 4])
    if kind == "stale_date_orders":
        _reformat(rows("orders"), DATE_COLUMNS["orders"], STALE_FORMATS[variant % 4])
    if kind == "undoc_rename_typed":
        method, count = TYPED_ALIASES[variant % 4]
        _rename(rows("payments"), "payment_type", method)
        _rename(rows("payments"), "payment_installments", count)
    if kind == "undoc_rename_item_pair":
        price, freight = ITEM_PAIR_ALIASES[variant % 4]
        _rename(rows("items"), "price", price)
        _rename(rows("items"), "freight_value", freight)
    if kind == "undoc_combined":
        _reformat(rows("items"), ["shipping_limit_date"], STALE_FORMATS[(variant + 1) % 4])
        payments = next(x for x in b["batches"] if x["table"] == "payments")
        b["batches"].append(copy.deepcopy(payments))
    if kind == "stale_date_mixed":
        # Only values whose day is <= 12 are rewritten day-first, so the column
        # holds two formats and no single documented rule reads it.
        col = MIXED_COLUMNS[variant % 4]
        _reformat(rows("orders"), [col], "%d/%m/%Y %H:%M:%S",
                  only=lambda v: datetime.strptime(v, ISO).day <= 12)
    # The contract is deliberately left untouched: no aliases, formats still ISO.
    return b


def underspecified_suite():
    """24 scenarios: four variants of each of six under-specified families."""
    return [(f"{k}-{i + 1:02d}", k, i) for k in FAMILIES for i in range(4)]
