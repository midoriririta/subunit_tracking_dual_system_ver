
import argparse
import json
import os
import re
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import pandas as pd
import requests

OPENALEX_API = "https://api.openalex.org"
MAILTO = os.environ.get("OPENALEX_MAILTO", "").strip() 
THROTTLE_S = 0.12
MAX_RETRIES = 6


def batched(items: List[str], batch_size: int) -> Iterable[List[str]]:
    for i in range(0, len(items), batch_size):
        yield items[i:i + batch_size]


def safe_json(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)
    except Exception:
        return None


def normalise_openalex_author_id(value: Optional[str]) -> Optional[str]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    value = str(value).strip()
    if not value:
        return None
    m = re.search(r"(A\d+)$", value)
    if m:
        return m.group(1)
    if re.fullmatch(r"A\d+", value):
        return value
    return None


def build_params(base: Optional[Dict] = None) -> Dict:
    params = dict(base or {})
    if MAILTO:
        params["mailto"] = MAILTO
    return params


def throttle():
    if THROTTLE_S > 0:
        time.sleep(THROTTLE_S)


def openalex_get(session: requests.Session, endpoint: str, params: Optional[Dict] = None) -> Dict:
    url = endpoint if endpoint.startswith("http") else f"{OPENALEX_API.rstrip('/')}/{endpoint.lstrip('/')}"
    last_err = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            throttle()
            resp = session.get(url, params=build_params(params), timeout=120, allow_redirects=True)
            if resp.status_code in (429, 500, 502, 503, 504):
                wait = min(2 ** (attempt - 1), 60)
                print(f"[retry {attempt}/{MAX_RETRIES}] {resp.status_code} for {url}; sleeping {wait}s")
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            last_err = e
            if attempt == MAX_RETRIES:
                break
            wait = min(2 ** (attempt - 1), 60)
            print(f"[retry {attempt}/{MAX_RETRIES}] failed for {url}: {e}; sleeping {wait}s")
            time.sleep(wait)

    raise RuntimeError(f"OpenAlex request failed after {MAX_RETRIES} attempts: {url}\nLast error: {last_err}")


def fetch_authors(session: requests.Session, author_ids: List[str]) -> List[Dict]:
    out = []
    for i, aid in enumerate(author_ids, start=1):
        out.append(openalex_get(session, f"authors/{aid}", params={}))
        if i % 20 == 0 or i == len(author_ids):
            print(f"Fetched authors: {i}/{len(author_ids)}")
    return out


def fetch_works_for_author_batch(session: requests.Session, author_ids: List[str], per_page: int = 100) -> List[Dict]:
    results = []
    cursor = "*"

    # OpenAlex examples typically use authorships.author.id for works-by-author filters
    filter_value = "authorships.author.id:" + "|".join(author_ids)

    while True:
        data = openalex_get(
            session,
            "works",
            params={
                "filter": filter_value,
                "per_page": per_page,
                "cursor": cursor,
                "select": ",".join([
                    "id",
                    "ids",
                    "doi",
                    "display_name",
                    "publication_year",
                    "publication_date",
                    "type",
                    "cited_by_count",
                    "authorships",
                    "primary_location",
                    "best_oa_location",
                    "open_access",
                    "topics",
                    "primary_topic",
                    "language",
                    "biblio",
                ]),
            },
        )
        page_results = data.get("results", [])
        results.extend(page_results)

        next_cursor = (data.get("meta") or {}).get("next_cursor")
        if not next_cursor or not page_results:
            break
        cursor = next_cursor

    return results


def build_people_table(roster: pd.DataFrame, author_records: List[Dict]) -> pd.DataFrame:
    author_rows = []
    for a in author_records:
        lkis = a.get("last_known_institutions") or []
        ids = a.get("ids") or {}
        author_rows.append(
            {
                "openalex_author_id_short": normalise_openalex_author_id(a.get("id")),
                "openalex_author_id_full": a.get("id"),
                "author_display_name": a.get("display_name"),
                "author_works_count": a.get("works_count"),
                "author_cited_by_count": a.get("cited_by_count"),
                "author_orcid_openalex": ids.get("orcid"),
                "author_summary_stats_json": safe_json(a.get("summary_stats")),
                "author_counts_by_year_json": safe_json(a.get("counts_by_year")),
                "author_ids_json": safe_json(ids),
                "author_last_known_institutions_json": safe_json(lkis),
                "author_last_known_institution_names": "; ".join(
                    x.get("display_name") for x in lkis if x.get("display_name")
                ),
                "author_last_known_country_codes": "; ".join(
                    sorted({x.get("country_code") for x in lkis if x.get("country_code")})
                ),
            }
        )

    author_df = pd.DataFrame(author_rows)
    people = roster.copy()
    people["openalex_author_id_short"] = people["openalex_author_id"].map(normalise_openalex_author_id)
    people = people.merge(author_df, on="openalex_author_id_short", how="left")
    return people


def extract_source_fields(primary_location: Optional[Dict]) -> Dict:
    pl = primary_location or {}
    source = pl.get("source") or {}
    return {
        "source_id": source.get("id"),
        "source_name": source.get("display_name"),
        "source_type": source.get("type"),
        "source_is_oa": source.get("is_oa"),
        "source_issn_l": source.get("issn_l"),
    }


def build_long_tables(roster: pd.DataFrame, raw_works: List[Dict], author_records: List[Dict]):
    roster = roster.copy()
    roster["openalex_author_id_short"] = roster["openalex_author_id"].map(normalise_openalex_author_id)
    roster_lookup = (
        roster.dropna(subset=["openalex_author_id_short"])
        .drop_duplicates("openalex_author_id_short")
        .set_index("openalex_author_id_short")["name"]
        .to_dict()
    )

    work_map = {}
    authorships_rows = []
    institutions_rows = []
    topics_rows = []

    for w in raw_works:
        work_id = w.get("id")
        if not work_id:
            continue

        if work_id not in work_map:
            primary_location = w.get("primary_location") or {}
            source_fields = extract_source_fields(primary_location)
            open_access = w.get("open_access") or {}
            best_oa = w.get("best_oa_location") or {}
            ids = w.get("ids") or {}
            biblio = w.get("biblio") or {}

            all_country_codes = set()
            all_institution_ids = set()

            for auth in w.get("authorships") or []:
                for inst in auth.get("institutions") or []:
                    iid = inst.get("id")
                    ccode = inst.get("country_code")
                    if iid:
                        all_institution_ids.add(iid)
                    if ccode:
                        all_country_codes.add(ccode)

            work_map[work_id] = {
                "work_id": work_id,
                "doi": w.get("doi") or ids.get("doi"),
                "title": w.get("display_name"),
                "publication_year": w.get("publication_year"),
                "publication_date": w.get("publication_date"),
                "work_type": w.get("type"),
                "cited_by_count": w.get("cited_by_count"),
                "language": w.get("language"),
                "is_oa": open_access.get("is_oa"),
                "oa_status": open_access.get("oa_status"),
                "oa_url": open_access.get("oa_url"),
                "landing_page_url": best_oa.get("landing_page_url"),
                "pdf_url": best_oa.get("pdf_url"),
                "source_id": source_fields["source_id"],
                "source_name": source_fields["source_name"],
                "source_type": source_fields["source_type"],
                "source_is_oa": source_fields["source_is_oa"],
                "source_issn_l": source_fields["source_issn_l"],
                "volume": biblio.get("volume"),
                "issue": biblio.get("issue"),
                "first_page": biblio.get("first_page"),
                "last_page": biblio.get("last_page"),
                "institutions_distinct_count": len(all_institution_ids),
                "countries_distinct_count": len(all_country_codes),
                "topics_json": safe_json(w.get("topics")),
                "primary_topic_json": safe_json(w.get("primary_topic")),
            }

        for auth in w.get("authorships") or []:
            author = auth.get("author") or {}
            author_id_short = normalise_openalex_author_id(author.get("id"))
            institutions = auth.get("institutions") or []

            inst_ids = [x.get("id") for x in institutions if x.get("id")]
            inst_names = [x.get("display_name") for x in institutions if x.get("display_name")]
            country_codes = sorted({x.get("country_code") for x in institutions if x.get("country_code")})

            authorships_rows.append(
                {
                    "work_id": work_id,
                    "publication_year": w.get("publication_year"),
                    "author_position": auth.get("author_position"),
                    "is_corresponding": auth.get("is_corresponding"),
                    "author_id_short": author_id_short,
                    "author_id_full": author.get("id"),
                    "author_name": author.get("display_name"),
                    "raw_author_name": auth.get("raw_author_name"),
                    "institution_ids_json": safe_json(inst_ids),
                    "institution_names_json": safe_json(inst_names),
                    "country_codes_json": safe_json(country_codes),
                    "institution_count": len(inst_ids),
                    "country_count": len(country_codes),
                    "is_roster_person": author_id_short in roster_lookup,
                    "roster_person_name": roster_lookup.get(author_id_short),
                }
            )

            for inst in institutions:
                if not inst.get("id"):
                    continue
                institutions_rows.append(
                    {
                        "institution_id": inst.get("id"),
                        "institution_name": inst.get("display_name"),
                        "country_code": inst.get("country_code"),
                        "institution_type": inst.get("type"),
                        "ror": inst.get("ror"),
                        "from_work_id": work_id,
                    }
                )

        primary_topic_id = (w.get("primary_topic") or {}).get("id")
        for t in w.get("topics") or []:
            domain = t.get("domain") or {}
            field = t.get("field") or {}
            subfield = t.get("subfield") or {}

            topics_rows.append(
                {
                    "work_id": work_id,
                    "publication_year": w.get("publication_year"),
                    "topic_id": t.get("id"),
                    "topic_name": t.get("display_name"),
                    "topic_score": t.get("score"),
                    "is_primary_topic": t.get("id") == primary_topic_id,
                    "domain_id": domain.get("id"),
                    "domain_name": domain.get("display_name"),
                    "field_id": field.get("id"),
                    "field_name": field.get("display_name"),
                    "subfield_id": subfield.get("id"),
                    "subfield_name": subfield.get("display_name"),
                }
            )

    works_df = pd.DataFrame(list(work_map.values()))
    authorships_df = pd.DataFrame(authorships_rows)

    for a in author_records:
        for inst in a.get("last_known_institutions") or []:
            institutions_rows.append(
                {
                    "institution_id": inst.get("id"),
                    "institution_name": inst.get("display_name"),
                    "country_code": inst.get("country_code"),
                    "institution_type": inst.get("type"),
                    "ror": inst.get("ror"),
                    "from_work_id": None,
                }
            )

    institutions_df = pd.DataFrame(institutions_rows).drop_duplicates(subset=["institution_id"])
    topics_long_df = pd.DataFrame(topics_rows)

    return works_df, authorships_df, institutions_df, topics_long_df


def build_aggregates(works_df: pd.DataFrame, authorships_df: pd.DataFrame, topics_long_df: pd.DataFrame):
    agg = {}

    agg["agg_publications_by_year"] = (
        works_df.dropna(subset=["publication_year"])
        .groupby("publication_year", as_index=False)
        .agg(
            works_count=("work_id", "nunique"),
            total_citations=("cited_by_count", "sum"),
            mean_citations=("cited_by_count", "mean"),
            oa_works_count=("is_oa", lambda s: int(pd.Series(s).fillna(False).sum())),
        )
        .sort_values("publication_year")
    )

    agg["agg_citations_by_pubyear"] = (
        works_df.dropna(subset=["publication_year"])
        .groupby("publication_year", as_index=False)
        .agg(
            works_count=("work_id", "nunique"),
            total_citations=("cited_by_count", "sum"),
            mean_citations=("cited_by_count", "mean"),
            median_citations=("cited_by_count", "median"),
            max_citations=("cited_by_count", "max"),
        )
        .sort_values("publication_year")
    )

    if not authorships_df.empty:
        countries = authorships_df.copy()
        countries["country_codes_json"] = countries["country_codes_json"].fillna("[]")
        countries["country_code"] = countries["country_codes_json"].apply(
            lambda x: json.loads(x) if isinstance(x, str) else []
        )
        countries = countries.explode("country_code")
        countries = countries[
            (~countries["is_roster_person"]) &
            (countries["country_code"].notna()) &
            (countries["country_code"] != "")
        ]
        agg["agg_collaborator_countries_by_year"] = (
            countries.groupby(["publication_year", "country_code"], as_index=False)
            .agg(
                external_authorship_rows=("work_id", "size"),
                collaborator_works_count=("work_id", "nunique"),
                unique_external_authors=("author_id_short", "nunique"),
            )
            .sort_values(["publication_year", "collaborator_works_count"], ascending=[True, False])
        )
    else:
        agg["agg_collaborator_countries_by_year"] = pd.DataFrame(
            columns=["publication_year", "country_code", "external_authorship_rows", "collaborator_works_count", "unique_external_authors"]
        )

    if not topics_long_df.empty:
        agg["agg_domains_by_year"] = (
            topics_long_df.dropna(subset=["publication_year", "domain_name"])
            .groupby(["publication_year", "domain_id", "domain_name"], as_index=False)
            .agg(works_count=("work_id", "nunique"))
            .sort_values(["publication_year", "works_count"], ascending=[True, False])
        )
    else:
        agg["agg_domains_by_year"] = pd.DataFrame(
            columns=["publication_year", "domain_id", "domain_name", "works_count"]
        )

    agg["agg_sources_by_year"] = (
        works_df.dropna(subset=["publication_year"])
        .groupby(["publication_year", "source_id", "source_name", "source_type"], as_index=False)
        .agg(
            works_count=("work_id", "nunique"),
            total_citations=("cited_by_count", "sum"),
        )
        .sort_values(["publication_year", "works_count"], ascending=[True, False])
    )

    return agg


def save_outputs(output_dir: Path, people_df, works_df, authorships_df, institutions_df, topics_long_df, aggregates):
    output_dir.mkdir(parents=True, exist_ok=True)

    people_df.to_parquet(output_dir / "people.parquet", index=False)
    works_df.to_parquet(output_dir / "works.parquet", index=False)
    authorships_df.to_parquet(output_dir / "authorships.parquet", index=False)
    institutions_df.to_parquet(output_dir / "institutions.parquet", index=False)
    topics_long_df.to_parquet(output_dir / "topics_long.parquet", index=False)

    agg_dir = output_dir / "aggregates"
    agg_dir.mkdir(exist_ok=True)

    for name, df in aggregates.items():
        df.to_parquet(agg_dir / f"{name}.parquet", index=False)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input_csv", required=True)
    parser.add_argument("--output_dir", required=True)
    parser.add_argument("--author_batch_size", type=int, default=20)
    args = parser.parse_args()

    roster = pd.read_csv(args.input_csv)
    expected = {"name", "openalex_author_id"}
    missing = sorted(expected - set(roster.columns))
    if missing:
        raise ValueError(f"Input CSV missing required columns: {missing}")

    roster["openalex_author_id_short"] = roster["openalex_author_id"].map(normalise_openalex_author_id)
    roster_valid = roster.dropna(subset=["openalex_author_id_short"]).drop_duplicates("openalex_author_id_short").copy()

    print(f"Loaded roster rows: {len(roster):,}")
    print(f"Rows with usable OpenAlex author IDs: {len(roster_valid):,}")
    print(f"MAILTO={MAILTO}")
    print(f"THROTTLE_S={THROTTLE_S}")
    print(f"MAX_RETRIES={MAX_RETRIES}")

    session = requests.Session()
    session.headers.update({
        "User-Agent": f"openalex-dashboard-prep/1.0 ({MAILTO})" if MAILTO else "openalex-dashboard-prep/1.0"
    })

    author_ids = roster_valid["openalex_author_id_short"].tolist()

    author_records = fetch_authors(session, author_ids)

    raw_works = []
    for batch_num, batch_ids in enumerate(batched(author_ids, args.author_batch_size), start=1):
        batch_works = fetch_works_for_author_batch(session, batch_ids)
        raw_works.extend(batch_works)
        print(f"Fetched works batch {batch_num}: +{len(batch_works):,} raw rows (cumulative {len(raw_works):,})")

    people_df = build_people_table(roster, author_records)
    works_df, authorships_df, institutions_df, topics_long_df = build_long_tables(roster, raw_works, author_records)

    works_df = works_df.drop_duplicates(subset=["work_id"]).copy()
    authorships_df = authorships_df.drop_duplicates(
        subset=["work_id", "author_id_full", "author_id_short", "raw_author_name", "author_position"]
    ).copy()
    institutions_df = institutions_df.drop_duplicates(subset=["institution_id"]).copy()
    topics_long_df = topics_long_df.drop_duplicates(subset=["work_id", "topic_id"]).copy()

    aggregates = build_aggregates(works_df, authorships_df, topics_long_df)
    save_outputs(Path(args.output_dir), people_df, works_df, authorships_df, institutions_df, topics_long_df, aggregates)

    print("\nSaved outputs:")
    print(f"- {Path(args.output_dir) / 'people.parquet'}")
    print(f"- {Path(args.output_dir) / 'works.parquet'}")
    print(f"- {Path(args.output_dir) / 'authorships.parquet'}")
    print(f"- {Path(args.output_dir) / 'institutions.parquet'}")
    print(f"- {Path(args.output_dir) / 'topics_long.parquet'}")
    for name in aggregates:
        print(f"- {Path(args.output_dir) / 'aggregates' / (name + '.parquet')}")


if __name__ == "__main__":
    main()
