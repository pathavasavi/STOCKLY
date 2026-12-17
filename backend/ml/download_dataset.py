"""
Reproducible public retail dataset downloader & preprocessor for STOCKLY.

Dataset: UCI Machine Learning Repository — Online Retail (Dataset ID #352)
Source URL: https://archive.ics.uci.edu/dataset/352/online+retail
Direct Archive: https://archive.ics.uci.edu/static/public/352/online+retail.zip
DOI: https://doi.org/10.24432/C5BW33
License: CC BY 4.0

Raw files are stored under backend/ml/data/raw/ and processed daily demand panels
are stored separately under backend/ml/data/processed/ without ever mixing with
live STOCKLY POS transactions.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

import pandas as pd

ML_DIR = Path(__file__).resolve().parent
DATA_DIR = ML_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
MANIFEST_PATH = DATA_DIR / "dataset_manifest.json"

DATASET_NAME = "UCI Online Retail Dataset (ID #352)"
DATASET_SOURCE_URL = "https://archive.ics.uci.edu/dataset/352/online+retail"
DATASET_DOWNLOAD_URL = "https://archive.ics.uci.edu/static/public/352/online+retail.zip"
DATASET_DOI = "10.24432/C5BW33"
DATASET_LICENSE = "CC BY 4.0"

RAW_ZIP_PATH = RAW_DIR / "online_retail.zip"
RAW_XLSX_PATH = RAW_DIR / "Online Retail.xlsx"
PROCESSED_PANEL_PATH = PROCESSED_DIR / "daily_demand_panel.csv"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def download_and_preprocess(force: bool = False) -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    if force or not RAW_ZIP_PATH.exists():
        print(f"Downloading {DATASET_NAME} from {DATASET_DOWNLOAD_URL} ...")
        urllib.request.urlretrieve(DATASET_DOWNLOAD_URL, RAW_ZIP_PATH)

    if force or not RAW_XLSX_PATH.exists():
        print(f"Extracting {RAW_ZIP_PATH.name} ...")
        with zipfile.ZipFile(RAW_ZIP_PATH, "r") as zf:
            zf.extractall(RAW_DIR)

    if not RAW_XLSX_PATH.exists():
        xlsx_candidates = list(RAW_DIR.glob("*.xlsx"))
        if not xlsx_candidates:
            raise FileNotFoundError(f"No .xlsx file found in {RAW_DIR}")
        xlsx_path = xlsx_candidates[0]
    else:
        xlsx_path = RAW_XLSX_PATH

    print(f"Reading raw workbook {xlsx_path.name} ...")
    raw_df = pd.read_excel(xlsx_path, engine="openpyxl")
    raw_record_count = int(len(raw_df))
    raw_columns = [str(c) for c in raw_df.columns]

    # Clean transactional records:
    # 1. Remove cancellations (InvoiceNo starting with 'C') & missing StockCode/InvoiceDate
    # 2. Remove non-merchandise service codes & non-positive quantities/prices
    df = raw_df.copy()
    df["InvoiceNo"] = df["InvoiceNo"].astype(str).str.strip()
    df["StockCode"] = df["StockCode"].astype(str).str.strip()
    df["Country"] = df["Country"].astype(str).str.strip()
    df = df[~df["InvoiceNo"].str.startswith("C", na=False)]
    df = df[df["StockCode"].notna() & (df["StockCode"] != "") & (df["StockCode"] != "nan")]
    non_product_codes = {"POST", "D", "DOT", "M", "BANK CHARGES", "AMAZONFEE", "CRUK", "PADS", "B"}
    df = df[~df["StockCode"].str.upper().isin(non_product_codes)]
    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df["UnitPrice"] = pd.to_numeric(df["UnitPrice"], errors="coerce")
    df = df[(df["Quantity"] > 0) & (df["UnitPrice"] > 0)]
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], errors="coerce")
    df = df[df["InvoiceDate"].notna()]
    df["sale_date"] = df["InvoiceDate"].dt.date

    cleaned_record_count = int(len(df))

    # Select top 5 store/market regions (Country) and top 60 active SKUs by active sale days
    # so the processed daily panel is dense, realistic, and fast to train/evaluate cleanly.
    top_stores = df.groupby("Country")["Quantity"].sum().nlargest(5).index.tolist()
    df_stores = df[df["Country"].isin(top_stores)].copy()

    sku_stats = (
        df_stores.groupby(["Country", "StockCode"])["sale_date"]
        .nunique()
        .reset_index(name="active_days")
    )
    qualified_pairs = sku_stats[sku_stats["active_days"] >= 15].sort_values(
        ["Country", "active_days"], ascending=[True, False]
    )
    qualified_pairs = qualified_pairs.groupby("Country", as_index=False).head(40)

    df_sub = df_stores.merge(
        qualified_pairs[["Country", "StockCode"]],
        on=["Country", "StockCode"],
        how="inner",
    )

    daily_agg = (
        df_sub.groupby(["Country", "StockCode", "sale_date"], as_index=False)
        .agg(
            daily_qty=("Quantity", "sum"),
            avg_unit_price=("UnitPrice", "mean"),
        )
    )

    # Active store trading calendar (all dates where the store recorded any transaction)
    store_active_dates = (
        df_stores.groupby("Country")["sale_date"]
        .apply(lambda s: sorted(set(s)))
        .to_dict()
    )

    # Expand each (store, sku) over active store trading days in [first_sale_date .. last_sale_date]
    # Note: non-trading days (store closed) are NOT fabricated as 0s.
    panel_rows = []
    for (store, sku), grp in daily_agg.groupby(["Country", "StockCode"]):
        first_d = grp["sale_date"].min()
        last_d = grp["sale_date"].max()
        qty_map = dict(zip(grp["sale_date"], grp["daily_qty"]))
        price_val = round(float(grp["avg_unit_price"].median()), 2)
        for d in store_active_dates.get(store, []):
            if first_d <= d <= last_d:
                panel_rows.append(
                    {
                        "store": store,
                        "sku": sku,
                        "date": d.isoformat(),
                        "quantity": int(qty_map.get(d, 0)),
                        "unit_price": price_val,
                    }
                )

    panel_df = pd.DataFrame(panel_rows).sort_values(["date", "store", "sku"])
    panel_df.to_csv(PROCESSED_PANEL_PATH, index=False)

    manifest = {
        "dataset_name": DATASET_NAME,
        "source_url": DATASET_SOURCE_URL,
        "download_url": DATASET_DOWNLOAD_URL,
        "doi": DATASET_DOI,
        "license": DATASET_LICENSE,
        "raw_file": str(xlsx_path.relative_to(ML_DIR)),
        "raw_zip_sha256": _sha256(RAW_ZIP_PATH),
        "raw_record_count": raw_record_count,
        "cleaned_transaction_count": cleaned_record_count,
        "raw_columns": raw_columns,
        "processed_file": str(PROCESSED_PANEL_PATH.relative_to(ML_DIR)),
        "processed_columns": list(panel_df.columns),
        "processed_panel_rows": int(len(panel_df)),
        "store_count": int(panel_df["store"].nunique()),
        "stores": sorted(panel_df["store"].unique().tolist()),
        "sku_count": int(panel_df["sku"].nunique()),
        "series_count": int(panel_df.groupby(["store", "sku"]).ngroups),
        "date_min": str(panel_df["date"].min()),
        "date_max": str(panel_df["date"].max()),
        "preprocessing_steps": [
            "Removed cancelled invoices (InvoiceNo starting with 'C').",
            "Filtered out non-merchandise service codes (POST, D, DOT, M, BANK CHARGES, etc.) and non-positive Quantity or UnitPrice.",
            "Aggregated clean invoice lines to daily (Country store proxy, StockCode, sale_date) unit quantities.",
            "Selected top 5 active retail markets and up to 40 active SKUs per store (>=15 active sale days).",
            "Expanded each series across its store's actual operating calendar (missing store-closed days are not treated as zero demand).",
        ],
    }

    with MANIFEST_PATH.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(
        f"Processed {len(panel_df)} panel rows across {manifest['series_count']} store-SKU series "
        f"({manifest['date_min']} to {manifest['date_max']})."
    )
    return manifest


if __name__ == "__main__":
    download_and_preprocess()
