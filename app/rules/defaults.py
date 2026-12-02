"""Seed values. The database row is what evaluation reads, so a reviewer can change a threshold without a deploy."""

DEFAULT_RULES: list[dict] = [
    {
        "code": "high_value",
        "description": "Base-currency grand total is above the high-value threshold.",
        "tier": "finance",
        "weight": 30,
        "parameters": {"threshold_base": "10000.00"},
    },
    {
        "code": "unusual_discount",
        "description": "A line discount is above the manager percent, or the finance percent.",
        "tier": "manager",
        "weight": 20,
        "parameters": {"manager_percent": "15", "finance_percent": "40", "finance_weight": 40},
    },
    {
        "code": "negative_margin",
        "description": "A line's net unit price is below its unit cost.",
        "tier": "finance",
        "weight": 50,
        "parameters": {},
    },
    {
        "code": "credit_utilization",
        "description": "Outstanding, overdue, and this order together cross a credit ratio.",
        "tier": "manager",
        "weight": 15,
        "parameters": {"manager_ratio": "0.80", "finance_ratio": "1.00", "finance_weight": 40},
    },
    {
        "code": "overdue_balance",
        "description": "The customer has an overdue balance above the threshold.",
        "tier": "finance",
        "weight": 25,
        "parameters": {"threshold_base": "0"},
    },
    {
        "code": "cross_border",
        "description": "The customer country is not the home country.",
        "tier": "manager",
        "weight": 10,
        "parameters": {"home_country": "TR"},
    },
    {
        "code": "high_risk_region",
        "description": "The customer is marked as a high-risk region.",
        "tier": "finance",
        "weight": 35,
        "parameters": {},
    },
]
