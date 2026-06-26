"""
Adapter for Ballotpedia per-legislator JSON files in data/gc194/ballotpedia/.

Expects files produced by scripts/fetch_ballotpedia.py. Skips any file that
contains an "error" key (fetch failure). All metrics are axis-populating:
legislators must already exist in the warehouse before this adapter runs.
"""

import json
from pathlib import Path
from typing import Any, ClassVar

from ...adapter import BaseAdapter
from ...metrics import BallotpediaMetric
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_legislator
from ...types import Axis, DatasetType

SESSION = 194

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"

_EDUCATION_LEVEL_TO_METRIC: dict[str, BallotpediaMetric] = {
    "Bachelor's": BallotpediaMetric.BACHELORS_DEGREE,
    "Graduate": BallotpediaMetric.GRADUATE_DEGREE,
    "Law": BallotpediaMetric.LAW_DEGREE,
}

_LINK_LABEL_TO_METRIC: dict[str, BallotpediaMetric] = {
    "Official website": BallotpediaMetric.LINK_OFFICIAL_WEBSITE,
    "Official Facebook": BallotpediaMetric.LINK_OFFICIAL_FACEBOOK,
    "Personal Facebook": BallotpediaMetric.LINK_PERSONAL_FACEBOOK,
    "Personal LinkedIn": BallotpediaMetric.LINK_PERSONAL_LINKEDIN,
    "Official Instagram": BallotpediaMetric.LINK_OFFICIAL_INSTAGRAM,
    "Personal Instagram": BallotpediaMetric.LINK_PERSONAL_INSTAGRAM,
    "Official X": BallotpediaMetric.LINK_OFFICIAL_X,
    "Personal X": BallotpediaMetric.LINK_PERSONAL_X,
    "Official YouTube": BallotpediaMetric.LINK_OFFICIAL_YOUTUBE,
    "Personal YouTube": BallotpediaMetric.LINK_PERSONAL_YOUTUBE,
    "Official TikTok": BallotpediaMetric.LINK_OFFICIAL_TIKTOK,
    "Personal TikTok": BallotpediaMetric.LINK_PERSONAL_TIKTOK,
    "Campaign website": BallotpediaMetric.LINK_CAMPAIGN_WEBSITE,
    "Campaign Facebook": BallotpediaMetric.LINK_CAMPAIGN_FACEBOOK,
    "Campaign Instagram": BallotpediaMetric.LINK_CAMPAIGN_INSTAGRAM,
    "Campaign X": BallotpediaMetric.LINK_CAMPAIGN_X,
    "Campaign YouTube": BallotpediaMetric.LINK_CAMPAIGN_YOUTUBE,
    "Personal website": BallotpediaMetric.LINK_PERSONAL_WEBSITE,
}


def _scalar_datasets() -> tuple[DatasetDeclaration, ...]:
    leg = (Axis.LEGISLATOR,)
    ses = (Axis.SESSION, Axis.LEGISLATOR)
    pop = DatasetType.AXIS_POPULATING
    return (
        DatasetDeclaration(metric_name=BallotpediaMetric.URL, axis_affinity=leg, dataset_type=pop,
                           description="Ballotpedia profile URL"),
        DatasetDeclaration(metric_name=BallotpediaMetric.DATE_ASSUMED_OFFICE, axis_affinity=ses, dataset_type=pop,
                           description="Date the legislator assumed their current office"),
        DatasetDeclaration(metric_name=BallotpediaMetric.TERM_ENDS_YEAR, axis_affinity=ses, dataset_type=pop,
                           description="Year the legislator's current term ends"),
        DatasetDeclaration(metric_name=BallotpediaMetric.LAST_ELECTION_DATE, axis_affinity=ses, dataset_type=pop,
                           description="Date of the legislator's most recent election"),
        DatasetDeclaration(metric_name=BallotpediaMetric.YEARS_IN_POSITION, axis_affinity=ses, dataset_type=pop,
                           description="Years the legislator has held their current seat"),
        DatasetDeclaration(metric_name=BallotpediaMetric.IMAGE_URL, axis_affinity=leg, dataset_type=pop,
                           description="Ballotpedia photo URL"),
    )


def _education_datasets() -> tuple[DatasetDeclaration, ...]:
    return tuple(
        DatasetDeclaration(
            metric_name=metric,
            axis_affinity=(Axis.LEGISLATOR,),
            dataset_type=DatasetType.AXIS_POPULATING,
            description=f"Institution for {level} degree per Ballotpedia",
        )
        for level, metric in _EDUCATION_LEVEL_TO_METRIC.items()
    )


def _link_datasets() -> tuple[DatasetDeclaration, ...]:
    return tuple(
        DatasetDeclaration(
            metric_name=metric,
            axis_affinity=(Axis.LEGISLATOR,),
            dataset_type=DatasetType.AXIS_POPULATING,
            description=f"Ballotpedia contact link: {label}",
        )
        for label, metric in _LINK_LABEL_TO_METRIC.items()
    )


class BallotpediaAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "ballotpedia"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return _scalar_datasets() + _education_datasets() + _link_datasets()

    def extract(self, raw_data: Any) -> AdapterOutput:
        """raw_data: path (str or Path) to the ballotpedia/ directory."""
        data_dir = Path(raw_data)

        source = SourceInfo(
            name="Ballotpedia -- MA House Representatives",
            url="https://ballotpedia.org/Massachusetts_House_of_Representatives",
            description="Legislator profile data scraped from Ballotpedia for GC194",
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for filepath in sorted(data_dir.glob("*.json")):
            raw = json.loads(filepath.read_text(encoding="utf-8"))
            if "error" in raw:
                continue

            name = normalize_legislator(raw["name"])
            ax_leg = {Axis.LEGISLATOR: name}
            ax_ses = {Axis.SESSION: SESSION, Axis.LEGISLATOR: name}

            obs[BallotpediaMetric.URL].append(
                RawObservation(axis_values=ax_leg, value=raw["ballotpedia_url"])
            )
            for field, metric in (
                ("date_assumed_office", BallotpediaMetric.DATE_ASSUMED_OFFICE),
                ("term_ends", BallotpediaMetric.TERM_ENDS_YEAR),
                ("last_election", BallotpediaMetric.LAST_ELECTION_DATE),
                ("years_in_position", BallotpediaMetric.YEARS_IN_POSITION),
            ):
                if raw.get(field):
                    obs[metric].append(RawObservation(axis_values=ax_ses, value=raw[field]))

            if raw.get("image_url"):
                obs[BallotpediaMetric.IMAGE_URL].append(
                    RawObservation(axis_values=ax_leg, value=raw["image_url"])
                )

            for edu in raw.get("education", []):
                metric = _EDUCATION_LEVEL_TO_METRIC.get(edu.get("level", ""))
                if metric and edu.get("institution"):
                    obs[metric].append(RawObservation(axis_values=ax_leg, value=edu["institution"]))

            for label, url in raw.get("links", {}).items():
                metric = _LINK_LABEL_TO_METRIC.get(label)
                if metric:
                    obs[metric].append(RawObservation(axis_values=ax_leg, value=url))

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
