#!/usr/bin/env python3
"""
validate_metadata.py - module E (metadata_validation)

Checks the metadata of DITA topics (*.dita) in A (project_content) and B
(shared_content) against metadata_rules.sch. The allowed values come from
metadata/valuelists.xml of A and B, which is checked as well.

Three constellations:
  A alone    --project-path .
  A with B   --project-path . --shared-path contents/shared
  B alone    --project-path "" --shared-path .
  If both paths name the same folder, this counts as "B alone".

Which repository a topic belongs to is decided by its folder: everything
below --shared-path is a topic of B. File names are never evaluated
(protocol section 4).

Steps:
  1. metadata/valuelists.xml of each repository: structure against
     valuelists.dtd, then the form of every value (lowercase ASCII
     letters, digits, ".", "_", "-"; not empty).
     The DTD name is resolved with xmlcatalog and passed explicitly to
     xmllint --dtdvalid: "xmllint --valid --catalogs" does not work with
     a relative system ID.
  2. Merge field by field, A wins -> merged/valuelists.xml next to the
     compiled validator.xsl (document() in the rules is relative to it).
  3. Compile metadata_rules.sch to validator.xsl with the ISO Schematron
     skeleton (iso_dsdl_include, iso_abstract_expand, iso_svrl_for_xslt2).
  4. Check every topic with Saxon.
     The DTD named in the DOCTYPE line of a topic is not loaded: the rules
     need nothing from it, and module C checks topics against the DTD.

No value list at all (file missing or without <valuelist>): warning, the
topics are not checked - otherwise every value would be reported.

Exit codes:
  0  no blocking finding (warnings possible)
  1  at least one blocking finding
  2  call error, missing tool or unexpected crash - an incomplete run must
     never pass as "all OK"
"""

import argparse
import concurrent.futures
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from parse_svrl import read_svrl

VALUELISTS_DTD_SYSTEM_ID = "valuelists.dtd"
VALUE_RE = re.compile(r"[a-z0-9._-]+")
XMLLINT_ERROR_MARKERS = ("validity error", "parser error", "does not validate against")
# Many short Java runs (one per topic): quick start instead of peak speed.
JAVA_OPTIONS = ("-XX:TieredStopAtLevel=1", "-XX:+UseSerialGC")
# Saxon option: the XML parser does not load the external DTD of a topic.
SAXON_NO_DTD = ("--parserFeature?uri=http%3A//apache.org/xml/features/"
                "nonvalidating/load-external-dtd:false")


class SetupError(Exception):
    """Wrong call or missing tool (exit code 2)."""


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def clean(value):
    """Replaces control characters (line breaks etc.) with '?'.

    Values from files must never start a new log line: a line beginning
    with '::' would be a GitHub workflow command.
    """
    return "".join("?" if ord(c) < 32 or ord(c) == 127 else c for c in str(value))


def _escape_data(value):
    return str(value).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(value):
    return _escape_data(value).replace(":", "%3A").replace(",", "%2C")


def display(path):
    try:
        return Path(path).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def report(level, path, message):
    """Log line plus annotation in the pull request (only in GitHub Actions)."""
    name = display(path)
    print(f"[{level}] {clean(name)}: {clean(message)}")
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::{level.lower()} file={_escape_property(name)}::{_escape_data(message)}")


# ---------------------------------------------------------------------------
# External tools
# ---------------------------------------------------------------------------

def run_tool(command, hint):
    try:
        return subprocess.run(command, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise SetupError(f"{command[0]} not found ({hint}).") from None


def resolve_dtd_path(catalog):
    """Resolves valuelists.dtd with the catalog of this module."""
    result = run_tool(["xmlcatalog", str(catalog), VALUELISTS_DTD_SYSTEM_ID],
                      "install libxml2-utils")
    resolved = result.stdout.strip()
    if result.returncode != 0 or not resolved:
        raise SetupError(f"Catalog {catalog} does not resolve "
                         f"'{VALUELISTS_DTD_SYSTEM_ID}': {result.stderr.strip()}")
    if not Path(resolved).is_file():
        raise SetupError(f"Catalog {catalog} resolves '{VALUELISTS_DTD_SYSTEM_ID}' "
                         f"to '{resolved}', but this file does not exist.")
    return Path(resolved)


def check_structure(valuelists, dtd):
    """Returns the structure errors of a valuelists.xml (empty = valid)."""
    result = run_tool(["xmllint", "--noout", "--nonet", "--dtdvalid", str(dtd),
                       str(valuelists)], "install libxml2-utils")
    if result.returncode == 0:
        return []
    # xmllint also prints a misleading warning about the relative DTD name.
    errors = [line.strip() for line in result.stderr.splitlines()
              if any(marker in line for marker in XMLLINT_ERROR_MARKERS)]
    return errors or [f"xmllint returned exit code {result.returncode} without a message"]


def run_saxon(classpath, source, stylesheet, output, options=(), parameters=()):
    """Returns None if Saxon succeeded, otherwise its message."""
    result = run_tool(["java", *JAVA_OPTIONS, "-cp", classpath,
                       "net.sf.saxon.Transform", *options,
                       f"-s:{source}", f"-xsl:{stylesheet}", f"-o:{output}", *parameters],
                      "Java 21 is needed for Saxon")
    if result.returncode == 0:
        return None
    lines = [line.strip() for line in result.stderr.splitlines()
             if line.strip() and not line.startswith("Picked up ")]
    return " ".join(lines) or f"exit code {result.returncode} without a message"


def compile_rules(schema, skeleton_dir, classpath, work_dir):
    source = schema
    for step, target in (("iso_dsdl_include.xsl", "step1.xsl"),
                         ("iso_abstract_expand.xsl", "step2.xsl"),
                         ("iso_svrl_for_xslt2.xsl", "validator.xsl")):
        stylesheet = Path(skeleton_dir) / step
        if not stylesheet.is_file():
            raise SetupError(f"Schematron skeleton file not found: {stylesheet}")
        error = run_saxon(classpath, source, stylesheet, work_dir / target)
        if error:
            raise SetupError(f"Compiling the rules failed ({step}): {error}")
        source = work_dir / target
    return source


# ---------------------------------------------------------------------------
# Value lists
# ---------------------------------------------------------------------------

def check_values(valuelists):
    """Checks the form of every value. Returns (errors, warnings)."""
    errors, warnings, fields = [], [], set()
    for valuelist in ET.parse(valuelists).getroot().findall("valuelist"):
        field = valuelist.get("field", "")
        if field in fields:
            warnings.append(f"field '{field}' is listed more than once, only the first "
                            f"list is used.")
        fields.add(field)
        for value in valuelist.iter("value"):
            name = value.get("name", "")
            if name == "":
                errors.append(f"field '{field}': empty value.")
            elif not VALUE_RE.fullmatch(name):
                errors.append(f"field '{field}', value '{name}': only lowercase letters "
                              f"(a-z), digits, '.', '_' and '-' are allowed, no spaces.")
    return errors, warnings


def merge_valuelists(files):
    """Merges field by field; the first file that contains a field wins.

    The caller passes A before B, so A wins. Returns (root element,
    fields that occur in more than one file).
    """
    merged, overridden = {}, set()
    for file in files:
        fields = {}
        for valuelist in ET.parse(file).getroot().findall("valuelist"):
            fields.setdefault(valuelist.get("field"), valuelist)
        for field, valuelist in fields.items():
            if field in merged:
                overridden.add(field)
            else:
                merged[field] = valuelist
    root = ET.Element("valuelist-set")
    root.extend(merged.values())
    return root, sorted(overridden)


# ---------------------------------------------------------------------------
# Topics
# ---------------------------------------------------------------------------

def is_below(path, folder):
    return folder == path or folder in path.parents


def find_topics(project, shared, excludes):
    """Returns [(file, shared_topic, fragment_topic)], each file once.

    B usually lies inside A (contents/shared); its files are found with B
    and left out when A is searched.
    """
    topics = []
    for root, is_shared in ((project, False), (shared, True)):
        if root is None:
            continue
        for file in sorted(root.rglob("*.dita")):
            folders = file.relative_to(root).parts[:-1]
            if not file.is_file() or ".git" in folders:
                continue
            if not is_shared and shared is not None and is_below(file, shared):
                continue
            if any(is_below(file, e) for e in excludes):
                continue
            topics.append((file, is_shared, any(f.startswith("fr.") for f in folders)))
    return topics


def check_topic(topic, number, validator, classpath, work_dir):
    """Returns (errors, warnings) for one topic."""
    file, shared_topic, fragment_topic = topic
    output = work_dir / f"result_{number}.svrl"
    error = run_saxon(
        classpath, file, validator, output, options=(SAXON_NO_DTD,),
        parameters=(f"?shared-topic={'true' if shared_topic else 'false'}()",
                    f"?fragment-topic={'true' if fragment_topic else 'false'}()"))
    if error:
        return [f"topic could not be checked: {error}"], []
    return read_svrl(output)


# ---------------------------------------------------------------------------
# Main program
# ---------------------------------------------------------------------------

def resolve_folder(value, option):
    if not value:
        return None
    folder = Path(value).resolve()
    if not folder.is_dir():
        raise SetupError(f"{option}: folder not found: {value}")
    return folder


def resolve_repositories(project_path, shared_path):
    project = resolve_folder(project_path, "--project-path")
    shared = resolve_folder(shared_path, "--shared-path")
    if project is None and shared is None:
        raise SetupError("--project-path and --shared-path are both empty.")
    if project == shared:
        project = None  # B alone
    return project, shared


def collect_valuelists(repositories, dtd):
    """Checks the value lists. Returns (usable files, number of errors)."""
    files, errors = [], 0
    for label, root in repositories:
        file = root / "metadata" / "valuelists.xml"
        if not file.is_file():
            report("WARNING", file, f"value lists of {label} not found.")
            continue
        problems = check_structure(file, dtd)
        warnings = []
        if problems:
            problems = [f"structure: {p}" for p in problems]
        else:
            problems, warnings = check_values(file)
            files.append(file)
        for message in warnings:
            report("WARNING", file, message)
        for message in problems:
            report("ERROR", file, message)
        errors += len(problems)
        if problems and file not in files:
            # Without a readable structure the merged lists would be wrong.
            return None, errors
    return files, errors


def run(args):
    project, shared = resolve_repositories(args.project_path, args.shared_path)
    excludes = []
    for folder in args.exclude:
        if Path(folder).is_dir():
            excludes.append(Path(folder).resolve())
            print(f"[NOTE] Folder skipped (exclude): {clean(folder)}")
        else:
            print(f"[NOTE] Folder to exclude not present: {clean(folder)}")

    repositories = [(label, root) for label, root in (("A", project), ("B", shared)) if root]
    files, errors = collect_valuelists(repositories, resolve_dtd_path(args.catalog))
    if files is None:
        print("[ERROR] Metadata check stopped: correct the structure of valuelists.xml "
              "first. Topics were not checked.")
        return 1

    merged, overridden = merge_valuelists(files)
    if overridden:
        print(f"[WARNING] Value lists defined in A and B, the list of A replaces the list "
              f"of B completely: {clean(', '.join(overridden))}")
    if len(merged) == 0:
        print("[WARNING] No value lists found (metadata/valuelists.xml missing or without "
              "<valuelist>). Topics were not checked.")
        return 1 if errors else 0

    topics = find_topics(project, shared, excludes)
    warnings = with_findings = 0
    if topics:
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp)
            (work_dir / "merged").mkdir()
            ET.ElementTree(merged).write(work_dir / "merged" / "valuelists.xml",
                                         encoding="UTF-8", xml_declaration=True)
            validator = compile_rules(args.schema, args.skeleton_dir,
                                      args.saxon_classpath, work_dir)
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
                results = pool.map(
                    lambda item: check_topic(item[1], item[0], validator,
                                             args.saxon_classpath, work_dir),
                    enumerate(topics))
                for (file, _, _), (topic_errors, topic_warnings) in zip(topics, results):
                    for message in topic_warnings:
                        report("WARNING", file, message)
                    for message in topic_errors:
                        report("ERROR", file, message)
                    warnings += len(topic_warnings)
                    errors += len(topic_errors)
                    with_findings += bool(topic_errors)

    in_b = sum(1 for _, is_shared, _ in topics if is_shared)
    print(f"Topics checked: {len(topics)} (A: {len(topics) - in_b}, B: {in_b}), "
          f"topics with errors: {with_findings}")
    if errors:
        print(f"[ERROR] Metadata check: {errors} blocking finding(s).")
        return 1
    print("Metadata check: OK.")
    return 0


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Checks the metadata of DITA topics against metadata_rules.sch.")
    parser.add_argument("--project-path", default="",
                        help="Root folder of A (project_content). Empty = B alone.")
    parser.add_argument("--shared-path", default="",
                        help="Root folder of B (shared_content). Empty = A alone.")
    parser.add_argument("--exclude", nargs="*", default=[],
                        help="Folders to skip, e.g. the topic templates of B.")
    parser.add_argument("--schema", required=True, type=Path)
    parser.add_argument("--catalog", required=True, type=Path,
                        help="catalog.xml of this module (resolves valuelists.dtd).")
    parser.add_argument("--saxon-classpath", required=True)
    parser.add_argument("--skeleton-dir", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1),
                        help="Topics checked at the same time.")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        return run(args)
    except SetupError as e:
        message = clean(e)
    except Exception as e:  # incomplete run must never look like "OK"
        message = f"unexpected error: {clean(type(e).__name__)}: {clean(e)}"
    print(f"::error::validate_metadata.py aborted - {message}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
