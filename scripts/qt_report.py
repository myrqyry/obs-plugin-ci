"""Validate Qt Test XML function-level results (not the outer CTest count)."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET
from native_ctest import read


def verify(path, minimum):
    if not 1 <= minimum <= 100000:
        raise ValueError("Invalid Qt test minimum")
    data = read(path)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Unsupported Qt XML declaration")
    root = ET.fromstring(data)
    if root.tag != "TestCase":
        raise ValueError("Expected Qt TestCase report")
    cases = root.findall(".//TestFunction")
    names = [c.get("name", "") for c in cases]
    if len(cases) < minimum or any(not n.strip() for n in names) or len(set(names)) != len(names):
        raise ValueError("Missing or duplicate Qt test functions")
    for case in cases:
        incidents = case.findall("Incident")
        if not incidents or any(i.get("type") != "pass" for i in incidents) or case.findall(".//Message[@type='skip']"):
            raise ValueError("Unsuccessful Qt test function: " + case.get("name"))
    return names


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("minimum", type=int)
    args = parser.parse_args()
    print(f"Verified {len(verify(args.report, args.minimum))} Qt test functions")
