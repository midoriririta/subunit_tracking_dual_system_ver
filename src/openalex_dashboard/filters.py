from typing import Any, Dict

import streamlit as st


def render_sidebar_filters(bundle: Dict[str, Any]) -> Dict[str, Any]:
    works = bundle["works"]
    authorships = bundle["authorships"]
    people = bundle["people"]
    person_name_col = bundle.get("person_name_col")

    valid_years = works["publication_year"].dropna().astype(int) if "publication_year" in works.columns else []
    year_min = int(valid_years.min()) if len(valid_years) else 2000
    year_max = int(valid_years.max()) if len(valid_years) else 2025

    roster_options = []
    if "roster_person_name" in authorships.columns:
        roster_options = sorted(
            authorships.loc[authorships["roster_person_name"].notna(), "roster_person_name"]
            .astype(str)
            .unique()
            .tolist()
        )
    elif person_name_col:
        roster_options = sorted(
            people.loc[people[person_name_col].notna(), person_name_col].astype(str).unique().tolist()
        )

    source_type_options = []
    if "source_type" in works.columns:
        source_type_options = sorted(works["source_type"].dropna().astype(str).unique().tolist())

    with st.sidebar:
        st.header("Filters")
        year_range = st.slider(
            "Publication year range",
            min_value=year_min,
            max_value=year_max,
            value=(year_min, year_max),
        )
        selected_people = st.multiselect("Selected people", options=roster_options, default=[])
        selected_source_types = st.multiselect(
            "Source type", options=source_type_options, default=source_type_options
        )
        oa_only = st.checkbox("Open access only", value=False)
        min_citations = st.number_input("Minimum cited_by_count", min_value=0, value=0, step=1)

    return {
        "year_range": year_range,
        "selected_people": selected_people,
        "selected_source_types": selected_source_types,
        "oa_only": oa_only,
        "min_citations": min_citations,
    }


def apply_global_filters(bundle: Dict[str, Any], filters: Dict[str, Any]) -> Dict[str, Any]:
    works = bundle["works"].copy()
    authorships = bundle["authorships"].copy()
    topics_long = bundle["topics_long"].copy()

    year_start, year_end = filters["year_range"]
    if "publication_year" in works.columns:
        works = works[works["publication_year"].fillna(-999999).between(year_start, year_end)]

    selected_source_types = filters["selected_source_types"]
    if selected_source_types and "source_type" in works.columns:
        works = works[works["source_type"].isin(selected_source_types)]

    if filters["oa_only"] and "is_oa" in works.columns:
        works = works[works["is_oa"] == True]

    if "cited_by_count" in works.columns:
        works = works[works["cited_by_count"].fillna(0) >= filters["min_citations"]]

    selected_people = filters["selected_people"]
    if selected_people and "roster_person_name" in authorships.columns:
        keep_work_ids = authorships.loc[
            authorships["roster_person_name"].isin(selected_people), "work_id"
        ].dropna().unique()
        works = works[works["work_id"].isin(keep_work_ids)]

    keep_work_ids = set(works["work_id"].dropna().tolist()) if "work_id" in works.columns else set()
    authorships = authorships[authorships["work_id"].isin(keep_work_ids)].copy()
    topics_long = topics_long[topics_long["work_id"].isin(keep_work_ids)].copy()

    return {
        "works": works,
        "authorships": authorships,
        "topics_long": topics_long,
    }
