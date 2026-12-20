import os
from datetime import timedelta


DEPARTMENTS = ("electricity", "water", "roads", "sanitation")

CATEGORIES = {
    "Roads": {
        "department": "roads",
        "sub_issues": [
            ("pothole (main road)", "high"),
            ("pothole (minor)", "medium"),
            ("road damage", "high"),
            ("waterlogging on road", "high"),
            ("broken footpath", "medium"),
        ],
    },
    "Water": {
        "department": "water",
        "sub_issues": [
            ("pipeline burst", "high"),
            ("water leakage", "medium"),
            ("no water supply", "medium"),
            ("contaminated water", "high"),
        ],
    },
    "Electricity": {
        "department": "electricity",
        "sub_issues": [
            ("transformer blast/fault", "high"),
            ("live wire down", "high"),
            ("streetlight not working", "medium"),
            ("power outage", "high"),
        ],
    },
    "Sanitation": {
        "department": "sanitation",
        "sub_issues": [
            ("garbage on road", "high"),
            ("overflowing dustbin", "medium"),
            ("sewage overflow", "high"),
            ("drain blockage", "medium"),
        ],
    },
    "Other": {
        "department": "roads",
        "sub_issues": [("anything else", "low")],
    },
}


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "local-development-only-change-me")
    database_url = os.environ.get("DATABASE_URL")
    SQLALCHEMY_DATABASE_URI = database_url or "sqlite:///civicfix.db"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_size": 3,
        "max_overflow": 2,
    } if database_url else {}
