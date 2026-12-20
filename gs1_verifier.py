import re
from typing import Dict, Optional


def validate_gs1_check_digit(number: str) -> bool:
    """Validates GTIN (8, 12, 13, 14 digits), GLN (13 digits), or SSCC (18 digits)."""
    if not number.isdigit():
        return False
    digits = [int(d) for d in number]
    check_digit = digits[-1]
    body = digits[:-1]

    total = 0
    for i, d in enumerate(reversed(body)):
        total += d * (3 if i % 2 == 0 else 1)

    calculated = (10 - (total % 10)) % 10
    return calculated == check_digit


def parse_gs1_element_string(barcode: str) -> Dict[str, Optional[str]]:
    """
    Parses a bracketed GS1 element string like:
    (01)00395372000003(21)SN987654321(17)281231(10)BATCH001
    """
    pattern = r"\((\d{2,4})\)([^\(]+)"
    matches = dict(re.findall(pattern, barcode.strip()))

    gtin = matches.get("01")
    serial = matches.get("21")
    lot = matches.get("10")
    expiry_raw = matches.get("17")  # YYMMDD
    mfg_raw = matches.get("11")     # YYMMDD
    sscc = matches.get("00")

    result = {
        "raw": barcode,
        "gtin": gtin,
        "serial_number": serial,
        "lot_number": lot,
        "expiry_date": f"20{expiry_raw[:2]}-{expiry_raw[2:4]}-{expiry_raw[4:6]}" if expiry_raw and len(expiry_raw) == 6 else None,
        "mfg_date": f"20{mfg_raw[:2]}-{mfg_raw[2:4]}-{mfg_raw[4:6]}" if mfg_raw and len(mfg_raw) == 6 else None,
        "sscc": sscc,
        "is_valid": False,
        "epc_uri": None,
        "object_type": None,
        "error": None,
    }

    if sscc:
        if len(sscc) != 18 or not validate_gs1_check_digit(sscc):
            result["error"] = "Invalid SSCC length or check digit"
            return result
        result["object_type"] = "SSCC"
        result["is_valid"] = True
        result["epc_uri"] = f"urn:epc:id:sscc:{sscc[:7]}.{sscc[7:-1]}"
        return result

    if gtin:
        if len(gtin) != 14 or not validate_gs1_check_digit(gtin):
            result["error"] = "Invalid GTIN-14 length or check digit"
            return result
        result["is_valid"] = True
        if serial:
            result["object_type"] = "SGTIN"
            result["epc_uri"] = f"urn:epc:id:sgtin:{gtin[1:7]}.{gtin[0]}{gtin[7:13]}.{serial}"
        elif lot:
            result["object_type"] = "LGTIN"
            result["epc_uri"] = f"urn:epc:class:lgtin:{gtin[1:7]}.{gtin[0]}{gtin[7:13]}.{lot}"
        else:
            result["object_type"] = "GTIN"
        return result

    result["error"] = "No valid GTIN (01) or SSCC (00) found in barcode"
    return result


if __name__ == "__main__":
    sample_sgtin = "(01)00395372000003(21)SN987654321(17)281231(10)BATCH001"
    print(parse_gs1_element_string(sample_sgtin))