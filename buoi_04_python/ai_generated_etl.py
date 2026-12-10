"""
GlobalMart ETL - ban da kiem dinh va sua loi (Buoi 04).
Chay:  python ai_generated_etl_fixed.py [--raw-dir raw_data] [--out-dir .]

Cac loi da sua so voi ban AI mac dinh:
  1. bool('false') luon True            -> so sanh chuoi tuong minh
  2. gia 1,250,000 / 149000 VND -> 0.0  -> lam sach roi moi ep int, loi thi vao Quarantine
  3. discount > 1, qty <= 0 khong chan  -> kiem tra bien, dua vao Quarantine
  4. giu ban ghi dau tien               -> giu ban ghi co order_timestamp moi nhat
  5. blacklist la list O(N x M)         -> set O(1)
  6. dict ghi de giao dich              -> gom bang defaultdict(list)
  7. except: continue nuot loi          -> dem va luu so dong JSON hong
  8. float cong don tien                -> int / Decimal
"""
import argparse
import csv
import json
import os
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

MAX_VALID_DATE = datetime(2026, 12, 31, 23, 59, 59)
VN_TZ          = timezone(timedelta(hours=7))

# Khoa thanh pho sau khi strip().lower() -> ten chuan
CITY_ALIAS = {
    "tp hcm"      : "TP HCM",
    "hcm"         : "TP HCM",
    "ho chi minh" : "TP HCM",
    "ha noi"      : "Ha Noi",
    "hanoi"       : "Ha Noi",
    "da nang"     : "Da Nang",
}

QUARANTINE_LABELS = [
    ("orphan_customer_id"   , "Ma khach hang khong co trong customers.csv"),
    ("blacklisted_customer" , "Khach hang nam trong blacklist"),
    ("invalid_or_future_date", "Ngay khong ton tai hoac sau 2026-12-31"),
    ("invalid_quantity"     , "So luong khong phai so nguyen duong"),
    ("invalid_discount"     , "Chiet khau ngoai doan [0, 1]"),
    ("invalid_price"        , "Gia khong doc duoc"),
]


# ---------------------------------------------------------------- ham nho
def parse_bool_strict(value):
    return value.strip().lower() == "true"


def parse_price_vnd(value):
    cleaned = value.replace(",", "").replace("VND", "").strip()
    if not cleaned.isdigit():
        raise ValueError(f"Gia loi: {value!r}")
    return int(cleaned)


def calc_net_vnd(qty, price, disc):
    net = Decimal(qty) * Decimal(price) * (Decimal("1") - disc)
    return int(net.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def normalize_city(value):
    key = value.strip().lower()
    if key in CITY_ALIAS:
        return CITY_ALIAS[key]
    return key.title()


def parse_order_ts(value):
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def parse_paid_at(value):
    """Tra ve (thoi diem theo UTC+7, co phai hau to Z hay khong). Loi -> (None, False)."""
    is_utc = value.endswith("Z")
    text   = value
    if is_utc:
        text = value[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None, False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=VN_TZ)
    return moment.astimezone(VN_TZ), is_utc


# ---------------------------------------------------------------- doc du lieu
def load_blacklist(path):
    result = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            cid = line.strip()
            if cid != "":
                result.add(cid)
    return result


def load_customers(path):
    result = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            result[row["customer_id"].strip()] = normalize_city(row["city"])
    return result


def count_active_products(path):
    active = 0
    total  = 0
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            total += 1
            if parse_bool_strict(row["is_active"]):
                active += 1
    return active, total


def load_latest_orders(path):
    """Last-Write-Wins: moi order_id giu ban ghi co order_timestamp moi nhat."""
    latest = {}
    total  = 0
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            total += 1
            oid = row["order_id"].strip()
            old = latest.get(oid)
            if old is None:
                latest[oid] = row
            elif row["order_timestamp"].strip() > old["order_timestamp"].strip():
                # dinh dang YYYY-MM-DD HH:MM:SS co dinh nen so sanh chuoi dung thu tu thoi gian
                latest[oid] = row
    return latest, total


def validate_order(row, customer_city, blacklist):
    """Tra ve (ly_do_loi hoac None, don_da_lam_sach hoac None)."""
    cid = row["customer_id"].strip()
    if cid not in customer_city:
        return "orphan_customer_id", None
    if cid in blacklist:
        return "blacklisted_customer", None

    ts = parse_order_ts(row["order_timestamp"])
    if ts is None or ts > MAX_VALID_DATE:
        return "invalid_or_future_date", None

    try:
        qty = int(row["quantity"])
    except ValueError:
        return "invalid_quantity", None
    if qty <= 0:
        return "invalid_quantity", None

    try:
        disc = Decimal(row["discount_pct"].strip())
    except InvalidOperation:
        return "invalid_discount", None
    if not (Decimal("0") <= disc <= Decimal("1")):
        return "invalid_discount", None

    try:
        price = parse_price_vnd(row["unit_price"])
    except ValueError:
        return "invalid_price", None

    order = {
        "order_id" : row["order_id"].strip(),
        "city"     : customer_city[cid],
        "status"   : row["status"].strip().upper(),
        "net_vnd"  : calc_net_vnd(qty, price, disc),
    }
    return None, order


def read_payments(path):
    """Doc streaming tung dong; dong JSON hong duoc dem va luu lai, khong lam sap chuong trinh."""
    success   = defaultdict(list)
    stats     = {"lines": 0, "bad_json": 0, "utc_z": 0}
    bad_lines = []
    with open(path, encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if line == "":
                continue
            stats["lines"] += 1
            try:
                event  = json.loads(line)
                oid    = event["order_id"]
                status = event["payment_status"]
                amount = int(event["paid_amount"])
            except (ValueError, KeyError, TypeError):
                stats["bad_json"] += 1
                bad_lines.append(line_no)
                continue
            if str(event.get("paid_at", "")).endswith("Z"):
                stats["utc_z"] += 1
            if status == "SUCCESS":
                success[oid].append(amount)
    return success, stats, bad_lines


# ---------------------------------------------------------------- chuong trinh chinh
def main():
    parser = argparse.ArgumentParser()
    here   = os.path.dirname(os.path.abspath(__file__))
    parser.add_argument("--raw-dir", default=os.path.join(here, "raw_data"))
    parser.add_argument("--out-dir", default=here)
    args = parser.parse_args()

    start = time.perf_counter()

    blacklist                    = load_blacklist(os.path.join(args.raw_dir, "blacklist_customers.txt"))
    customer_city                = load_customers(os.path.join(args.raw_dir, "customers.csv"))
    active_products, all_product = count_active_products(os.path.join(args.raw_dir, "products.csv"))
    latest, raw_rows             = load_latest_orders(os.path.join(args.raw_dir, "orders_raw.csv"))

    # Kiem dinh tung don duy nhat, don loi dua vao Quarantine kem ly do
    valid_orders = []
    quarantine   = defaultdict(int)
    quarantined  = []
    for oid, row in latest.items():
        reason, order = validate_order(row, customer_city, blacklist)
        if reason is not None:
            quarantine[reason] += 1
            quarantined.append((oid, row["customer_id"], reason))
        else:
            valid_orders.append(order)

    paid_orders   = {}
    city_revenue  = defaultdict(int)
    total_revenue = 0
    for order in valid_orders:
        if order["status"] != "PAID":
            continue
        paid_orders[order["order_id"]] = order["net_vnd"]
        city_revenue[order["city"]]   += order["net_vnd"]
        total_revenue                 += order["net_vnd"]

    # Doi soat thanh toan
    success, pay_stats, bad_lines = read_payments(os.path.join(args.raw_dir, "payment_events.jsonl"))
    missing  = 0
    double   = 0
    mismatch = 0
    for oid, net in paid_orders.items():
        amounts = success.get(oid)
        if amounts is None:
            missing += 1
        elif len(amounts) >= 2:
            double += 1
        elif amounts[0] != net:
            mismatch += 1

    top5    = sorted(city_revenue.items(), key=lambda item: item[1], reverse=True)[:5]
    elapsed = time.perf_counter() - start

    # Ghi tep Quarantine de kiem toan
    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "quarantine_orders.csv"), "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["order_id", "customer_id", "reason"])
        writer.writerows(quarantined)

    # In bao cao bang f-string
    quarantine_total = sum(quarantine.values())
    lines = []
    lines.append("===== BAO CAO DOI SOAT GLOBALMART (DA KIEM DINH) =====")
    lines.append(f"San pham dang ban        : {active_products:,}/{all_product:,}")
    lines.append(f"Dong don goc             : {raw_rows:,}")
    lines.append(f"Don duy nhat             : {len(latest):,}")
    lines.append(f"Tong don PAID hop le     : {len(paid_orders):,}")
    lines.append(f"Tong doanh thu thuan     : {total_revenue:,} VND")
    lines.append("")
    lines.append("--- Top 5 thanh pho (da chuan hoa) ---")
    lines.append(f"{'Thanh pho':<20} | {'Doanh thu (VND)':>18}")
    for city, revenue in top5:
        lines.append(f"{city:<20} | {revenue:>18,}")
    lines.append("")
    lines.append("--- Phan loai Quarantine ---")
    lines.append(f"{'Nhom loi':<24} | {'So don':>8} | Mo ta")
    for key, description in QUARANTINE_LABELS:
        lines.append(f"{key:<24} | {quarantine[key]:>8,} | {description}")
    lines.append(f"{'TONG':<24} | {quarantine_total:>8,} |")
    lines.append(f"Kiem tra bao toan so dong: {len(valid_orders):,} hop le + {quarantine_total:,} Quarantine = {len(valid_orders) + quarantine_total:,} (don duy nhat {len(latest):,})")
    lines.append("")
    lines.append("--- Doi soat thanh toan ---")
    lines.append(f"Missing Payment          : {missing:,}")
    lines.append(f"Double Charge            : {double:,}")
    lines.append(f"Amount Mismatch          : {mismatch:,}")
    lines.append(f"Dong JSON hong           : {pay_stats['bad_json']:,}")
    lines.append(f"Su kien UTC (Z) -> UTC+7 : {pay_stats['utc_z']:,}")
    lines.append("")
    lines.append(f"Thoi gian chay: {elapsed:.4f} giay")

    report = "\n".join(lines)
    print(report)
    with open(os.path.join(args.out_dir, "report_fixed.txt"), "w", encoding="utf-8") as f:
        f.write(report + "\n")


if __name__ == "__main__":
    main()
