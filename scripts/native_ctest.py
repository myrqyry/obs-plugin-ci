"""Run and verify explicit native CTest evidence outside the distributable package."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

LIMIT = 16 * 1024 * 1024


def read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular evidence file: {path}")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("CTest evidence size limit exceeded")
    return data


def names(inventory):
    data = json.loads(inventory)
    if data.get("kind") != "ctestInfo" or data.get("version", {}).get("major") != 1:
        raise ValueError("Invalid CTest inventory")
    tests = data["tests"]
    found = [test["name"] for test in tests]
    if any(not isinstance(n, str) or not n.strip() for n in found) or len(found) != len(set(found)):
        raise ValueError("Missing or duplicate registered CTest names")
    return sorted(found)


def observed(build, output, config, minimum):
    inventory = read(output / "inventory.json")
    expected = names(inventory)
    junit = read(output / "ctest.xml")
    if b"<!DOCTYPE" in junit.upper() or b"<!ENTITY" in junit.upper():
        raise ValueError("Unsupported JUnit declaration")
    root = ET.fromstring(junit)
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError("Invalid CTest JUnit root")
    cases = root.findall(".//testcase")
    passed = sorted(case.get("name", "") for case in cases)
    if len(expected) < minimum or passed != expected or any(
        case.get("status") != "run" or any(case.find(tag) is not None for tag in ("failure", "error", "skipped"))
        for case in cases
    ):
        raise ValueError("Required CTest inventory missing, failed, skipped or below minimum")
    return {"schema": 1, "scope": "native-ctest-observed-results",
            "runtime_qualified": False, "build": str(build), "config": config,
            "minimum": minimum, "passed": passed,
            "inventory_sha256": hashlib.sha256(inventory).hexdigest(),
            "junit_sha256": hashlib.sha256(junit).hexdigest()}


def check_configuration(build, config):
    values = {}
    for line in read(build / "CMakeCache.txt").decode("utf-8").splitlines():
        match = re.fullmatch(r"(CMAKE_CONFIGURATION_TYPES|CMAKE_BUILD_TYPE):[^=]+=(.*)", line)
        if match:
            values[match[1]] = match[2]
    configurations = values.get("CMAKE_CONFIGURATION_TYPES", "")
    if configurations:
        valid = config in configurations.split(";")
    else:
        valid = values.get("CMAKE_BUILD_TYPE") == config
    if not valid:
        raise ValueError(f"Requested configuration {config} does not match CMake cache")


def validate_required(required):
    required = tuple(required)
    if any(not isinstance(n, str) or not n.strip() for n in required) or len(set(required)) != len(required):
        raise ValueError("Invalid required CTest names")
    return required


def check_inventory(inventory, minimum, required=(), *, exact=False):
    required = set(validate_required(required))
    registered = set(names(inventory))
    missing = sorted(required - registered)
    extra = sorted(registered - required) if exact else []
    if missing or extra or len(registered) < minimum:
        raise ValueError(f"Registered CTest inventory mismatch: missing={missing}, extra={extra}, "
                         f"registered={len(registered)}, minimum={minimum}")
    return sorted(registered)


def preflight(build, config, minimum, required, *, env=None):
    """Check the full configured inventory without building or executing tests."""
    check_configuration(build, config)
    required = validate_required(required)
    if not required:
        raise ValueError("Exact CTest inventory requires names")
    result = subprocess.run(["ctest", "--test-dir", str(build), "-C", config,
                             "--show-only=json-v1"], stdout=subprocess.PIPE,
                            check=True, timeout=60, env=env)
    if len(result.stdout) > LIMIT:
        raise ValueError("CTest evidence size limit exceeded")
    return check_inventory(result.stdout, minimum, required, exact=True)


def run(build, output, config, minimum, *, required=(), select_required=False,
        exact_required=False, env=None, test_timeout=120):
    # Never reuse an earlier invocation's report or a partially successful run.
    check_configuration(build, config)
    if not 1 <= test_timeout <= 900:
        raise ValueError("Invalid per-test timeout")
    required = validate_required(required)
    if (select_required or exact_required) and not required:
        raise ValueError("Selected or exact CTests require names")
    if select_required and exact_required:
        raise ValueError("Selected and full exact inventories are mutually exclusive")
    output.mkdir()
    command = ["ctest", "--test-dir", str(build), "-C", config]
    if select_required:
        command += ["-R", "^(" + "|".join(re.escape(n) for n in sorted(required)) + ")$"]
    with (output / "inventory.json").open("xb") as stream:
        subprocess.run([*command, "--show-only=json-v1"], stdout=stream, check=True, timeout=60, env=env)
    check_inventory(read(output / "inventory.json"), minimum, required,
                    exact=select_required or exact_required)
    subprocess.run([*command, "--output-on-failure", "--no-tests=error",
                    "--timeout", str(test_timeout), "--output-junit", str(output / "ctest.xml")],
                   check=True, timeout=900, env=env)
    record = observed(build, output, config, minimum)
    with (output / "CTEST.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, sort_keys=True, indent=2)
        stream.write("\n")
    return record


def verify(build, output, config, minimum):
    if output.is_symlink() or not output.is_dir():
        raise ValueError("Missing native CTest evidence directory")
    record = observed(build, output, config, minimum)
    if json.loads(read(output / "CTEST.json")) != record:
        raise ValueError("Native CTest receipt mismatch")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("run", "verify", "preflight"))
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--required-file", type=Path, help="Exact base inventory, one test name per line")
    parser.add_argument("--extra-test", action="append", default=[], help="Additional platform-specific required name")
    parser.add_argument("--config", choices=("Debug", "Release", "RelWithDebInfo", "MinSizeRel"), required=True)
    parser.add_argument("--minimum-tests", type=int, required=True)
    parser.add_argument("--test-timeout", type=int, default=120)
    args = parser.parse_args()
    try:
        if not 1 <= args.minimum_tests <= 100_000:
            raise ValueError("Minimum must be between 1 and 100000")
        build = args.build.resolve(strict=True)
        if not (build / "CMakeCache.txt").is_file() or not (build / "CTestTestfile.cmake").is_file():
            raise ValueError("Expected configured CMake test tree")
        check_configuration(build, args.config)
        required = (validate_required(read(args.required_file).decode("utf-8").splitlines() + args.extra_test)
                    if args.required_file else ())
        if args.extra_test and not args.required_file:
            raise ValueError("--extra-test requires --required-file")
        if args.required_file and not required:
            raise ValueError("Exact CTest inventory requires names")
        if args.operation == "preflight":
            if not args.required_file or args.output:
                raise ValueError("Preflight requires --required-file and no --output")
            registered = preflight(build, args.config, args.minimum_tests, required)
            print(f"Preflight verified {len(registered)} named CTests ({args.config}); no tests executed")
            return 0
        if not args.output:
            raise ValueError("Run and verify require --output")
        output = args.output.absolute()
        record = (run(build, output, args.config, args.minimum_tests, required=required,
                      exact_required=bool(args.required_file), test_timeout=args.test_timeout)
                  if args.operation == "run" else verify(build, output, args.config, args.minimum_tests))
        if args.operation == "verify" and args.required_file:
            check_inventory(read(output / "inventory.json"), args.minimum_tests, required, exact=True)
        print(f"Verified {len(record['passed'])} named CTests ({args.config})")
    except (OSError, ValueError, TypeError, KeyError, ET.ParseError, subprocess.SubprocessError) as error:
        print(f"Native CTest: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
