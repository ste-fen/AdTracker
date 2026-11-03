from config import GOOGLE_BIGQUERY_SERVICE_ACCOUNT_FILE
from google.cloud import bigquery
import os

def query_google_ad_library_batch(searches, max_results=500, country_code=None):
    """Query BigQuery once for all searches and return a list of result lists (same order as searches).

    BigQuery bills by scanned bytes and the public table has no partitioning/clustering,
    so every query scans the full table. Bundling all terms into one query means the
    table is scanned only once per run instead of once per term.

    searches: list of dicts with keys "term", "min_date", "max_date".
    """
    if not searches:
        return []

    max_results = int(max_results) if max_results else 500
    country_code = country_code or "AT"
    # Optional fallback for local development with a service account key file.
    credentials_path = GOOGLE_BIGQUERY_SERVICE_ACCOUNT_FILE
    if credentials_path:
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = credentials_path

    # If no file is provided, BigQuery client uses ADC (recommended for Cloud Run).
    client = bigquery.Client()

    query = """
SELECT 
    searches.search_index,

    -- Fields from creative_stats
    creative_stats.advertiser_id,
    creative_stats.creative_id,
    creative_stats.creative_page_url,
    creative_stats.ad_format_type,
    creative_stats.advertiser_disclosed_name,
    creative_stats.advertiser_legal_name,
    creative_stats.advertiser_location,
    creative_stats.advertiser_verification_status,

    -- Fields from region_stats (unnested)
    region_stats.region_code,
    region_stats.first_shown,
    region_stats.last_shown,
    region_stats.times_shown_end_date,
    region_stats.times_shown_lower_bound,
    region_stats.times_shown_upper_bound,
    region_stats.times_shown_start_date,
    region_stats.times_shown_availability_date,

    -- Fields from audience_selection_approach_info (unnested)
    audience_selection_approach_info.demographic_info,
    audience_selection_approach_info.geo_location,
    audience_selection_approach_info.contextual_signals,
    audience_selection_approach_info.customer_lists,
    audience_selection_approach_info.topics_of_interest
FROM 
    `bigquery-public-data.google_ads_transparency_center.creative_stats` AS creative_stats,
    UNNEST(creative_stats.region_stats) AS region_stats
JOIN 
    UNNEST(@searches) AS searches
ON 
    (
        LOWER(creative_stats.advertiser_disclosed_name) LIKE CONCAT("%", searches.term, "%") OR
        LOWER(creative_stats.advertiser_legal_name) LIKE CONCAT("%", searches.term, "%")
    )
    AND DATE(region_stats.first_shown) >= searches.min_date
    AND DATE(region_stats.last_shown) <= searches.max_date
WHERE 
    region_stats.region_code = @country_code
QUALIFY ROW_NUMBER() OVER (PARTITION BY searches.search_index) <= @max_results
    """

    search_params = [
        bigquery.StructQueryParameter(
            None,
            bigquery.ScalarQueryParameter("search_index", "INT64", index),
            bigquery.ScalarQueryParameter("term", "STRING", search["term"].strip().lower()),
            bigquery.ScalarQueryParameter("min_date", "DATE", search["min_date"]),
            bigquery.ScalarQueryParameter("max_date", "DATE", search["max_date"]),
        )
        for index, search in enumerate(searches)
    ]
    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ArrayQueryParameter("searches", "STRUCT", search_params),
            bigquery.ScalarQueryParameter("country_code", "STRING", country_code),
            bigquery.ScalarQueryParameter("max_results", "INT64", max_results),
        ]
    )

    # Run the query and wait for it to finish
    query_job = client.query(query, job_config=job_config)
    results = query_job.result()

    # Group rows by the search they belong to
    rows_per_search = [[] for _ in searches]
    for row in results:
        row = dict(row)
        rows_per_search[row.pop("search_index")].append(row)

    return rows_per_search
