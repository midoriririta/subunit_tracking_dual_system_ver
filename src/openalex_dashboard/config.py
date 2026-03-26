from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
CACHE_DIR = DATA_DIR / "cache"
BASE_PAGE_TITLE = "Department Publications Dashboard"
PAGE_TITLE = BASE_PAGE_TITLE

DATASET_CONFIGS = {
    "demography": {
        "key": "demography",
        "label": "Demography",
        "suffix": "",
        "title": "Demography Department Publications Dashboard",
        "caption": "Dashboard using OpenAlex data for people in the Demography department.",
    },
    "ndph": {
        "key": "ndph",
        "label": "NDPH",
        "suffix": "_ndph",
        "title": "NDPH Department Publications Dashboard",
        "caption": "Dashboard using OpenAlex data for people in NDPH.",
    },
}

DEFAULT_DATASET_KEY = "demography"
REQUIRED_CACHE_TABLES = ["people", "works", "authorships", "institutions", "topics_long"]
REQUIRED_AGGREGATES = [
    "agg_publications_by_year",
    "agg_citations_by_pubyear",
    "agg_collaborator_countries_by_year",
    "agg_domains_by_year",
    "agg_sources_by_year",
]


def get_dataset_config(dataset_key: str | None) -> dict:
    dataset_key = (dataset_key or DEFAULT_DATASET_KEY).lower()
    return DATASET_CONFIGS.get(dataset_key, DATASET_CONFIGS[DEFAULT_DATASET_KEY]).copy()
