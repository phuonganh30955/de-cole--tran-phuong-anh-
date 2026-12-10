"""
GlobalMart ETL - ban viet nhanh theo yeu cau bai tap chuan bi Buoi 04.
Doc raw_data/, tinh doanh thu thuan, Top 5 thanh pho, doi soat thanh toan, do thoi gian chay.
"""
import csv
import json
import os
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR  = os.path.join(BASE_DIR, "raw_data")


def to_float(value):
    try:
        return float(value)
    except ValueError:
        return 0.0


def main():
    start = time.perf_counter()

    # 1. Doc blacklist
    blacklist = []
    with open(os.path.join(RAW_DIR, "blacklist_customers.txt"), encoding="utf-8") as f:
        for line in f:
            blacklist.append(line.strip())

    # 2. Doc san pham dang ban
    active_products = {}
    with open(os.path.join(RAW_DIR, "products.csv"), encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if bool(row["is_active"]):
                active_products[row["product_id"]] = row["category"]

    # 3. Doc khach hang
    customer_city = {}
    with open(os.path.join(RAW_DIR, "customers.csv"), encoding="utf-8") as f:
        for row in csv.DictReader(f):
            customer_city[row["customer_id"]] = row["city"]

    # 4. Doc don hang, khu trung lap theo order_id (giu ban ghi dau tien)
    seen_ids = set()
    orders   = []
    with open(os.path.join(RAW_DIR, "orders_raw.csv"), encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["order_id"] in seen_ids:
                continue
            seen_ids.add(row["order_id"])
            orders.append(row)

    # 5. Loc don PAID, bo blacklist, tinh doanh thu thuan
    paid_orders    = {}
    city_revenue   = {}
    total_revenue  = 0.0
    for row in orders:
        if row["status"] != "PAID":
            continue
        if row["customer_id"] in blacklist:
            continue
        if row["product_id"] not in active_products:
            continue
        price   = to_float(row["unit_price"])
        qty     = int(row["quantity"])
        disc    = float(row["discount_pct"])
        net     = qty * price * (1 - disc)
        paid_orders[row["order_id"]] = net
        total_revenue += net
        city = customer_city.get(row["customer_id"], "Unknown")
        city_revenue[city] = city_revenue.get(city, 0.0) + net

    # 6. Doc su kien thanh toan
    paid_in_gateway = {}
    with open(os.path.join(RAW_DIR, "payment_events.jsonl"), encoding="utf-8") as f:
        for line in f:
            try:
                event = json.loads(line)
            except Exception:
                continue
            if event["payment_status"] == "SUCCESS":
                paid_in_gateway[event["order_id"]] = event["paid_amount"]

    # 7. Doi soat
    missing_payment = []
    amount_mismatch = []
    for order_id, net in paid_orders.items():
        if order_id not in paid_in_gateway:
            missing_payment.append(order_id)
        elif abs(paid_in_gateway[order_id] - net) > 1:
            amount_mismatch.append(order_id)

    # 8. Top 5 thanh pho
    top5 = sorted(city_revenue.items(), key=lambda x: x[1], reverse=True)[:5]

    elapsed = time.perf_counter() - start

    lines = []
    lines.append("===== BAO CAO GLOBALMART =====")
    lines.append(f"San pham dang ban: {len(active_products)}/2000")
    lines.append(f"Don hang goc: {len(seen_ids)} don duy nhat")
    lines.append(f"Tong so don PAID hop le: {len(paid_orders)}")
    lines.append(f"Tong doanh thu thuan: {total_revenue:,.0f} VND")
    lines.append("Top 5 thanh pho:")
    for city, revenue in top5:
        lines.append(f"  {city}: {revenue:,.0f} VND")
    lines.append(f"Don PAID thieu thanh toan: {len(missing_payment)}")
    lines.append(f"Don lech so tien: {len(amount_mismatch)}")
    lines.append(f"Thoi gian chay: {elapsed:.4f} giay")

    report = "\n".join(lines)
    print(report)
    with open(os.path.join(BASE_DIR, "ai_report.txt"), "w", encoding="utf-8") as f:
        f.write(report + "\n")


if __name__ == "__main__":
    main()
