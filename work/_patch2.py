from pathlib import Path
p = Path("scripts/check_b12_crossprocess_resumption.py")
text = p.read_text(encoding="utf-8")
old = """    check("planning_reservation_fits_current_ceiling", reservation <= remaining_current)
    check("planning_reservation_fits_batch12_ledger", reservation <= remaining_batch12)
    result["planning_measurement"] = {"wire_bytes": measured["wire_bytes"],
        "request_digest": measured["request_digest"], "input_upper_bound": measured["wire_bytes"] + 512,
        "output_cap": PLANNING_OUTPUT_CAP, "reservation_total": reservation,
        "remaining_current_ceiling": remaining_current, "remaining_batch12_ledger": remaining_batch12}"""
new = """    check("planning_reservation_fits_current_ceiling", reservation <= remaining_current)
    result["planning_measurement"] = {"wire_bytes": measured["wire_bytes"],
        "request_digest": measured["request_digest"], "input_upper_bound": measured["wire_bytes"] + 512,
        "output_cap": PLANNING_OUTPUT_CAP, "reservation_total": reservation,
        "remaining_current_ceiling": remaining_current, "remaining_batch12_ledger": remaining_batch12,
        "fits_current_ceiling": reservation <= remaining_current,
        "fits_batch12_ledger": reservation <= remaining_batch12}"""
assert old in text
p.write_text(text.replace(old, new), encoding="utf-8")

t = Path("tests/test_check_b12_crossprocess_resumption.py")
text = t.read_text(encoding="utf-8")
old = """    measurement = result["planning_measurement"]
    assert measurement["reservation_total"] == measurement["input_upper_bound"] + measurement["output_cap"]
    assert measurement["wire_bytes"] > 0"""
new = """    measurement = result["planning_measurement"]
    assert measurement["reservation_total"] == measurement["input_upper_bound"] + measurement["output_cap"]
    assert measurement["wire_bytes"] > 0
    assert measurement["fits_current_ceiling"] is True
    assert result["checks"]["planning_reservation_fits_current_ceiling"] is True"""
assert old in text
t.write_text(text.replace(old, new), encoding="utf-8")
print("patched")
