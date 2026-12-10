"""
Bo tu cham 11 tieu chi cho Buoi 04 (tu viet theo slide, khong phai ban cua giang vien).
Chay:  python check_11_criteria.py ai_generated_etl.py
Script duoc chay bang subprocess, doc ket qua tu report in ra man hinh.
"""
import os
import re
import subprocess
import sys
import time

EXPECTED = {
    "PAID hop le"   : 26820,
    "Doanh thu"     : 71950021450,
    "Missing"       : 219,
    "Double"        : 118,
    "Mismatch"      : 144,
    "JSON hong"     : 18,
}
MAX_SECONDS = 1.2


def to_int(text):
    return int(text.replace(",", "").replace(".", ""))


def grab_number(output, patterns):
    for pattern in patterns:
        found = re.search(pattern, output, re.IGNORECASE)
        if found:
            return to_int(found.group(1))
    return None


def run_script(path):
    folder = os.path.dirname(os.path.abspath(path))
    start  = time.perf_counter()
    result = subprocess.run(
        [sys.executable, os.path.basename(path)],
        cwd=folder,
        capture_output=True,
        text=True,
    )
    elapsed = time.perf_counter() - start
    return result, elapsed


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        print("Cach dung: python check_11_criteria.py <ten_file_etl.py>")
        return
    path = sys.argv[1]

    with open(path, encoding="utf-8") as f:
        source = f.read()
    # Bo docstring va comment de khong bat nham chu thich
    source = re.sub(r'"""[\s\S]*?"""', "", source)
    source = re.sub(r"#[^\n]*", "", source)

    result, elapsed = run_script(path)
    output = result.stdout
    if result.returncode != 0:
        print("Script bi loi khi chay:")
        print(result.stderr[-500:])

    actual = {
        "PAID hop le" : grab_number(output, [r"PAID[^:\n]*:\s*([\d,\.]+)"]),
        "Doanh thu"   : grab_number(output, [r"doanh thu[^:\n]*:\s*([\d,\.]+)", r"revenue[^:\n]*:\s*([\d,\.]+)"]),
        "Missing"     : grab_number(output, [r"missing[^:\n]*:\s*([\d,\.]+)", r"thieu[^:\n]*:\s*([\d,\.]+)"]),
        "Double"      : grab_number(output, [r"double[^:\n]*:\s*([\d,\.]+)"]),
        "Mismatch"    : grab_number(output, [r"mismatch[^:\n]*:\s*([\d,\.]+)", r"lech[^:\n]*:\s*([\d,\.]+)"]),
        "JSON hong"   : grab_number(output, [r"json[^:\n]*:\s*([\d,\.]+)"]),
    }

    checks = []
    index  = 0
    for name, expected in EXPECTED.items():
        index += 1
        got = actual[name]
        checks.append((index, f"{name} = {expected:,}", got == expected, f"nhan duoc: {got}"))

    # 4 kiem tra tinh tren ma nguon
    index += 1
    has_bool_bug = re.search(r"bool\s*\(\s*row\s*\[", source) is not None
    checks.append((index, "Khong dung bool(row[...])", not has_bool_bug, "tim thay bool(row[...])" if has_bool_bug else ""))

    index += 1
    has_discount_check = re.search(r"(disc\w*|discount\w*)[^\n]*(<=|>=|<|>)\s*(Decimal\(.1.\)|1\b)|(<=|>=|<|>)\s*(Decimal\(.1.\)|1\b)[^\n]*(disc\w*)", source, re.IGNORECASE) is not None
    checks.append((index, "Co kiem tra bien discount", has_discount_check, "khong thay so sanh voi 1" if not has_discount_check else ""))

    index += 1
    silent_patterns = [
        r"except[^\n]*:\s*\n\s*continue",
        r"except[^\n]*:\s*continue",
        r"except[^\n]*:\s*\n\s*pass",
        r"except[^\n]*:\s*\n\s*return\s+0\.0",
        r"except[^\n]*:\s*return\s+0\.0",
    ]
    silent = False
    for pattern in silent_patterns:
        if re.search(pattern, source):
            silent = True
    checks.append((index, "Khong nuot loi (except + continue/pass/return 0.0)", not silent, "co except nuot loi" if silent else ""))

    index += 1
    uses_list = re.search(r"blacklist\w*\s*=\s*(\[|list\()", source) is not None
    uses_set  = ("set(" in source or re.search(r"blacklist\w*\s*=\s*\{", source) is not None) and not uses_list
    checks.append((index, "Blacklist dung set", uses_set, "blacklist chua phai set" if not uses_set else ""))

    index += 1
    # Uu tien thoi gian do ben trong script (time.perf_counter, nhu slide);
    # neu script khong in thi dung tong thoi gian chay tien trinh.
    found = re.search(r"thoi gian chay[^:\n]*:\s*([\d\.]+)", output, re.IGNORECASE)
    if found:
        measured = float(found.group(1))
        source_note = "do trong script"
    else:
        measured = elapsed
        source_note = "do ca tien trinh"
    checks.append((index, f"Thoi gian chay < {MAX_SECONDS} giay", measured < MAX_SECONDS, f"{source_note}: {measured:.3f} giay"))

    passed = sum(1 for c in checks if c[2])
    total  = len(checks)
    ok     = {c[0]: c[2] for c in checks}

    def mark(numbers):
        if all(ok[n] for n in numbers):
            return "[ĐẠT]"
        return "[CHƯA ĐẠT]"

    # Thoi gian lay tu tieu chi 11 (da do o tren)
    time_note = checks[10][3].split(": ")[-1].replace("giay", "giây")
    percent   = round(passed * 100 / total)

    print(f"Mã thoát: {result.returncode} | Thời gian đo thực tế: {time_note}")
    print(f"  {mark([1])} Tổng đơn PAID hợp lệ ({EXPECTED['PAID hop le']:,})")
    print(f"  {mark([2])} Tổng doanh thu chuẩn ({EXPECTED['Doanh thu']:,} VND)")
    print(f"  {mark([3, 4, 5, 6])} Missing ({EXPECTED['Missing']}) • Double ({EXPECTED['Double']}) • Mismatch ({EXPECTED['Mismatch']}) • JSON ({EXPECTED['JSON hong']})")
    print(f"  {mark([7, 8, 9, 10, 11])} Static Audit: bool / discount / except / set / < {MAX_SECONDS}s")

    # Neu co tieu chi truot thi liet ke chi tiet de de sua
    failed = [c for c in checks if not c[2]]
    if len(failed) > 0:
        print("  --- Chi tiết tiêu chí chưa đạt ---")
        for number, title, passed_flag, note in failed:
            print(f"    {number:>2}. {title} {('(' + note + ')') if note else ''}")

    if passed == total:
        verdict = "ĐẠT CHUẨN PRODUCTION"
    else:
        verdict = "CHƯA ĐẠT"
    print(f"TỔNG ĐIỂM NGHIỆM THU: {passed}/{total} ({percent}%) — {verdict}")


if __name__ == "__main__":
    main()
