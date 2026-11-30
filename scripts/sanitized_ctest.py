#!/usr/bin/env python3
"""Opt-in Linux sanitizer qualification, separate from release/package builds."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

SANITIZERS = {"address": "address,undefined", "thread": "thread"}


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def caller_arg(value):
    # The caller controls feature options and SDK selection, not instrumentation,
    # the build directory, test command or compiler/linker flags.
    match = re.fullmatch(r"-D([A-Za-z_][A-Za-z_0-9-]*)(?::[A-Z]+)?=.*", value)
    if not match:
        raise argparse.ArgumentTypeError("expected a -DNAME=VALUE CMake argument")
    key = match.group(1)
    if key.startswith("CMAKE_") and key not in ("CMAKE_PREFIX_PATH",):
        raise argparse.ArgumentTypeError(f"reserved CMake setting: {key}")
    return value


def verify_report(path, floor):
    cases = ET.parse(path).findall(".//testcase")
    if len(cases) < floor:
        raise ValueError(f"Only {len(cases)} tests; minimum is {floor}")
    if any(case.get("status") in ("notrun", "disabled") or
           any(case.find(tag) is not None for tag in ("failure", "error", "skipped"))
           for case in cases):
        raise ValueError("Required sanitizer tests failed or were skipped")
    return len(cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("build", type=Path)
    parser.add_argument("--sanitizer", choices=SANITIZERS, required=True)
    parser.add_argument("--minimum-tests", type=positive, required=True)
    parser.add_argument("--cc", default="clang")
    parser.add_argument("--cxx", default="clang++")
    parser.add_argument("--jobs", type=positive, default=2)
    parser.add_argument("--test-timeout", type=positive, default=120)
    parser.add_argument("--cmake-arg", type=caller_arg, action="append", default=[])
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("This diagnostic runner is Linux-only")
    source, build = args.source.resolve(), args.build.resolve()
    if not (source / "CMakeLists.txt").is_file():
        parser.error("Source must contain CMakeLists.txt")
    if build.exists() or build == source or source in build.parents:
        parser.error("Choose a fresh build directory outside the source tree")
    flags = "-fsanitize=" + SANITIZERS[args.sanitizer]
    compile_flags = flags + " -fno-omit-frame-pointer"
    if args.sanitizer == "address":
        compile_flags += " -fno-sanitize-recover=all"
    env = os.environ.copy()
    try:
        build.mkdir(parents=True, exist_ok=False)
        subprocess.run(["cmake", "-S", str(source), "-B", str(build), "-G", "Ninja",
                        "-DCMAKE_BUILD_TYPE=Debug",
                        f"-DCMAKE_C_COMPILER={args.cc}", f"-DCMAKE_CXX_COMPILER={args.cxx}",
                        f"-DCMAKE_C_FLAGS={compile_flags}", f"-DCMAKE_CXX_FLAGS={compile_flags}",
                        f"-DCMAKE_EXE_LINKER_FLAGS={flags}", f"-DCMAKE_MODULE_LINKER_FLAGS={flags}",
                        f"-DCMAKE_SHARED_LINKER_FLAGS={flags}", *args.cmake_arg], check=True, env=env)
        subprocess.run(["cmake", "--build", str(build), "--parallel", str(args.jobs)],
                       check=True, env=env)
        home = build / "test-home"
        home.mkdir()
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
                   XDG_CACHE_HOME=str(home / "cache"), XDG_DATA_HOME=str(home / "data"),
                   LIBGL_ALWAYS_SOFTWARE="1", ASAN_OPTIONS="halt_on_error=1:abort_on_error=1:detect_leaks=1",
                   UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1",
                   TSAN_OPTIONS="halt_on_error=1:exitcode=66")
        # Do not inherit suppression mechanisms that can turn a diagnostic into
        # a pass. Caller-provided projects and tests still define coverage.
        env.pop("LSAN_OPTIONS", None)
        report = build / "ctest.xml"
        subprocess.run(["xvfb-run", "-a", "ctest", "--test-dir", str(build),
                        "--output-on-failure", "--no-tests=error", "--timeout",
                        str(args.test_timeout), "--output-junit", str(report)],
                       check=True, env=env)
        count = verify_report(report, args.minimum_tests)
    except (OSError, subprocess.CalledProcessError, ValueError, ET.ParseError) as exc:
        print(f"Sanitizer qualification failed: {exc}", file=sys.stderr)
        return 1
    print(f"Verified {count} sanitizer test(s) ({args.sanitizer}); diagnostic only, no package.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
