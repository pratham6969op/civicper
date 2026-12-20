from datetime import timedelta
from .config import CATEGORIES


TARGET_HOURS = {"critical": 4, "high": 12, "medium": 36, "low": 96}
TIER_LEVEL = {"low": 0, "medium": 1, "high": 2, "critical": 3}
LEVEL_TIER = ["low", "medium", "high", "critical"]
ESCALATION_WORDS = (
    "burst", "blast", "explosion", "sparking", "spark", "live wire",
    "flooding", "accident", "collapse", "fire", "injured",
)


def classify(category, sub_issue, description):
    default_tier = "low"
    category_config = CATEGORIES.get(category)
    if category_config:
        for name, tier in category_config["sub_issues"]:
            if name.lower() == str(sub_issue).lower():
                default_tier = tier
                break

    tier = default_tier
    text = (description or "").lower()
    if any(word in text for word in ESCALATION_WORDS):
        tier = LEVEL_TIER[min(3, TIER_LEVEL[tier] + 1)]
    return tier, TARGET_HOURS[tier]


def estimated_completion(created_at, target_hours):
    return created_at + timedelta(hours=target_hours)
