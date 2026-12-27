"""
Deterministic Indian CFO Cashflow Module — Income-tax Act, 2025 Section 393(1) + 18% GST.

Statutory Rules (Effective April 1, 2026; FY 2026-27):
  - Professional fees (Sec. 393(1)): 10% TDS once aggregate > INR 50,000/FY.
  - Contractor work (Sec. 393(1)): 1% (Individual/HUF) or 2% (Company/Firm)
    once single payment > INR 30,000 or aggregate > INR 1,00,000/FY.
  - Business/profession benefit or perquisite / barter (Sec. 393(1)): 10% once > INR 20,000/FY.
  - GST exclusion: TDS applies strictly to the base taxable fee excluding 18% GST.
  - Always badged: 'Illustrative Tax Estimate — Confirm with CA'.
"""

from __future__ import annotations

from typing import Any, Literal

TdsCategory = Literal[
    "professional_10pct",
    "contractor_ind_1pct",
    "contractor_corp_2pct",
    "barter_perquisite_10pct",
]

GST_RATE = 0.18
TAX_DISCLAIMER = (
    "Illustrative Tax Estimate (Income-tax Act, 2025 Sec. 393(1) & 18% GST) — Confirm with CA."
)


def compute_creator_payout_tax(
    base_fee_inr: int,
    tds_category: TdsCategory = "professional_10pct",
    gst_registered: bool = True,
) -> dict[str, Any]:
    """Computes GST, Section 393(1) TDS strictly on base_fee_inr (never on GST), and net bank transfer."""
    base = max(0, int(base_fee_inr))
    gst_inr = round(base * GST_RATE) if gst_registered else 0
    gross_invoice_inr = base + gst_inr

    if tds_category == "professional_10pct":
        rate = 0.10 if base > 50_000 else 0.0
        clause = "Sec. 393(1) — Professional Fees (10% above INR 50,000)"
    elif tds_category == "contractor_ind_1pct":
        rate = 0.01 if base > 30_000 else 0.0
        clause = "Sec. 393(1) — Contractor Individual/HUF (1% above INR 30,000)"
    elif tds_category == "contractor_corp_2pct":
        rate = 0.02 if base > 30_000 else 0.0
        clause = "Sec. 393(1) — Contractor Company/Firm (2% above INR 30,000)"
    elif tds_category == "barter_perquisite_10pct":
        rate = 0.10 if base > 20_000 else 0.0
        clause = "Sec. 393(1) — Business Benefit/Perquisite (10% above INR 20,000)"
    else:
        raise ValueError(f"Unsupported tds_category: {tds_category}")

    tds_inr = round(base * rate)
    net_bank_payout_inr = gross_invoice_inr - tds_inr

    return {
        "base_fee_inr": base,
        "gst_18_inr": gst_inr,
        "gross_invoice_inr": gross_invoice_inr,
        "tds_rate_pct": round(rate * 100.0, 2),
        "tds_deducted_inr": tds_inr,
        "net_bank_payout_inr": net_bank_payout_inr,
        "statutory_clause": clause,
        "provenance": "statutory_estimate",
    }


def compute_portfolio_cfo_cashflow(
    allocations: list[dict[str, Any]],
    tds_category: TdsCategory = "professional_10pct",
    gst_registered: bool = True,
    contingency_pct: float = 0.10,
) -> dict[str, Any]:
    """Aggregates portfolio CFO cashflow ledger including optional 10% agency contingency reserve."""
    line_items: list[dict[str, Any]] = []
    total_base = 0
    total_gst = 0
    total_tds = 0
    total_net_bank = 0

    for row in allocations:
        fee = int(row["total_fee_inr"])
        calc = compute_creator_payout_tax(
            fee, tds_category=tds_category, gst_registered=gst_registered
        )
        calc["creator_alias_id"] = row["creator_alias_id"]
        line_items.append(calc)
        total_base += calc["base_fee_inr"]
        total_gst += calc["gst_18_inr"]
        total_tds += calc["tds_deducted_inr"]
        total_net_bank += calc["net_bank_payout_inr"]

    contingency_inr = round(total_base * max(0.0, contingency_pct))
    total_cash_outflow_with_tds_and_reserve = total_net_bank + total_tds + contingency_inr

    return {
        "fiscal_year": "FY 2026-27",
        "tds_category": tds_category,
        "gst_registered": gst_registered,
        "total_base_creator_fees_inr": total_base,
        "total_gst_18_inr": total_gst,
        "total_gross_invoices_inr": total_base + total_gst,
        "total_tds_payable_govt_inr": total_tds,
        "total_net_creator_bank_transfer_inr": total_net_bank,
        "contingency_reserve_pct": round(contingency_pct * 100.0, 1),
        "contingency_reserve_inr": contingency_inr,
        "total_cfo_cashflow_requirement_inr": total_cash_outflow_with_tds_and_reserve,
        "disclaimer": TAX_DISCLAIMER,
        "provenance": "statutory_estimate",
        "line_items": line_items,
    }
