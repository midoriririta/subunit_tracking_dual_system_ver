import streamlit as st
import streamlit.components.v1 as components

from src.openalex_dashboard.config import BASE_PAGE_TITLE, DATASET_CONFIGS, DEFAULT_DATASET_KEY
from src.openalex_dashboard.data import load_bundle
from src.openalex_dashboard.filters import apply_global_filters, render_sidebar_filters
from src.openalex_dashboard.views.collaborators import render_collaborators_tab
from src.openalex_dashboard.views.data_quality import render_data_quality_tab
from src.openalex_dashboard.views.domains_sources import render_domains_sources_tab
from src.openalex_dashboard.views.explorer import render_explorer_tab
from src.openalex_dashboard.views.overview import render_overview_tab

st.set_page_config(page_title=BASE_PAGE_TITLE, page_icon="📚", layout="wide")


def sync_browser_title(title: str) -> None:
    safe_title = title.replace("'", "\\'")
    components.html(
        f"""
        <script>
        const newTitle = '{safe_title}';
        if (window.parent && window.parent.document) {{
            window.parent.document.title = newTitle;
        }} else {{
            document.title = newTitle;
        }}
        </script>
        """,
        height=0,
        width=0,
    )


def read_selected_dataset() -> str:
    params = st.query_params
    dataset_key = params.get("dataset", DEFAULT_DATASET_KEY)
    if isinstance(dataset_key, list):
        dataset_key = dataset_key[0]
    dataset_key = str(dataset_key).lower()
    if dataset_key not in DATASET_CONFIGS:
        dataset_key = DEFAULT_DATASET_KEY
    return dataset_key


current_dataset_key = read_selected_dataset()
current_cfg = DATASET_CONFIGS[current_dataset_key]

switch_col, _ = st.columns([1.1, 4], gap="small")
with switch_col:
    selected_label = st.radio(
        "Department",
        options=[cfg["label"] for cfg in DATASET_CONFIGS.values()],
        index=list(DATASET_CONFIGS.keys()).index(current_dataset_key),
        horizontal=False,
    )

selected_dataset_key = next(
    key for key, cfg in DATASET_CONFIGS.items() if cfg["label"] == selected_label
)
if selected_dataset_key != current_dataset_key:
    st.query_params["dataset"] = selected_dataset_key
    st.rerun()

selected_cfg = DATASET_CONFIGS[selected_dataset_key]
sync_browser_title(selected_cfg["title"])

st.title(f"📚 {selected_cfg['title']}")
st.caption(selected_cfg["caption"])

try:
    bundle = load_bundle(selected_dataset_key)
except FileNotFoundError as exc:
    st.error(str(exc))
    st.info(
        "Make sure the selected department cache exists in data/cache with the correct naming convention: "
        "demography uses the base filenames and NDPH uses the *_ndph.parquet variants."
    )
    st.stop()

filters = render_sidebar_filters(bundle)
filtered = apply_global_filters(bundle, filters)

(
    tab_overview,
    tab_domains,
    tab_collab,
    tab_explorer,
    tab_quality,
) = st.tabs([
    "Overview",
    "Domains & Sources",
    "Collaborators",
    "Publications Explorer",
    "Data Quality",
])

with tab_overview:
    render_overview_tab(bundle, filtered)

with tab_domains:
    render_domains_sources_tab(bundle, filtered)

with tab_collab:
    render_collaborators_tab(bundle, filtered)

with tab_explorer:
    render_explorer_tab(bundle, filtered)

with tab_quality:
    render_data_quality_tab(bundle, filtered)
