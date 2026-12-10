"""ETL đơn hàng GlobalMart: lọc blacklist, khử trùng lặp, tính doanh thu thuần
và đối soát với payment_events.jsonl.

Chạy:  python etl_orders.py [--raw raw_data] [--out out]

Dữ liệu thô trong raw_data/ không bị sửa. Mọi kết quả ghi đè vào thư mục --out,
nên chạy lại nhiều lần cho cùng kết quả.

Giả định:
- order_timestamp là giờ Việt Nam (Asia/Ho_Chi_Minh); paid_at có offset riêng.
- Doanh thu thuần = quantity * unit_price * (1 - discount_pct), chưa gồm thuế.
- Đơn trùng order_id: giữ bản có order_timestamp mới nhất (trạng thái cuối cùng).
- "Đã thanh toán" = status PAID sau khi khử trùng lặp.
"""

import argparse
import json
import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

log = logging.getLogger("etl_orders")

ORDER_TZ = "Asia/Ho_Chi_Minh"
AMOUNT_TOLERANCE_VND = 1  # chênh lệch nhỏ hơn mức này coi như khớp (làm tròn)


# --------------------------------------------------------------------------- #
# EXTRACT
# --------------------------------------------------------------------------- #
def read_payment_events(path):
    """Đọc JSONL từng dòng; dòng hỏng được giữ lại để kiểm tra, không bỏ qua."""
    good, bad = [], []
    with open(path, encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                good.append(json.loads(line))
            except json.JSONDecodeError as err:
                bad.append({"line_no": line_no, "error": str(err), "raw_line": line})
    return pd.DataFrame(good), pd.DataFrame(bad, columns=["line_no", "error", "raw_line"])


def extract(raw_dir):
    raw_dir = Path(raw_dir)
    orders = pd.read_csv(raw_dir / "orders_raw.csv", dtype=str, keep_default_na=False)
    customers = pd.read_csv(raw_dir / "customers.csv", dtype=str, keep_default_na=False)
    products = pd.read_csv(raw_dir / "products.csv", dtype=str, keep_default_na=False)
    blacklist_lines = (raw_dir / "blacklist_customers.txt").read_text(encoding="utf-8").splitlines()
    payments, bad_payments = read_payment_events(raw_dir / "payment_events.jsonl")

    log.info("Đọc: orders=%d, customers=%d, products=%d, blacklist=%d, payments=%d (hỏng %d)",
             len(orders), len(customers), len(products), len(blacklist_lines),
             len(payments), len(bad_payments))
    return {
        "orders": orders,
        "customers": customers,
        "products": products,
        "blacklist": blacklist_lines,
        "payments": payments,
        "bad_payments": bad_payments,
    }


# --------------------------------------------------------------------------- #
# TRANSFORM
# --------------------------------------------------------------------------- #
def normalize_id(series):
    return series.astype(str).str.strip().str.upper()


def clean_orders(orders, run_time):
    """Chuẩn hoá kiểu dữ liệu, tách dòng lỗi kèm lý do."""
    data = orders.copy()
    for col in ["order_id", "customer_id", "product_id", "status"]:
        data[col] = normalize_id(data[col])

    # "199,000" / "2490000 VND" -> 199000 / 2490000
    data["unit_price_vnd"] = pd.to_numeric(
        data["unit_price"].str.replace(r"[^\d]", "", regex=True), errors="coerce")
    data["quantity_num"] = pd.to_numeric(data["quantity"], errors="coerce")
    data["discount"] = pd.to_numeric(data["discount_pct"], errors="coerce")
    data["order_ts"] = pd.to_datetime(
        data["order_timestamp"], format="%Y-%m-%d %H:%M:%S", errors="coerce")

    reasons = pd.Series("", index=data.index)

    def flag(mask, reason):
        reasons[mask] = reasons[mask] + reason + ";"

    flag(data["order_id"].eq(""), "MISSING_ORDER_ID")
    flag(data["customer_id"].eq(""), "MISSING_CUSTOMER_ID")
    flag(data["unit_price_vnd"].isna() | (data["unit_price_vnd"] <= 0), "INVALID_UNIT_PRICE")
    flag(data["quantity_num"].isna() | (data["quantity_num"] <= 0), "INVALID_QUANTITY")
    flag(data["discount"].isna() | (data["discount"] < 0) | (data["discount"] > 1), "INVALID_DISCOUNT")
    flag(data["order_ts"].isna(), "INVALID_ORDER_TIMESTAMP")
    flag(data["order_ts"] > run_time, "FUTURE_ORDER_TIMESTAMP")

    is_bad = reasons.ne("")
    bad = orders[is_bad].assign(reject_reason=reasons[is_bad].str.rstrip(";"))
    good = data[~is_bad].copy()
    good["net_amount"] = (good["quantity_num"] * good["unit_price_vnd"]
                          * (1 - good["discount"])).round(0)
    good["gross_amount"] = good["quantity_num"] * good["unit_price_vnd"]
    return good, bad


def dedup_orders(orders):
    """Giữ bản ghi mới nhất cho mỗi order_id (trạng thái cuối cùng)."""
    ordered = orders.sort_values(["order_id", "order_ts"], kind="stable")
    latest = ordered.drop_duplicates(subset="order_id", keep="last")
    return latest, len(orders) - len(latest)


def clean_payments(payments):
    data = payments.copy()
    data["order_id"] = normalize_id(data["order_id"])
    data["payment_status"] = normalize_id(data["payment_status"])
    data["paid_amount"] = pd.to_numeric(data["paid_amount"], errors="coerce")
    data["paid_at_utc"] = pd.to_datetime(data["paid_at"], utc=True, format="ISO8601", errors="coerce")
    return data


def summarize_payments(payments):
    """Gộp sự kiện SUCCESS theo order_id. Sự kiện retry trùng không được cộng dồn."""
    success = payments[payments["payment_status"] == "SUCCESS"]
    # Sự kiện trùng event_id hoặc cùng (order_id, paid_amount, paid_at) là retry, chỉ tính 1 lần
    unique_success = success.drop_duplicates(subset=["order_id", "paid_amount", "paid_at_utc"])
    per_order = unique_success.groupby("order_id").agg(
        paid_amount=("paid_amount", "sum"),
        first_paid_at=("paid_at_utc", "min"),
        gateways=("gateway", lambda s: ",".join(sorted(set(s.astype(str))))),
    )
    per_order["event_count"] = success.groupby("order_id").size()
    per_order["event_ids"] = success.groupby("order_id")["event_id"].agg(",".join)
    return per_order.reset_index()


def build_anomalies(orders, pay_per_order, rejected, blacklisted, bad_payments, known_customers):
    """Mỗi dòng = một (order_id, loại bất thường)."""
    merged = orders.merge(pay_per_order, on="order_id", how="left")
    has_pay = merged["paid_amount"].notna()
    is_paid = merged["status"] == "PAID"
    rows = []

    def add(frame, anomaly, detail):
        for _, r in frame.iterrows():
            rows.append({
                "order_id": r.get("order_id", ""),
                "customer_id": r.get("customer_id", ""),
                "anomaly_type": anomaly,
                "order_status": r.get("status", ""),
                "net_amount": r.get("net_amount"),
                "paid_amount": r.get("paid_amount"),
                "difference": (r.get("paid_amount") - r.get("net_amount"))
                              if pd.notna(r.get("paid_amount")) and pd.notna(r.get("net_amount")) else None,
                "event_ids": r.get("event_ids", ""),
                "detail": detail(r) if callable(detail) else detail,
            })

    # 1. Đơn PAID nhưng không có giao dịch thanh toán thành công
    add(merged[is_paid & ~has_pay], "PAID_WITHOUT_PAYMENT",
        "Đơn PAID nhưng không có sự kiện SUCCESS trong payment_events")

    # 2. Có tiền về nhưng đơn không ở trạng thái PAID
    add(merged[~is_paid & has_pay], "PAYMENT_ON_UNPAID_ORDER",
        lambda r: f"Có thanh toán nhưng trạng thái đơn là {r['status']}")

    # 3. Số tiền lệch
    diff = (merged["paid_amount"] - merged["net_amount"]).abs()
    mismatch = merged[has_pay & (diff >= AMOUNT_TOLERANCE_VND)]
    add(mismatch, "AMOUNT_MISMATCH",
        lambda r: "Thu theo giá gốc, chưa trừ chiết khấu"
        if abs(r["paid_amount"] - r["gross_amount"]) < AMOUNT_TOLERANCE_VND
        else "Số tiền thanh toán khác doanh thu thuần")

    # 4. Nhiều sự kiện thanh toán cho cùng một đơn
    add(merged[merged["event_count"] > 1], "DUPLICATE_PAYMENT_EVENT",
        lambda r: f"{int(r['event_count'])} sự kiện SUCCESS cho cùng đơn (retry)")

    # 5. Thanh toán trước thời điểm đặt hàng
    order_ts_utc = merged["order_ts"].dt.tz_localize(ORDER_TZ).dt.tz_convert("UTC")
    add(merged[has_pay & (merged["first_paid_at"] < order_ts_utc)], "PAID_BEFORE_ORDER",
        lambda r: f"order_timestamp={r['order_timestamp']} (giờ VN), paid_at={r['first_paid_at']}")

    # 6. Khách hàng không có trong customers.csv
    add(merged[~merged["customer_id"].isin(known_customers)], "UNKNOWN_CUSTOMER",
        "customer_id không tồn tại trong customers.csv")

    # 7. Thanh toán không gắn được với đơn hợp lệ (đơn bị cách ly / không tồn tại)
    reject_reason = (rejected.assign(order_id=normalize_id(rejected["order_id"]))
                     .groupby("order_id")["reject_reason"].first())
    blacklisted_ids = set(blacklisted["order_id"])
    orphan = pay_per_order[~pay_per_order["order_id"].isin(orders["order_id"])]
    orphan_not_bl = orphan[~orphan["order_id"].isin(blacklisted_ids)]
    add(orphan_not_bl, "PAYMENT_WITHOUT_VALID_ORDER",
        lambda r: f"Đơn bị cách ly: {reject_reason[r['order_id']]}"
        if r["order_id"] in reject_reason.index else "order_id không có trong orders_raw.csv")

    # 8. Khách blacklist nhưng vẫn có tiền về (đã loại khỏi doanh thu, cần rà soát)
    bl_paid = blacklisted.merge(pay_per_order, on="order_id", how="inner")
    add(bl_paid, "BLACKLIST_CUSTOMER_PAID",
        "Khách thuộc blacklist có giao dịch thành công; đã loại khỏi doanh thu")

    # 9. Sự kiện thanh toán hỏng, không đọc được
    for _, r in bad_payments.iterrows():
        rows.append({"order_id": "", "customer_id": "", "anomaly_type": "CORRUPTED_PAYMENT_EVENT",
                     "order_status": "", "net_amount": None, "paid_amount": None,
                     "difference": None, "event_ids": "",
                     "detail": f"Dòng {r['line_no']}: {r['raw_line'][:120]}"})

    columns = ["order_id", "customer_id", "anomaly_type", "order_status", "net_amount",
               "paid_amount", "difference", "event_ids", "detail"]
    return pd.DataFrame(rows, columns=columns).sort_values(["anomaly_type", "order_id"])


def transform(raw, run_time):
    blacklist = {c.strip().upper() for c in raw["blacklist"] if c.strip()}
    known_customers = set(normalize_id(raw["customers"]["customer_id"]))

    valid, rejected = clean_orders(raw["orders"], run_time)
    deduped, dup_removed = dedup_orders(valid)

    is_bl = deduped["customer_id"].isin(blacklist)
    blacklisted = deduped[is_bl]
    orders = deduped[~is_bl]

    payments = clean_payments(raw["payments"])
    pay_per_order = summarize_payments(payments)

    anomalies = build_anomalies(orders, pay_per_order, rejected, blacklisted,
                                raw["bad_payments"], known_customers)

    paid = orders[orders["status"] == "PAID"]
    paid_with_pay = paid.merge(pay_per_order, on="order_id", how="inner")
    summary = {
        "run_time": run_time.isoformat(),
        "row_counts": {
            "orders_raw": len(raw["orders"]),
            "orders_rejected": len(rejected),
            "orders_valid": len(valid),
            "duplicate_rows_removed": dup_removed,
            "orders_unique": len(deduped),
            "orders_blacklisted": len(blacklisted),
            "orders_clean": len(orders),
            "payment_events_raw": len(raw["payments"]) + len(raw["bad_payments"]),
            "payment_events_corrupted": len(raw["bad_payments"]),
            "orders_with_payment": len(pay_per_order),
        },
        "orders_by_status": orders["status"].value_counts().to_dict(),
        "revenue_vnd": {
            "net_revenue_paid_orders": float(paid["net_amount"].sum()),
            "paid_orders": len(paid),
            "net_revenue_paid_and_reconciled": float(paid_with_pay["net_amount"].sum()),
            "cash_received_for_paid_orders": float(paid_with_pay["paid_amount"].sum()),
        },
        "anomalies_by_type": anomalies["anomaly_type"].value_counts().to_dict(),
    }

    # Đối chiếu số dòng: raw = rejected + valid; valid = unique + dup; unique = blacklisted + clean
    rc = summary["row_counts"]
    assert rc["orders_raw"] == rc["orders_rejected"] + rc["orders_valid"]
    assert rc["orders_valid"] == rc["orders_unique"] + rc["duplicate_rows_removed"]
    assert rc["orders_unique"] == rc["orders_blacklisted"] + rc["orders_clean"]

    output_cols = ["order_id", "customer_id", "product_id", "quantity_num", "unit_price_vnd",
                   "discount", "gross_amount", "net_amount", "order_timestamp", "status",
                   "channel", "coupon_code"]
    return {
        "clean_orders": orders[output_cols].sort_values("order_id"),
        "rejected_orders": rejected,
        "blacklisted_orders": blacklisted[output_cols].sort_values("order_id"),
        "bad_payment_events": raw["bad_payments"],
        "anomalies": anomalies,
        "summary": summary,
    }


# --------------------------------------------------------------------------- #
# LOAD
# --------------------------------------------------------------------------- #
def load(result, out_dir):
    """Ghi đè toàn bộ file đầu ra, chạy lại an toàn."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ["clean_orders", "rejected_orders", "blacklisted_orders",
                 "bad_payment_events", "anomalies"]:
        # utf-8-sig để Excel đọc đúng tiếng Việt
        result[name].to_csv(out_dir / f"{name}.csv", index=False, encoding="utf-8-sig")
    with open(out_dir / "summary.json", "w", encoding="utf-8") as f:
        json.dump(result["summary"], f, ensure_ascii=False, indent=2, default=int)
    log.info("Đã ghi kết quả vào %s", out_dir.resolve())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", default="raw_data", help="Thư mục dữ liệu thô")
    parser.add_argument("--out", default="out", help="Thư mục kết quả")
    parser.add_argument("--run-time", default=None,
                        help="Mốc thời gian chạy (YYYY-MM-DD), đơn sau mốc này bị coi là ngày tương lai")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_time = pd.Timestamp(args.run_time) if args.run_time else pd.Timestamp(datetime.now())

    raw = extract(args.raw)
    result = transform(raw, run_time)
    load(result, args.out)

    s = result["summary"]
    print(json.dumps({k: s[k] for k in ["row_counts", "revenue_vnd", "anomalies_by_type"]},
                     ensure_ascii=False, indent=2, default=int))


if __name__ == "__main__":
    main()
