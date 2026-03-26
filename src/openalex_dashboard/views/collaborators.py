from typing import Any, Dict

import pandas as pd
import plotly.express as px
import pycountry
import streamlit as st

from src.openalex_dashboard.data import explode_json_list_column


def alpha2_to_alpha3(code):
    if not code or pd.isna(code):
        return None
    try:
        return pycountry.countries.get(alpha_2=str(code).upper()).alpha_3
    except Exception:
        return None


def render_collaborators_tab(bundle: Dict[str, Any], filtered: Dict[str, Any]) -> None:
    authorships = filtered["authorships"]
    st.subheader("Collaborator countries")

    external = authorships.copy()
    if "is_roster_person" in external.columns:
        external = external[external["is_roster_person"] == False]

    country_df = explode_json_list_column(external, "country_codes_json", "country_code")
    if country_df.empty:
        st.info("No external collaborator country data for the current filters.")
    else:
        country_summary = (
            country_df.groupby("country_code", as_index=False)
            .agg(
                external_authorship_rows=("work_id", "size"),
                collaborator_works=("work_id", "nunique"),
                unique_external_authors=("author_id_short", "nunique"),
            )
            .sort_values("collaborator_works", ascending=False)
        )
        country_summary["iso_alpha"] = country_summary["country_code"].apply(alpha2_to_alpha3)
        map_df = country_summary[country_summary["iso_alpha"].notna()].copy()

        left, right = st.columns([1.6, 1])
        with left:
            if map_df.empty:
                st.info("No mappable country codes after conversion.")
            else:
                fig = px.choropleth(
                    map_df,
                    locations="iso_alpha",
                    color="collaborator_works",
                    hover_name="country_code",
                    color_continuous_scale="Blues",
                    title="Collaborator works by country",
                )
                st.plotly_chart(fig, use_container_width=True)
        with right:
            st.dataframe(country_summary.head(25), use_container_width=True, hide_index=True)

    st.subheader("Top external institutions")
    inst_df = explode_json_list_column(external, "institution_names_json", "institution_name_exploded")
    if inst_df.empty:
        st.info("No external institution data for the current filters.")
    else:
        top_insts = (
            inst_df.groupby("institution_name_exploded", as_index=False)
            .agg(
                external_authorship_rows=("work_id", "size"),
                collaborator_works=("work_id", "nunique"),
                unique_external_authors=("author_id_short", "nunique"),
            )
            .sort_values("collaborator_works", ascending=False)
            .head(25)
        )
        st.dataframe(top_insts, use_container_width=True, hide_index=True)
