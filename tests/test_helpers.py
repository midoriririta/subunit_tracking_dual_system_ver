import pandas as pd

from src.openalex_dashboard.data import explode_json_list_column, safe_json_loads


def test_safe_json_loads_list_string():
    assert safe_json_loads('["UK", "US"]') == ["UK", "US"]


def test_explode_json_list_column():
    df = pd.DataFrame({"country_codes_json": ['["GB", "US"]', '[]', None]})
    out = explode_json_list_column(df, "country_codes_json", "country_code")
    assert out["country_code"].tolist() == ["GB", "US"]
