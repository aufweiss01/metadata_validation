#!/usr/bin/env python3
"""
parse_svrl.py - reads the result of a Schematron run (SVRL file).

Used by validate_metadata.py (function read_svrl). Can also be called
directly, e.g. to look at a single result file:

    python parse_svrl.py <svrl file> <errors|warnings>

    errors    texts of failed-assert elements (blocking findings)
    warnings  texts of successful-report elements (currently no rule)
"""

import sys
import xml.etree.ElementTree as ET

NS = {"svrl": "http://purl.oclc.org/dsdl/svrl"}


def read_svrl(svrl_file):
    """Returns (errors, warnings), two lists of texts.

    Raises ET.ParseError or OSError if the file cannot be read - a missing
    result must never look like "no findings".
    """
    root = ET.parse(svrl_file).getroot()

    def texts(element):
        found = root.findall(f".//svrl:{element}/svrl:text", NS)
        return [t for t in (" ".join("".join(e.itertext()).split()) for e in found) if t]

    return texts("failed-assert"), texts("successful-report")


def main(argv):
    if len(argv) != 2 or argv[1] not in ("errors", "warnings"):
        print("Usage: parse_svrl.py <svrl file> <errors|warnings>", file=sys.stderr)
        return 2
    try:
        errors, warnings = read_svrl(argv[0])
    except (ET.ParseError, OSError) as e:
        print(f"ERROR: cannot read {argv[0]}: {e}", file=sys.stderr)
        return 2
    for text in errors if argv[1] == "errors" else warnings:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
