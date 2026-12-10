"""
GlobalMart - Làm sạch đơn hàng, tính doanh thu thuần và đối soát thanh toán.

Luồng xử lý:
  1. Đọc raw_data/ (orders_raw.csv, customers.csv, products.csv,
     blacklist_customers.txt, payment_events.jsonl).
  2. Chuẩn hoá dữ liệu (ID, đơn giá dạng "99,000" / "99000 VND", timestamp).
  3. Khử trùng lặp đơn hàng: mỗi order_id giữ bản ghi có order_timestamp mới nhất
     (bản ghi sau là cập nhật trạng thái của cùng một đơn).
  4. Loại đơn của khách hàng thuộc blacklist.
  5. Cách ly (quarantine) đơn có dữ liệu không hợp lệ: quantity <= 0,
     discount_pct ngoài [0, 1], đơn giá không đọc được, product_id không có trong danh mục.
  6. Doanh thu thuần = quantity * unit_price * (1 - discount_pct), chỉ tính đơn PAID hợp lệ.
  7. Đối soát với payment_events.jsonl và xuất báo cáo đơn bất thường.

Chạy:  python reconcile_orders.py [--raw-dir raw_data] [--out-dir output]
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger("reconcile")

AMOUNT_TOLERANCE_VND = 1  # chênh lệch do làm tròn được chấp nhận
VN_TZ = "Asia/Ho_Chi_Minh"


# --------------------------------------------------------------------------- #
# Đọc & chuẩn hoá
# --------------------------------------------------------------------------- #
def norm_id(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip().str.upper()


def parse_money(s: pd.Series) -> pd.Series:
    """'99,000' | ' 49000 ' | '2490000 VND' -> float. Không đọc được -> NaN."""
    cleaned = (
        s.astype(str)
        .str.upper()
        .str.replace("VND", "", regex=False)
        .str.replace(",", "", regex=False)
        .str.strip()
    )
    return pd.to_numeric(cleaned, errors="coerce")


def load_orders(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["_row"] = range(len(df))  # thứ tự trong file, dùng làm tie-breaker
    for c in ("order_id", "customer_id", "product_id", "status", "channel", "coupon_code"):
        df[c] = norm_id(df[c])
    df["quantity_num"] = pd.to_numeric(df["quantity"].str.strip(), errors="coerce")
    df["unit_price_num"] = parse_money(df["unit_price"])
    df["discount_num"] = pd.to_numeric(df["discount_pct"].str.strip(), errors="coerce")
    # order_timestamp không có múi giờ -> coi là giờ Việt Nam
    df["order_ts"] = pd.to_datetime(
        df["order_timestamp"].str.strip(), format="%Y-%m-%d %H:%M:%S", errors="coerce"
    ).dt.tz_localize(VN_TZ)
    return df


def load_blacklist(path: Path) -> set[str]:
    with path.open(encoding="utf-8-sig") as f:
        return {line.strip().upper() for line in f if line.strip()}


def load_payments(path: Path) -> tuple[pd.DataFrame, list[dict]]:
    records, corrupt = [], []
    with path.open(encoding="utf-8-sig") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    raise ValueError("not a JSON object")
                rec["_line"] = lineno
                records.append(rec)
            except (json.JSONDecodeError, ValueError) as exc:
                corrupt.append({"line": lineno, "error": str(exc), "raw": line[:200]})
    pay = pd.DataFrame(records)
    pay["order_id"] = norm_id(pay["order_id"])
    pay["payment_status"] = norm_id(pay["payment_status"])
    pay["paid_amount"] = pd.to_numeric(pay["paid_amount"], errors="coerce")
    pay["paid_at_ts"] = pd.to_datetime(pay["paid_at"], utc=True, errors="coerce", format="ISO8601")
    pay["raw_note"] = pay["raw_note"].fillna("").astype(str)
    pay["is_retry_dup"] = pay["raw_note"].str.upper().str.contains("RETRY") & pay[
        "raw_note"
    ].str.upper().str.contains("DUPLICATE")
    return pay, corrupt


# --------------------------------------------------------------------------- #
# Làm sạch đơn hàng
# --------------------------------------------------------------------------- #
def dedupe_orders(orders: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Giữ bản ghi mới nhất cho mỗi order_id. Trả về (deduped, removed)."""
    ordered = orders.sort_values(["order_id", "order_ts", "_row"], na_position="first")
    # thời điểm tạo đơn = timestamp sớm nhất (các bản ghi sau là cập nhật trạng thái)
    ordered["created_ts"] = ordered.groupby("order_id")["order_ts"].transform("min")
    keep_mask = ~ordered.duplicated("order_id", keep="last")
    return ordered[keep_mask].copy(), ordered[~keep_mask].copy()


def validation_issues(df: pd.DataFrame, product_ids: set[str]) -> pd.Series:
    """Danh sách lỗi dữ liệu (chuỗi, phân tách bằng ';') cho mỗi đơn; rỗng = hợp lệ."""
    checks = {
        "INVALID_QUANTITY": ~(df["quantity_num"] > 0),
        "INVALID_UNIT_PRICE": ~(df["unit_price_num"] > 0),
        "INVALID_DISCOUNT": ~df["discount_num"].between(0, 1),
        "UNKNOWN_PRODUCT": ~df["product_id"].isin(product_ids),
    }
    issues = pd.Series("", index=df.index)
    for name, mask in checks.items():
        issues = issues.where(~mask, issues + name + ";")
    return issues.str.rstrip(";")


# --------------------------------------------------------------------------- #
# Đối soát
# --------------------------------------------------------------------------- #
def add_anomaly(bucket: list, df: pd.DataFrame, atype: str, severity: str, detail) -> None:
    if df.empty:
        return
    out = pd.DataFrame(
        {
            "order_id": df["order_id"].values,
            "anomaly_type": atype,
            "severity": severity,
            "customer_id": df.get("customer_id", pd.Series([None] * len(df))).values,
            "order_status": df.get("status", pd.Series([None] * len(df))).values,
            "expected_net_amount": df.get("net_amount", pd.Series([None] * len(df))).values,
            "paid_amount": df.get("paid_amount", pd.Series([None] * len(df))).values,
            "detail": detail(df) if callable(detail) else detail,
        }
    )
    bucket.append(out)


def reconcile(orders_all: pd.DataFrame, pay: pd.DataFrame, corrupt: list[dict]) -> pd.DataFrame:
    """orders_all: đơn đã dedupe (gồm cả đơn bị loại, có cột excluded_reason)."""
    anomalies: list[pd.DataFrame] = []

    # 1. Sự kiện thanh toán trùng lặp (retry ghi nhận 2 lần cùng giao dịch)
    success = pay[pay["payment_status"] == "SUCCESS"]
    dup_key = ["order_id", "paid_amount", "paid_at"]
    dup_events = success[success.duplicated(dup_key, keep=False) | success["is_retry_dup"]]
    dup_summary = (
        dup_events.groupby("order_id")
        .agg(n_events=("event_id", "size"), event_ids=("event_id", ";".join),
             paid_amount=("paid_amount", "first"))
        .reset_index()
        .merge(orders_all[["order_id", "customer_id", "status", "net_amount"]], on="order_id", how="left")
    )
    add_anomaly(anomalies, dup_summary, "DUPLICATE_PAYMENT_EVENT", "HIGH",
                lambda d: "Thanh toán ghi nhận " + d["n_events"].astype(str)
                + " lần (" + d["event_ids"] + ") - nguy cơ trừ tiền 2 lần")

    # Tổng hợp 1 dòng / order: loại event retry trùng, cộng các event SUCCESS còn lại
    uniq = success[~success["is_retry_dup"]].drop_duplicates(dup_key)
    pay_by_order = (
        uniq.groupby("order_id")
        .agg(paid_amount=("paid_amount", "sum"), n_payments=("event_id", "size"),
             first_paid_at=("paid_at_ts", "min"), gateway=("gateway", "first"))
        .reset_index()
    )

    m = orders_all.merge(pay_by_order, on="order_id", how="outer", indicator=True)
    in_scope = m["excluded_reason"].eq("")

    # 2. Thanh toán cho order_id không tồn tại
    add_anomaly(anomalies, m[m["_merge"] == "right_only"], "PAYMENT_ORDER_NOT_FOUND", "HIGH",
                "Có thanh toán nhưng không có đơn hàng tương ứng")

    has_pay = m["_merge"] == "both"
    # 3. Đơn PAID (hợp lệ) nhưng không có thanh toán
    add_anomaly(anomalies, m[in_scope & (m["status"] == "PAID") & ~has_pay],
                "PAID_WITHOUT_PAYMENT", "HIGH", "Trạng thái PAID nhưng không có payment SUCCESS")

    # 4. Có thanh toán nhưng trạng thái đơn không phải PAID
    add_anomaly(anomalies, m[has_pay & (m["status"] != "PAID")], "PAYMENT_ON_NON_PAID_ORDER", "HIGH",
                lambda d: "Đơn ở trạng thái " + d["status"] + " nhưng có payment SUCCESS")

    # 5. Lệch số tiền
    both = m[in_scope & has_pay & (m["status"] == "PAID")].copy()
    diff = both["paid_amount"] - both["net_amount"]
    mism = both[diff.abs() > AMOUNT_TOLERANCE_VND].copy()
    mism["diff"] = (mism["paid_amount"] - mism["net_amount"]).round(0)
    gross = mism["quantity_num"] * mism["unit_price_num"]
    mism["discount_ignored"] = (mism["paid_amount"] - gross).abs() <= AMOUNT_TOLERANCE_VND
    add_anomaly(anomalies, mism, "AMOUNT_MISMATCH", "MEDIUM",
                lambda d: "Chênh lệch " + d["diff"].map("{:,.0f}".format) + " VND"
                + d["discount_ignored"].map({True: " (khách trả giá gốc, chưa áp chiết khấu)", False: ""}))

    # 6. Thời điểm thanh toán trước thời điểm đặt hàng
    now = pd.Timestamp.now(tz=VN_TZ)
    future_ts = m["order_ts"] > now
    early = both[(both["first_paid_at"] < both["created_ts"]) & ~(both["order_ts"] > now)]
    add_anomaly(anomalies, early, "PAID_BEFORE_ORDER", "LOW",
                lambda d: "paid_at " + d["first_paid_at"].dt.tz_convert(VN_TZ).astype(str)
                + " < thời điểm tạo đơn " + d["created_ts"].astype(str))

    # 7. Đơn bị loại khỏi doanh thu nhưng vẫn có tiền về
    excl_paid = m[~in_scope & has_pay & m["excluded_reason"].notna()]
    add_anomaly(anomalies, excl_paid, "PAYMENT_ON_EXCLUDED_ORDER", "MEDIUM",
                lambda d: "Đơn bị loại (" + d["excluded_reason"] + ") nhưng có payment SUCCESS")

    # 8. Chất lượng dữ liệu của đơn trong phạm vi
    add_anomaly(anomalies, m[in_scope & m["order_ts"].isna()], "INVALID_ORDER_TIMESTAMP", "LOW",
                lambda d: "order_timestamp không hợp lệ: " + d["order_timestamp"])
    add_anomaly(anomalies, m[in_scope & future_ts], "INVALID_ORDER_TIMESTAMP", "LOW",
                lambda d: "order_timestamp ở tương lai: " + d["order_timestamp"])
    add_anomaly(anomalies, m[in_scope & ~m["customer_known"].fillna(True).astype(bool)],
                "UNKNOWN_CUSTOMER", "LOW", "customer_id không có trong customers.csv")

    # 9. Dòng JSON hỏng trong payment_events
    if corrupt:
        cdf = pd.DataFrame(corrupt)
        cdf["order_id"] = cdf["raw"].str.extract(r'"order_id"\s*:\s*"([^"]+)"', expand=False)
        add_anomaly(anomalies, cdf, "CORRUPT_PAYMENT_EVENT", "MEDIUM",
                    lambda d: "Dòng " + d["line"].astype(str) + " không parse được JSON: " + d["raw"])

    report = pd.concat(anomalies, ignore_index=True)
    sev_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    return report.sort_values(
        ["severity", "anomaly_type", "order_id"], key=lambda s: s.map(sev_rank) if s.name == "severity" else s
    ).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def run(raw_dir: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    orders_raw = load_orders(raw_dir / "orders_raw.csv")
    customers = pd.read_csv(raw_dir / "customers.csv", dtype=str, keep_default_na=False)
    products = pd.read_csv(raw_dir / "products.csv", dtype=str, keep_default_na=False)
    blacklist = load_blacklist(raw_dir / "blacklist_customers.txt")
    pay, corrupt = load_payments(raw_dir / "payment_events.jsonl")
    customer_ids = set(norm_id(customers["customer_id"]))
    product_ids = set(norm_id(products["product_id"]))

    # Khử trùng lặp
    orders, dup_removed = dedupe_orders(orders_raw)

    # Gắn lý do loại trừ
    orders["is_blacklisted"] = orders["customer_id"].isin(blacklist)
    orders["customer_known"] = orders["customer_id"].isin(customer_ids)
    orders["data_issues"] = validation_issues(orders, product_ids)
    orders["excluded_reason"] = ""
    orders.loc[orders["data_issues"] != "", "excluded_reason"] = orders["data_issues"]
    orders.loc[orders["is_blacklisted"], "excluded_reason"] = "BLACKLISTED_CUSTOMER"

    orders["net_amount"] = (
        orders["quantity_num"] * orders["unit_price_num"] * (1 - orders["discount_num"])
    ).round(0)

    clean = orders[orders["excluded_reason"] == ""]
    paid = clean[clean["status"] == "PAID"]
    revenue = float(paid["net_amount"].sum())

    report = reconcile(orders, pay, corrupt)

    # Doanh thu đã đối soát: đơn PAID có tiền về khớp số tiền
    bad_paid_ids = set(
        report.loc[report["anomaly_type"].isin(["PAID_WITHOUT_PAYMENT", "AMOUNT_MISMATCH"]), "order_id"]
    )
    reconciled_revenue = float(paid.loc[~paid["order_id"].isin(bad_paid_ids), "net_amount"].sum())

    # Xuất file
    clean_cols = ["order_id", "customer_id", "product_id", "quantity_num", "unit_price_num",
                  "discount_num", "net_amount", "order_timestamp", "status", "channel", "coupon_code"]
    clean[clean_cols].rename(columns={"quantity_num": "quantity", "unit_price_num": "unit_price",
                                      "discount_num": "discount_pct"}).to_csv(
        out_dir / "clean_orders.csv", index=False, encoding="utf-8-sig")
    excluded = orders[orders["excluded_reason"] != ""]
    excluded[["order_id", "customer_id", "status", "excluded_reason", "quantity", "unit_price",
              "discount_pct"]].to_csv(out_dir / "excluded_orders.csv", index=False, encoding="utf-8-sig")
    report.to_csv(out_dir / "anomaly_report.csv", index=False, encoding="utf-8-sig")

    summary = {
        "input": {
            "order_rows": int(len(orders_raw)),
            "payment_events_parsed": int(len(pay)),
            "payment_events_corrupt": len(corrupt),
            "blacklist_size": len(blacklist),
        },
        "cleaning": {
            "duplicate_rows_removed": int(len(dup_removed)),
            "unique_orders": int(len(orders)),
            "excluded_blacklisted": int(orders["is_blacklisted"].sum()),
            "excluded_invalid_data": int(((orders["data_issues"] != "") & ~orders["is_blacklisted"]).sum()),
            "clean_orders": int(len(clean)),
        },
        "revenue": {
            "paid_orders": int(len(paid)),
            "net_revenue_vnd": revenue,
            "reconciled_net_revenue_vnd": reconciled_revenue,
            "unreconciled_vnd": revenue - reconciled_revenue,
            "formula": "sum(quantity * unit_price * (1 - discount_pct)) for status == PAID",
        },
        "anomalies": {
            "total_rows": int(len(report)),
            "by_type": report["anomaly_type"].value_counts().to_dict(),
            "by_severity": report["severity"].value_counts().to_dict(),
        },
        "outputs": [str(out_dir / f) for f in
                    ("clean_orders.csv", "excluded_orders.csv", "anomaly_report.csv", "summary.json")],
    }
    with (out_dir / "summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary


def main() -> None:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw-dir", type=Path, default=here / "raw_data")
    ap.add_argument("--out-dir", type=Path, default=here / "output")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    s = run(args.raw_dir, args.out_dir)
    c, r, a = s["cleaning"], s["revenue"], s["anomalies"]
    log.info("Đơn gốc: %d | trùng lặp loại bỏ: %d | đơn duy nhất: %d",
             s["input"]["order_rows"], c["duplicate_rows_removed"], c["unique_orders"])
    log.info("Loại blacklist: %d | loại dữ liệu lỗi: %d | đơn sạch: %d",
             c["excluded_blacklisted"], c["excluded_invalid_data"], c["clean_orders"])
    log.info("Đơn PAID: %d | Doanh thu thuần: %s VND | Đã đối soát khớp: %s VND",
             r["paid_orders"], f"{r['net_revenue_vnd']:,.0f}", f"{r['reconciled_net_revenue_vnd']:,.0f}")
    log.info("Bất thường: %d dòng", a["total_rows"])
    for k, v in a["by_type"].items():
        log.info("  - %-28s %d", k, v)
    log.info("Kết quả ghi tại: %s", args.out_dir)


if __name__ == "__main__":
    main()
