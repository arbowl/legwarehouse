"""
Metric name constants, grouped by axis or domain.

Use the appropriate class when declaring DatasetDeclaration metric_name values.
The string values written to the DB are the StrEnum values -- never raw strings.
"""

from enum import StrEnum


class InternalMetric(StrEnum):
    """Axis-creation and junction-table markers. Never appear as normal observations."""
    LEGISLATOR_AXIS = "_legislator_axis"
    DISTRICT_AXIS = "_district_axis"
    COMMITTEE_AXIS = "_committee_axis"
    BILL_AXIS = "_bill_axis"
    LEGISLATOR_TERM = "_legislator_term"
    COMMITTEE_MEMBERSHIP = "_committee_membership"
    COMMITTEE_BILL = "_committee_bill"


class LegislatorMetric(StrEnum):
    """Observations on the legislator axis."""
    PARTY = "party"
    MEMBER_ID = "member_id"
    WITHIN_50MI = "within_50mi"
    COMPENSATION_TOTAL = "compensation_total"
    COMPENSATION_STIPEND_COUNT = "compensation_stipend_count"
    COMPENSATION_STIPEND_TOTAL = "compensation_stipend_total"
    COMPENSATION_TRAVEL_TOTAL = "compensation_travel_total"


class DistrictMetric(StrEnum):
    """Observations on the district axis."""
    DISTANCE_MILES_FROM_STATE_HOUSE = "distance_miles_from_state_house"
    LAT_CENTROID = "lat_centroid"
    LON_CENTROID = "lon_centroid"
    MEDIAN_HOUSEHOLD_INCOME = "median_household_income"
    MEDIAN_AGE = "median_age"
    TOTAL_POPULATION = "total_population"
    BACHELORS_DEGREE_HOLDERS = "bachelors_degree_holders"
    NON_HISPANIC_WHITE_POPULATION = "non_hispanic_white_population"
    TOTAL_COMMUTERS = "total_commuters"


class CommitteeMetric(StrEnum):
    """Observations on the committee axis."""
    COMMITTEE_CODE = "committee_code"
    COMMITTEE_ROLE = "committee_role"


class BillMetric(StrEnum):
    """Observations on the bill axis."""
    BILL_TITLE = "bill_title"
    BILL_URL = "bill_url"
    BILL_HISTORY = "bill_history"


class OcpfMetric(StrEnum):
    """Campaign finance observations from OCPF filings. Spans legislator and district axes."""
    RECEIPTS = "ocpf_receipts"
    EXPENDITURES = "ocpf_expenditures"
    CASH_ON_HAND = "ocpf_cash_on_hand"
    DISTRICT_TOTAL_RECEIPTS = "ocpf_district_total_receipts"
    DISTRICT_TOTAL_EXPENDITURES = "ocpf_district_total_expenditures"
    CHALLENGER_COUNT = "ocpf_challenger_count"


class SharedMetric(StrEnum):
    """Observations used on more than one axis. chamber appears on both district and committee."""
    CHAMBER = "chamber"


class EarmarkMetric(StrEnum):
    """Per-legislator budget earmark aggregations."""
    EARMARK_COUNT = "earmark_count"
    EARMARK_PASSED_COUNT = "earmark_passed_count"
    EARMARK_REQUESTED_TOTAL = "earmark_requested_total"
    EARMARK_RECEIVED_TOTAL = "earmark_received_total"


class BallotpediaMetric(StrEnum):
    """Observations scraped from Ballotpedia legislator pages."""
    URL = "ballotpedia_url"
    DATE_ASSUMED_OFFICE = "ballotpedia_date_assumed_office"
    TERM_ENDS_YEAR = "ballotpedia_term_ends_year"
    LAST_ELECTION_DATE = "ballotpedia_last_election_date"
    YEARS_IN_POSITION = "ballotpedia_years_in_position"
    IMAGE_URL = "ballotpedia_image_url"
    BACHELORS_DEGREE = "ballotpedia_bachelors_degree"
    GRADUATE_DEGREE = "ballotpedia_graduate_degree"
    LAW_DEGREE = "ballotpedia_law_degree"
    LINK_OFFICIAL_WEBSITE = "ballotpedia_link_official_website"
    LINK_OFFICIAL_FACEBOOK = "ballotpedia_link_official_facebook"
    LINK_PERSONAL_FACEBOOK = "ballotpedia_link_personal_facebook"
    LINK_PERSONAL_LINKEDIN = "ballotpedia_link_personal_linkedin"
    LINK_OFFICIAL_INSTAGRAM = "ballotpedia_link_official_instagram"
    LINK_PERSONAL_INSTAGRAM = "ballotpedia_link_personal_instagram"
    LINK_OFFICIAL_X = "ballotpedia_link_official_x"
    LINK_PERSONAL_X = "ballotpedia_link_personal_x"
    LINK_OFFICIAL_YOUTUBE = "ballotpedia_link_official_youtube"
    LINK_PERSONAL_YOUTUBE = "ballotpedia_link_personal_youtube"
    LINK_OFFICIAL_TIKTOK = "ballotpedia_link_official_tiktok"
    LINK_PERSONAL_TIKTOK = "ballotpedia_link_personal_tiktok"
    LINK_CAMPAIGN_WEBSITE = "ballotpedia_link_campaign_website"
    LINK_CAMPAIGN_FACEBOOK = "ballotpedia_link_campaign_facebook"
    LINK_CAMPAIGN_INSTAGRAM = "ballotpedia_link_campaign_instagram"
    LINK_CAMPAIGN_X = "ballotpedia_link_campaign_x"
    LINK_CAMPAIGN_YOUTUBE = "ballotpedia_link_campaign_youtube"
    LINK_PERSONAL_WEBSITE = "ballotpedia_link_personal_website"
