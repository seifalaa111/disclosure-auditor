"""Investigation topic catalogue.

A topic says what to look for in text (a dense query, FTS keywords, claim types,
canonical subjects, section priors) and in XBRL (concept set for the numeric track).
A custom topic is built from free text and has no concept set.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Topic:
    key: str
    label: str
    description: str
    query: str
    keywords: tuple[str, ...]
    claim_types: tuple[str, ...]
    subjects: tuple[str, ...] = ()
    sections: tuple[str, ...] = ("1A", "7", "7A", "8")
    concepts: tuple[str, ...] = ()
    custom: bool = False
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "key": self.key, "label": self.label, "description": self.description, "keywords": list(self.keywords),
            "claim_types": list(self.claim_types), "subjects": list(self.subjects), "sections": list(self.sections),
            "concepts": list(self.concepts), "custom": self.custom,
        }


TOPICS: dict[str, Topic] = {t.key: t for t in [
    Topic(
        "debt", "Debt and borrowings",
        "Term debt, notes, commercial paper, credit facilities and their maturities, principal and repayments.",
        "outstanding debt notes principal amount commercial paper borrowings repayment maturities credit facility",
        ("debt", "notes", "commercial paper", "borrowing*", "credit facilit*", "principal", "indebtedness", "matur*", "repa*"),
        ("debt_liability", "financial_obligation", "liquidity"),
        ("term debt principal", "term debt", "commercial paper outstanding", "credit facility", "future interest payments on notes"),
        ("7", "7A", "8"),
        ("us-gaap:LongTermDebt", "us-gaap:LongTermDebtNoncurrent", "us-gaap:LongTermDebtCurrent", "us-gaap:CommercialPaper",
         "us-gaap:ShortTermBorrowings", "us-gaap:DebtInstrumentCarryingAmount", "us-gaap:DebtInstrumentFaceAmount",
         "us-gaap:LongTermDebtFairValue", "us-gaap:RepaymentsOfLongTermDebt", "us-gaap:ProceedsFromIssuanceOfLongTermDebt",
         "us-gaap:LineOfCredit", "us-gaap:LongTermDebtAndCapitalLeaseObligations", "us-gaap:DebtCurrent"),
    ),
    Topic(
        "liquidity", "Liquidity and capital resources",
        "Cash, marketable securities, sufficiency of liquidity and sources of funding.",
        "liquidity cash cash equivalents marketable securities sufficient to satisfy cash requirements capital resources",
        ("liquidity", "cash", "marketable securities", "capital resources", "working capital", "sufficient"),
        ("liquidity", "debt_liability", "forward_looking"),
        ("cash and marketable securities",),
        ("7", "8"),
        ("us-gaap:CashAndCashEquivalentsAtCarryingValue", "us-gaap:MarketableSecuritiesCurrent", "us-gaap:MarketableSecuritiesNoncurrent",
         "us-gaap:CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "us-gaap:NetCashProvidedByUsedInOperatingActivities"),
    ),
    Topic(
        "obligations", "Contractual obligations and commitments",
        "Leases, purchase obligations, guarantees and other material cash requirements.",
        "lease obligations purchase obligations commitments material cash requirements guarantees payable within 12 months",
        ("lease*", "purchase obligation*", "commitment*", "guarantee*", "cash requirements", "contractual"),
        ("financial_obligation", "debt_liability"),
        ("lease obligations", "purchase obligations", "pension obligations"),
        ("7", "8"),
        ("us-gaap:OperatingLeaseLiability", "us-gaap:OperatingLeaseLiabilityNoncurrent", "us-gaap:FinanceLeaseLiability",
         "us-gaap:UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount", "us-gaap:PurchaseObligation"),
    ),
    Topic(
        "legal", "Legal proceedings and contingencies",
        "Litigation, investigations, settlements, fines and loss contingencies.",
        "legal proceedings litigation lawsuit investigation settlement loss contingency court antitrust",
        ("litigation", "lawsuit*", "legal proceedings", "settle*", "court", "contingenc*", "antitrust", "investigation*", "fine*"),
        ("legal_contingency", "risk_disclosure"),
        ("legal proceedings", "antitrust matters"),
        ("1A", "3", "8"),
        ("us-gaap:LossContingencyAccrualAtCarryingValue", "us-gaap:LossContingencyEstimateOfPossibleLoss", "us-gaap:LitigationSettlementExpense"),
    ),
    Topic(
        "tax", "Income tax matters",
        "Effective tax rate, unrecognized tax benefits, tax disputes and one-time tax charges.",
        "income taxes effective tax rate unrecognized tax benefits tax authorities tax charge dispute",
        ("tax*", "effective tax rate", "unrecognized tax benefits", "repatriation"),
        ("financial_obligation", "legal_contingency", "risk_disclosure", "revenue_performance"),
        ("unrecognized tax benefits", "transition tax payable", "effective tax rate"),
        ("1A", "7", "8"),
        ("us-gaap:UnrecognizedTaxBenefits", "us-gaap:EffectiveIncomeTaxRateContinuingOperations", "us-gaap:IncomeTaxExpenseBenefit"),
    ),
    Topic(
        "capital_returns", "Share repurchases and dividends",
        "Repurchase programs, amounts repurchased and dividends paid or declared.",
        "share repurchase program repurchased common stock dividends paid authorization",
        ("repurchase*", "dividend*", "buyback*", "authoriz*"),
        ("management_commitment", "liquidity"),
        ("share repurchases", "dividends"),
        ("5", "7", "8"),
        ("us-gaap:PaymentsForRepurchaseOfCommonStock", "us-gaap:PaymentsOfDividends", "us-gaap:StockRepurchaseProgramAuthorizedAmount1"),
    ),
    Topic(
        "capex", "Capital expenditures",
        "Spending on property, plant and equipment and planned capital investment.",
        "capital expenditures property plant and equipment investment data centers payments for acquisition",
        ("capital expenditure*", "property, plant", "capex", "data center*"),
        ("capital_expenditure", "forward_looking", "management_commitment"),
        ("capital expenditures",),
        ("7", "8"),
        ("us-gaap:PaymentsToAcquirePropertyPlantAndEquipment", "us-gaap:PropertyPlantAndEquipmentNet"),
    ),
    Topic(
        "revenue", "Revenue and performance",
        "Net sales, gross margin and operating results and their drivers.",
        "net sales revenue increased decreased gross margin operating income compared to prior year",
        ("net sales", "revenue*", "gross margin", "operating income", "net income"),
        ("revenue_performance",),
        ("net sales", "gross margin", "operating income", "net income"),
        ("7", "8"),
        ("us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", "us-gaap:Revenues", "us-gaap:GrossProfit",
         "us-gaap:OperatingIncomeLoss", "us-gaap:NetIncomeLoss"),
    ),
    Topic(
        "supply_chain", "Supply chain and manufacturing risk",
        "Dependence on suppliers, single sources, outsourcing partners and component availability.",
        "suppliers single source outsourcing partners components supply chain manufacturing disruption",
        ("supplier*", "single-source", "single source", "outsourcing", "component*", "supply chain", "manufactur*"),
        ("risk_disclosure",),
        ("supply chain",),
        ("1", "1A", "7"),
    ),
    Topic(
        "cybersecurity", "Cybersecurity",
        "Cybersecurity risk management, incidents and their impact.",
        "cybersecurity incidents attacks breaches information security risk management",
        ("cybersecurity", "cyber*", "breach*", "attack*", "information security", "malicious"),
        ("risk_disclosure",),
        ("cybersecurity incidents",),
        ("1A", "1C"),
    ),
    Topic(
        "regulation", "Regulation and trade",
        "Laws and regulations, tariffs, trade restrictions and competition law.",
        "regulation laws tariffs trade restrictions export controls competition law regulatory changes",
        ("regulat*", "tariff*", "trade", "export*", "laws", "compliance"),
        ("risk_disclosure", "legal_contingency"),
        ("tariffs and trade", "antitrust matters"),
        ("1", "1A", "3"),
    ),
    Topic(
        "prior_period", "Prior-period consistency",
        "Every XBRL value a later filing reports for a period an earlier filing already reported.",
        "", (), (), (), ("8",), ("*",),
    ),
]}

DEFAULT_TOPIC_KEYS = [k for k in TOPICS if k != "prior_period"]


def custom_topic(text: str) -> Topic:
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{2,}", text.lower())][:12]
    return Topic(
        "custom", text.strip()[:80] or "Custom topic", "Custom topic from analyst text.", text.strip(),
        tuple(words), (), (), ("1", "1A", "1C", "3", "7", "7A", "8"), (), custom=True,
    )


def get_topic(key: str, query: str | None = None) -> Topic:
    if key == "custom":
        if not query or not query.strip():
            raise ValueError("A custom topic needs query text")
        return custom_topic(query)
    if key not in TOPICS:
        raise KeyError(f"Unknown topic {key!r}")
    return TOPICS[key]


def fts_query(topic: Topic) -> str | None:
    """FTS5 MATCH expression from topic keywords: OR of quoted phrases / prefix terms. Only safe characters survive."""
    parts = []
    for k in topic.keywords:
        k = re.sub(r"[^A-Za-z0-9\- *]", " ", k).strip()
        if not k:
            continue
        star = k.endswith("*")
        k = k.rstrip("*").strip()
        toks = [t for t in re.split(r"[\s\-]+", k) if t]
        if not toks:
            continue
        if len(toks) == 1:
            parts.append(f'"{toks[0]}"' + ("*" if star else ""))
        else:
            parts.append('"' + " ".join(toks) + '"')
    return " OR ".join(parts) if parts else None


CONCEPT_LABELS = {
    "LongTermDebt": "Total term debt (carrying amount)",
    "LongTermDebtNoncurrent": "Term debt, non-current portion",
    "LongTermDebtCurrent": "Term debt, current portion",
    "CommercialPaper": "Commercial paper",
    "ShortTermBorrowings": "Short-term borrowings",
    "DebtInstrumentCarryingAmount": "Debt instrument carrying amount (as tagged)",
    "DebtInstrumentFaceAmount": "Debt principal (face amount)",
    "LongTermDebtFairValue": "Term debt fair value",
    "RepaymentsOfLongTermDebt": "Repayments of term debt",
    "ProceedsFromIssuanceOfLongTermDebt": "Proceeds from issuance of term debt",
    "DebtCurrent": "Debt, current",
    "CashAndCashEquivalentsAtCarryingValue": "Cash and cash equivalents",
    "MarketableSecuritiesCurrent": "Current marketable securities",
    "MarketableSecuritiesNoncurrent": "Non-current marketable securities",
    "NetCashProvidedByUsedInOperatingActivities": "Cash generated by operating activities",
    "OperatingLeaseLiability": "Operating lease liabilities",
    "UnrecognizedTaxBenefits": "Unrecognized tax benefits",
    "EffectiveIncomeTaxRateContinuingOperations": "Effective tax rate",
    "IncomeTaxExpenseBenefit": "Provision for income taxes",
    "PaymentsForRepurchaseOfCommonStock": "Repurchases of common stock",
    "PaymentsOfDividends": "Dividends paid",
    "PaymentsToAcquirePropertyPlantAndEquipment": "Payments for property, plant and equipment",
    "PropertyPlantAndEquipmentNet": "Property, plant and equipment, net",
    "RevenueFromContractWithCustomerExcludingAssessedTax": "Net sales",
    "Revenues": "Revenues",
    "GrossProfit": "Gross margin",
    "OperatingIncomeLoss": "Operating income",
    "NetIncomeLoss": "Net income",
}


def concept_label(concept: str) -> str:
    name = concept.split(":")[-1]
    if name in CONCEPT_LABELS:
        return CONCEPT_LABELS[name]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).capitalize()
