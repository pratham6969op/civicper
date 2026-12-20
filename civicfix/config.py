import os
from datetime import timedelta


DEPARTMENTS = ("electricity", "water", "roads", "sanitation")


def normalize_database_url(database_url):
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_url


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
    "Parks & Trees": {
        "department": "sanitation",
        "sub_issues": [
            ("fallen tree", "high"),
            ("damaged park bench", "medium"),
            ("overgrown vegetation", "medium"),
            ("park rubbish", "medium"),
        ],
    },
    "Traffic": {
        "department": "roads",
        "sub_issues": [
            ("traffic signal not working", "high"),
            ("missing road sign", "medium"),
            ("illegal roadside obstruction", "low"),
            ("damaged zebra crossing", "medium"),
        ],
    },
    "Public Transport": {
        "department": "roads",
        "sub_issues": [
            ("bus stop damaged", "medium"),
            ("bus shelter not working", "medium"),
            ("road encroachment", "medium"),
            ("transport infrastructure damage", "high"),
        ],
    },
    "Public Safety": {
        "department": "electricity",
        "sub_issues": [
            ("open manhole", "critical"),
            ("dangerous building structure", "critical"),
            ("public accident hazard", "high"),
            ("broken safety railing", "high"),
        ],
    },
    "Animals": {
        "department": "sanitation",
        "sub_issues": [
            ("stray animal on road", "high"),
            ("injured animal", "high"),
            ("dead animal", "medium"),
            ("animal nuisance", "medium"),
        ],
    },
    "Property Damage": {
        "department": "roads",
        "sub_issues": [
            ("damaged boundary wall", "medium"),
            ("broken public property", "medium"),
            ("graffiti or vandalism", "low"),
            ("collapsed pavement", "high"),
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
    if database_url:
        database_url = normalize_database_url(database_url)
    SQLALCHEMY_DATABASE_URI = database_url or "sqlite:///civicfix.db"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_size": 3,
        "max_overflow": 2,
    } if database_url else {}
