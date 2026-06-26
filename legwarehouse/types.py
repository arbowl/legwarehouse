"""
Central vocabulary for the warehouse adapter API.

All adapters should import from here rather than using raw strings for
dataset types and axis names. Metric name constants live in metrics.py.
"""

from enum import StrEnum


class DatasetType(StrEnum):
    AXIS_DEFINING = "axis_defining"
    AXIS_POPULATING = "axis_populating"


class Axis(StrEnum):
    SESSION = "session"
    LEGISLATOR = "legislator"
    COMMITTEE = "committee"
    DISTRICT = "district"
    BILL = "bill"
