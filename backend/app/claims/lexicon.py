"""Deterministic lexicons for claim typing, modality, scope, measurement basis and subjects."""
from __future__ import annotations

import re

CLAIM_TYPES = [
    "risk_disclosure",
    "financial_obligation",
    "debt_liability",
    "liquidity",
    "revenue_performance",
    "capital_expenditure",
    "legal_contingency",
    "management_commitment",
    "forward_looking",
]

CLAIM_TYPE_LABELS = {
    "risk_disclosure": "Risk disclosure",
    "financial_obligation": "Financial obligation",
    "debt_liability": "Debt and liabilities",
    "liquidity": "Liquidity",
    "revenue_performance": "Revenue and performance",
    "capital_expenditure": "Capital expenditure",
    "legal_contingency": "Legal contingency",
    "management_commitment": "Management commitment",
    "forward_looking": "Forward-looking statement",
}

TYPE_PATTERNS: dict[str, list[tuple[str, float]]] = {
    "risk_disclosure": [
        (r"\badversely affect", 2.0), (r"\bmaterial(ly)? adverse", 2.0), (r"\brisks?\b", 1.0), (r"\buncertaint", 1.0),
        (r"\bcould (harm|reduce|result|cause|negatively)", 1.5), (r"\bexpos(ed|ure)\b", 1.0), (r"\bvolatil", 1.0),
        (r"\bdisrupt", 1.0), (r"\bno assurance\b", 1.5), (r"\b(experienced|suffered|incurred|identified)\b.{0,80}\b(incidents?|breach(es)?|attacks?|outages?|disruptions?|losses|weakness(es)?)\b", 1.5), (r"\bdepend(s|ent)? (on|upon)\b", 1.0), (r"\bvulnerab", 1.0), (r"\bcyber", 1.0),
    ],
    "financial_obligation": [
        (r"\bobligations?\b", 1.5), (r"\bcommitments?\b", 1.5), (r"\bpurchase obligation", 2.0), (r"\bleases?\b", 1.0),
        (r"\bcontractual\b", 1.5), (r"\bguarantee", 1.5), (r"\bpayable\b", 1.0), (r"\bminimum (lease )?payments", 1.5),
        (r"\bpension", 1.0), (r"\bmaterial cash requirements", 2.0), (r"\boff-balance[ -]sheet arrangements?", 2.0),
        (r"\bvariable interest entit", 1.5),
    ],
    "debt_liability": [
        (r"\bdebt\b", 2.0), (r"(?<!accompanying )\bnotes\b(?! to\b)", 1.0), (r"\bborrowing", 1.5), (r"\bcredit (facility|agreement|line)", 2.0),
        (r"\bcommercial paper\b", 2.0), (r"\bloans?\b", 1.0), (r"\bbonds?\b", 1.0), (r"\bindebtedness\b", 2.0),
        (r"\bprincipal amount", 1.5), (r"\bmaturit", 1.0), (r"\binterest expense", 1.5), (r"\bliabilit", 1.0),
        (r"\bsenior (unsecured )?notes", 2.0), (r"\brevolving", 1.5), (r"\bcovenant", 1.5),
        (r"\bletters? of credit\b", 1.5), (r"\bterm loans?\b", 1.0), (r"\bmatur(e|es|ed)\b", 1.0),
    ],
    "liquidity": [
        (r"\bliquidity\b", 2.0), (r"\bcash,?(?: and)? cash equivalents", 1.5), (r"\b(operating|free) cash flows?\b", 1.5), (r"\bmarketable securities", 1.0),
        (r"\bcapital resources", 1.5), (r"\bworking capital", 1.5), (r"\bsufficient to (satisfy|fund|meet)", 2.0),
        (r"\bcash (generated|provided|used) (by|in)", 1.5), (r"\bunrestricted cash", 1.5),
    ],
    "revenue_performance": [
        (r"\bnet sales\b", 2.0), (r"\brevenues?\b", 2.0), (r"\bgross margin", 2.0), (r"\boperating income", 1.5),
        (r"\bnet income", 1.5), (r"\bearnings per share", 1.5), (r"\boperating (loss|margin)", 1.5),
        (r"\bgoodwill\b", 1.5), (r"\bimpairment (charges?|loss(es)?)\b", 1.5),
        (r"\b(increased|decreased|grew|declined) .{0,40}\b(compared|year-over-year|from)\b", 1.0),
    ],
    "capital_expenditure": [
        (r"\bcapital expenditure", 2.5), (r"\bproperty,? plant and equipment", 1.5), (r"\bpayments for acquisition of property", 2.0),
        (r"\bcapex\b", 2.5), (r"\bdata cent(er|re)s?\b.{0,40}\binvest", 1.0), (r"\bcapital (investments|spending)", 2.0),
    ],
    "legal_contingency": [
        (r"\blitigation", 2.0), (r"\blawsuits?\b", 2.0), (r"\blegal proceedings", 2.0), (r"\bcomplaint\b", 1.5),
        (r"\bsettle(d|ment)", 1.5), (r"\bcourt\b", 1.5), (r"\bcontingenc", 1.5), (r"\bfines?\b", 1.0),
        (r"\binvestigation", 1.0), (r"\bclass action", 2.0), (r"\bappeal", 1.0), (r"\bantitrust", 1.5),
        (r"\bloss contingenc", 2.0), (r"\bjudgment", 1.0), (r"\bpenalt", 1.0),
    ],
    "management_commitment": [
        (r"\b(we|the company) (will|intends? to|plans? to|is committed to|expects? to)\b", 1.5), (r"\bcommitted to\b", 2.0),
        (r"\brepurchase program", 2.0), (r"\bauthoriz(ed|ation)\b.{0,60}\brepurchase", 2.0), (r"\bdividends?\b", 1.0),
        (r"\b(repurchased|repurchases? of|bought back|buybacks?)\b.{0,60}\b(shares|common stock|stock)\b", 2.0),
        (r"\bshare repurchases?\b", 2.0), (r"\b(paid|pay|declared|declare)\b.{0,40}\bdividends?\b", 1.5),
        (r"\btarget(s|ed)?\b", 1.0), (r"\bgoal\b", 1.0),
    ],
    "forward_looking": [
        (r"\b(expects?|anticipates?|forecasts?|projects?|outlook)\b", 1.5), (r"\bwill (be|continue|have|result)\b", 1.0),
        (r"\bnext (12|twelve) months\b", 1.0), (r"\bin the future\b", 1.0), (r"\bfuture\b", 0.5),
    ],
}
COMPILED_TYPES = {t: [(re.compile(p, re.I), w) for p, w in pats] for t, pats in TYPE_PATTERNS.items()}

SECTION_PRIOR = {
    "1A": {"risk_disclosure": 2.5},
    "3": {"legal_contingency": 2.0},
    "7": {"liquidity": 0.5, "revenue_performance": 0.5},
    "7A": {"risk_disclosure": 0.5, "debt_liability": 0.5},
}

# Modality, in precedence order.
_MONTH_MAY = re.compile(r"\bMay(?=\s+\d)|(?<=[ (])May(?=,?\s+(?:19|20)\d\d)|\b((?i:in|on|of|since|until|through|from|by|during|early|mid|late|and|or|to|between|before|after|due|until))(\s+)May\b")


def mask_month_may(text: str) -> str:
    """The month May is not the modal "may": "On May 18, 2024, the Company paid" is a fact. Capitalised May before a
    day or year, or after a date preposition, becomes a neutral word before modal patterns are applied."""
    return _MONTH_MAY.sub(lambda m: (m.group(1) + m.group(2) + "Month") if m.group(1) else "Month", text)


CONDITIONAL_RE = re.compile(r"\b(if|could|can|may|might|would|in the event|unless|should (the|we|it|there))\b", re.I)
EXPECTATION_RE = re.compile(r"\b(expects?|expected to|anticipates?|anticipated to|believes? (?:that )?(?:it|the company|we) will)\b", re.I)
FORWARD_RE = re.compile(r"\b(plans? to|intends? to|will|projects?|projected|targets?|outlook|forecasts?|going forward)\b", re.I)
ESTIMATE_RE = re.compile(r"\b(estimates?|estimated|is expected to be approximately|range of)\b", re.I)
OPINION_RE = re.compile(r"\b(believes?|considers?|is of the view|in (our|management's) (view|opinion)|thinks?)\b", re.I)
SPANNING_RE = re.compile(r"\b(never|has not ever|have not ever|to date|historically|since (its|our) inception|at no time|has not experienced any|have not experienced any|has not been subject|have not been subject)\b", re.I)
NEGATION_RE = re.compile(r"\b(no|not|none|never|neither|nor|without|cannot|did not|does not|do not|has not|have not|was not|were not|is not|are not)\b", re.I)

BOILERPLATE_RES = [
    re.compile(r"forward-looking statements .{0,80}(within the meaning|involve risks and uncertainties)", re.I),
    re.compile(r"incorporated (herein )?by reference", re.I),
    re.compile(r"^(see|refer to) (note|part|item)\b", re.I),
    re.compile(r"^the information (required|set forth) (by|in|under) this item", re.I),
    re.compile(r"^(none|not applicable)\.?$", re.I),
    re.compile(r"should be read in conjunction with", re.I),
]

OBLIGATION_VERB_RE = re.compile(
    r"\b(owed|owes|repaid|issued|borrowed|redeemed|retired|guarantee[sd]?|committed|recorded|recognized|"
    r"accrued|paid|settled|agreed|entered into)\b",
    re.I,
)

# Scope vocabulary.
INSTRUMENT_PATTERNS = [
    (r"\bfixed-rate notes\b", "fixed-rate notes"), (r"\bfloating-rate notes\b", "floating-rate notes"),
    (r"\bsenior (unsecured )?notes\b", "senior notes"), (r"\bconvertible (senior )?notes\b", "convertible notes"),
    (r"\bterm debt\b", "term debt"), (r"\bterm loans?\b", "term loan"), (r"\bcommercial paper\b", "commercial paper"),
    (r"\brevolving credit (facility|agreement)\b", "revolving credit facility"), (r"\bcredit facilit(y|ies)\b", "credit facility"),
    (r"\boperating leases?\b", "operating leases"), (r"\bfinance leases?\b", "finance leases"),
    (r"\bderivative", "derivatives"), (r"\binterest rate swaps?\b", "interest rate swaps"),
    (r"\bmarketable securities\b", "marketable securities"), (r"\bpurchase obligations?\b", "purchase obligations"),
    (r"\bunrecognized tax benefits\b", "unrecognized tax benefits"), (r"\bshare repurchase program|\brepurchase program\b", "share repurchase program"),
    (r"\bdeferred revenue\b", "deferred revenue"), (r"\bgoodwill\b", "goodwill"),
]
SEGMENT_PATTERNS = [
    r"\b(Americas|Europe|Greater China|Japan|Rest of Asia Pacific|EMEA|APAC|Asia Pacific|North America|Latin America)\b",
    r"\b([A-Z][A-Za-z&]+(?: [A-Z][A-Za-z&]+)?) segment\b",
    r"\bsegment\b",
]
GEOGRAPHY_RE = re.compile(r"\b(U\.S\.|United States|China|India|Ireland|European Union|EU|United Kingdom|Japan|Taiwan|Korea|Vietnam|Mexico|Canada|Germany|France|Brazil)\b")
BASIS_PATTERNS = [
    ("principal", r"\b(aggregate )?principal (amount)?\b|\bface (value|amount)\b"),
    ("carrying", r"\bcarrying (amount|value)\b|\bnet of (unamortized|discount)\b"),
    ("fair_value", r"\bfair value\b"),
    ("current", r"\bcurrent portion\b|\bpayable within (12|twelve) months\b|\bdue within one year\b"),
    ("noncurrent", r"\bnon-?current\b|\blong-term portion\b"),
    ("gross", r"\bgross\b(?! margin)"),
    # ", net" is a label suffix ("Property and equipment, net"), not a sentence comma before "net sales".
    ("net", r"\bnet of\b|\b, net\b(?!\s+(?:sales|revenues?|income|loss(?:es)?|earnings|cash|interest|proceeds|increase|decrease|change|operating)\b)"),
    ("non_gaap", r"\bnon-gaap\b|\badjusted (ebitda|earnings|operating)\b"),
    ("total", r"\btotal\b"),
]
COMPILED_INSTRUMENTS = [(re.compile(p, re.I), label) for p, label in INSTRUMENT_PATTERNS]
COMPILED_SEGMENTS = [re.compile(p) for p in SEGMENT_PATTERNS]
COMPILED_BASIS = [(b, re.compile(p, re.I)) for b, p in BASIS_PATTERNS]

# Canonical financial subjects, most specific first. Label is what the analyst sees.
SUBJECT_PATTERNS = [
    (r"\b(aggregate )?principal amount of .{0,40}\bnotes\b|\bterm debt principal\b", "term debt principal"),
    (r"\bfuture interest payments\b", "future interest payments on notes"),
    (r"\bcommercial paper\b", "commercial paper outstanding"),
    (r"\bterm debt\b|\bfixed-rate notes\b|\bsenior notes\b|\blong-term debt\b", "term debt"),
    (r"\b(revolving )?credit facilit(y|ies)\b", "credit facility"),
    (r"\bfixed lease payment obligations\b|\blease (payment )?obligations\b|\boperating leases?\b", "lease obligations"),
    (r"\bmanufacturing purchase obligations\b|\bpurchase obligations\b", "purchase obligations"),
    (r"\bunrecognized tax benefits\b", "unrecognized tax benefits"),
    (r"\b(deemed repatriation tax|transition tax)\b", "transition tax payable"),
    (r"\bshare repurchase|\brepurchase program\b|\brepurchased\b", "share repurchases"),
    (r"\bdividends?\b", "dividends"),
    (r"\bcapital expenditures?\b|\bpayments for acquisition of property", "capital expenditures"),
    (r"\bgross margin\b", "gross margin"),
    (r"\b(total )?net sales\b|\btotal revenues?\b", "net sales"),
    (r"\boperating income\b", "operating income"),
    (r"\bnet income\b", "net income"),
    (r"\beffective tax rate\b", "effective tax rate"),
    (r"\bcash,? cash equivalents and (unrestricted )?marketable securities\b", "cash and marketable securities"),
    (r"\bmaterial weakness", "internal control over financial reporting"),
    (r"\b(cybersecurity|cyber) (incident|threat|attack)s?\b", "cybersecurity incidents"),
    (r"\bantitrust\b|\bcompetition (law|authorit)", "antitrust matters"),
    (r"\b(legal proceedings|litigation|lawsuits?|class action)\b", "legal proceedings"),
    (r"\bsupply chain|\bsuppliers?\b|\bsingle source|\boutsourcing partners\b", "supply chain"),
    (r"\bforeign (currency|exchange)\b", "foreign exchange exposure"),
    (r"\binterest rate risk|\binterest rates?\b", "interest rate exposure"),
    (r"\bgoodwill\b", "goodwill"),
    (r"\bimpairment", "impairments"),
    (r"\brestructuring\b", "restructuring"),
    (r"\bcustomer concentration|\bsignificant customers?\b|\b\d+% of (total )?(net sales|revenue)", "customer concentration"),
    (r"\btariffs?\b|\btrade (restrictions|policy|disputes)\b", "tariffs and trade"),
    (r"\bpension", "pension obligations"),
]
COMPILED_SUBJECTS = [(re.compile(p, re.I), label) for p, label in SUBJECT_PATTERNS]

CONDITION_RE = re.compile(r"\b(if|unless|provided that|subject to|in the event (that|of)|to the extent (that)?)\b[^,.;]{3,160}", re.I)
PREDICATE_VERB_RE = re.compile(
    r"\b(can|could|may|might|must|would|should|had|has|have|is|are|was|were|increased|decreased|declined|grew|rose|fell|repaid|issued|borrowed|recorded|recognized|"
    r"expects?|anticipates?|plans?|intends?|will|may|could|believes?|paid|owed|reported|totaled|amounted|remained|"
    r"entered into|settled|filed|announced|approved|authorized|returned|repurchased|faces?|depends?|relies?)\b",
    re.I,
)
