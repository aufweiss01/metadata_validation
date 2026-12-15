#!/usr/bin/env python3
"""
Unit tests for module E (validate_metadata.py, parse_svrl.py,
metadata_rules.sch).

    python -m unittest discover -s tests -v

The logic tests need only Python. Tests with real tools are skipped if
the tools are missing:
  - value list structure: xmllint and xmlcatalog (libxml2-utils)
  - rules: additionally Java and the environment variables
    E_SAXON_CLASSPATH (the three jar files, separated like a Java class
    path) and E_SKELETON_DIR (folder with the four ISO Schematron files)
"""

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".github" / "actions" / "validate"))

import parse_svrl  # noqa: E402
import validate_metadata as vm  # noqa: E402

SCHEMATRON = ROOT / "schematron"
HAS_XMLLINT = bool(shutil.which("xmllint") and shutil.which("xmlcatalog"))
SAXON = os.environ.get("E_SAXON_CLASSPATH", "")
SKELETON = os.environ.get("E_SKELETON_DIR", "")
HAS_SAXON = bool(HAS_XMLLINT and shutil.which("java") and SAXON and SKELETON)

DOCTYPES = {
    "concept": ("concept", '"-//OASIS//DTD DITA 1.3 Concept//EN" "concept.dtd"', "conbody"),
    "task": ("task", '"-//OASIS//DTD DITA 1.3 Task//EN" "task.dtd"', "taskbody"),
    "reference": ("reference", '"-//OASIS//DTD DITA 1.3 Reference//EN" "reference.dtd"', "refbody"),
    "troubleshooting": ("troubleshooting", '"-//OASIS//DTD DITA 1.3 Troubleshooting//EN" '
                        '"troubleshooting.dtd"', "troublebody"),
    "machinery_task": ("task", '"-//OASIS//DTD DITA 1.3 Machinery Task//EN" '
                       '"machineryTask.dtd"', "taskbody"),
}
AUDIENCE = '<audience type="user" job="cleaning"/>'
STATUS = '<othermeta name="status" content="draft"/>'
LISTS_SHARED = {"status": ["draft", "approved"], "audience-type": ["user"],
                "audience-job": ["cleaning"], "product": ["x200", "x200.xl", "a800"],
                "translation-status": ["draft"]}
LISTS_PROJECT = {"component": ["drive", "drive.motor"]}


def topic(metadata=AUDIENCE + STATUS, attributes=' product="x200"', kind="concept", body=""):
    root, doctype, body_element = DOCTYPES[kind]
    prolog = "" if metadata is None else f"<prolog><metadata>{metadata}</metadata></prolog>"
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE {root} PUBLIC {doctype}>\n'
            f'<{root} id="t"{attributes} xml:lang="de-DE"><title>Gerät</title>{prolog}'
            f'<{body_element}>{body}</{body_element}></{root}>\n')


def valuelists(fields):
    lists = "".join(
        f'<valuelist field="{field}">' + "".join(f'<value name="{v}"/>' for v in values)
        + "</valuelist>" for field, values in fields.items())
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE valuelist-set SYSTEM "valuelists.dtd">\n'
            f"<valuelist-set>{lists}</valuelist-set>\n")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a = Path(tmp.name).resolve() / "A"
        self.b = self.a / "contents" / "shared"
        self.a.mkdir()

    def write(self, root, name, text):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def lists(self, root, fields):
        return self.write(root, "metadata/valuelists.xml", valuelists(fields))

    def call(self, project="", shared="", *extra, github=False):
        """Runs main(); returns (exit code, output)."""
        output = io.StringIO()
        environment = {"GITHUB_ACTIONS": "true" if github else "false"}
        with mock.patch.dict(os.environ, environment), contextlib.redirect_stdout(output):
            code = vm.main(["--project-path", str(project), "--shared-path", str(shared),
                            "--schema", str(SCHEMATRON / "metadata_rules.sch"),
                            "--catalog", str(SCHEMATRON / "catalog.xml"),
                            "--saxon-classpath", SAXON or "none",
                            "--skeleton-dir", SKELETON or "none", *map(str, extra)])
        return code, output.getvalue()


class ValueTests(Base):
    def check(self, *values, field="status"):
        return vm.check_values(self.lists(self.a, {field: values}))

    def test_allowed_values(self):
        self.assertEqual(self.check("x200.xl", "a_b", "a-b", "1"), ([], []))
        self.assertEqual(self.check("drive.motor", field="component"), ([], []))

    def test_forbidden_values_name_field_and_value(self):
        for value in ("two words", "X200", "gerät", "a/b", "[PRODUCT]", " x", "a+b"):
            errors, _ = self.check(value, field="product")
            self.assertEqual(len(errors), 1, value)
            self.assertIn("'product'", errors[0])
            self.assertIn(f"'{value}'", errors[0])

    def test_empty_value(self):
        self.assertIn("empty value", self.check("")[0][0])

    def test_line_break_at_the_end_is_not_accepted(self):
        self.assertIsNone(vm.VALUE_RE.fullmatch("draft\n"))

    def test_nested_values_are_checked(self):
        path = self.write(self.a, "v.xml", '<valuelist-set><valuelist field="product">'
                          '<value name="x200"><value name="X"/></value></valuelist></valuelist-set>')
        self.assertEqual(len(vm.check_values(path)[0]), 1)

    def test_field_listed_twice_is_a_warning(self):
        path = self.write(self.a, "v.xml", '<valuelist-set><valuelist field="status"/>'
                          '<valuelist field="status"/></valuelist-set>')
        errors, warnings = vm.check_values(path)
        self.assertEqual((errors, len(warnings)), ([], 1))


class MergeTests(Base):
    def test_a_wins_field_by_field(self):
        a = self.lists(self.a, {"status": ["draft"], "component": ["c"]})
        b = self.lists(self.b, {"status": ["final"], "product": ["x200"]})
        merged, overridden = vm.merge_valuelists([a, b])
        values = {v.get("field"): [x.get("name") for x in v] for v in merged}
        self.assertEqual(values, {"status": ["draft"], "component": ["c"], "product": ["x200"]})
        self.assertEqual(overridden, ["status"])

    def test_field_twice_in_one_file_is_not_an_override(self):
        a = self.write(self.a, "v.xml", '<valuelist-set><valuelist field="s"/>'
                       '<valuelist field="s"/></valuelist-set>')
        self.assertEqual(vm.merge_valuelists([a])[1], [])


class TopicSearchTests(Base):
    def find(self, project, shared, *excludes):
        return [(f.name, s, fr) for f, s, fr in vm.find_topics(project, shared, excludes)]

    def test_topics_of_b_are_found_once_and_marked(self):
        self.write(self.a, "contents/to.concept/c.001.a.dita", "")
        self.write(self.b, "contents/to.concept/c.sh.001.b.dita", "")
        self.assertEqual(self.find(self.a, self.b),
                         [("c.001.a.dita", False, False), ("c.sh.001.b.dita", True, False)])

    def test_file_name_does_not_matter(self):
        self.write(self.a, "contents/c.sh.001.a.dita", "")
        self.write(self.b, "contents/any name.dita", "")
        self.assertEqual(self.find(self.a, self.b),
                         [("c.sh.001.a.dita", False, False), ("any name.dita", True, False)])

    def test_fragment_folder(self):
        self.write(self.a, "contents/fr.warn/c.001.x.dita", "")
        self.write(self.a, "contents/to.concept/fr.x.dita", "")
        self.assertEqual(self.find(self.a, None),
                         [("c.001.x.dita", False, True), ("fr.x.dita", False, False)])

    def test_fragment_folder_above_the_repository_is_ignored(self):
        root = self.a / "fr.outside" / "repo"
        self.write(root, "c.dita", "")
        self.assertEqual(self.find(root, None), [("c.dita", False, False)])

    def test_exclude_and_git(self):
        self.write(self.b, "templates/c.000.concept.dita", "")
        self.write(self.b, ".git/x.dita", "")
        self.write(self.b, "contents/c.dita", "")
        self.assertEqual(self.find(None, self.b, self.b / "templates"), [("c.dita", True, False)])

    def test_repositories(self):
        self.b.mkdir(parents=True)
        self.assertEqual(vm.resolve_repositories(str(self.a), str(self.b)), (self.a, self.b))
        self.assertEqual(vm.resolve_repositories(str(self.a), ""), (self.a, None))
        self.assertEqual(vm.resolve_repositories("", str(self.a)), (None, self.a))
        self.assertEqual(vm.resolve_repositories(str(self.a), str(self.a)), (None, self.a))
        for paths in (("", ""), (str(self.a / "missing"), ""), (str(self.a), "missing")):
            with self.assertRaises(vm.SetupError):
                vm.resolve_repositories(*paths)


class OutputTests(Base):
    def test_no_workflow_command_from_file_content(self):
        output = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), \
                contextlib.redirect_stdout(output):
            vm.report("ERROR", self.a / "x\n::error::y.dita", "a\n::warning::b")
        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("[ERROR] "))
        self.assertTrue(lines[1].startswith("::error file="))

    def test_wrong_path_is_a_call_error(self):
        code, output = self.call(self.a / "missing")
        self.assertEqual(code, 2)
        self.assertIn("::error::", output)

    def test_missing_tool_is_a_call_error(self):
        with mock.patch.object(vm.subprocess, "run", side_effect=FileNotFoundError):
            code, output = self.call(self.a)
        self.assertEqual(code, 2)
        self.assertIn("xmlcatalog not found", output)

    def test_unexpected_error_never_passes(self):
        with mock.patch.object(vm, "run", side_effect=ValueError("x")):
            self.assertEqual(self.call(self.a)[0], 2)


class SvrlTests(Base):
    SVRL = ('<s:schematron-output xmlns:s="http://purl.oclc.org/dsdl/svrl">'
            "<s:failed-assert><s:text>\n  Rule 1:\n  x </s:text></s:failed-assert>"
            "<s:successful-report><s:text>hint</s:text></s:successful-report>"
            "</s:schematron-output>")

    def test_errors_and_warnings(self):
        path = self.write(self.a, "r.svrl", self.SVRL)
        self.assertEqual(parse_svrl.read_svrl(path), (["Rule 1: x"], ["hint"]))

    def test_unreadable_result_raises(self):
        with self.assertRaises(ET.ParseError):
            parse_svrl.read_svrl(self.write(self.a, "r.svrl", "<broken"))
        with self.assertRaises(OSError):
            parse_svrl.read_svrl(self.a / "missing.svrl")


@unittest.skipUnless(HAS_XMLLINT, "xmllint/xmlcatalog not available")
class ValueListFileTests(Base):
    def test_no_value_lists_is_a_warning(self):
        code, output = self.call(self.a)
        self.assertEqual(code, 0)
        self.assertIn("[WARNING]", output)
        self.assertIn("Topics were not checked", output)

    def test_stub_is_a_warning(self):
        self.lists(self.a, {})
        code, output = self.call(self.a)
        self.assertEqual(code, 0)
        self.assertIn("Topics were not checked", output)

    def test_wrong_structure_blocks(self):
        for text in ("<valuelist-set><wrong/></valuelist-set>", "<valuelist-set>"):
            self.write(self.a, "metadata/valuelists.xml", text)
            code, output = self.call(self.a)
            self.assertEqual(code, 1)
            self.assertIn("structure:", output)

    def test_doctype_line_is_accepted(self):
        path = self.lists(self.a, LISTS_SHARED)
        self.assertEqual(vm.check_structure(path, SCHEMATRON / "valuelists.dtd"), [])


@unittest.skipUnless(HAS_SAXON, "Java, E_SAXON_CLASSPATH or E_SKELETON_DIR not available")
class RuleTests(Base):
    def setUp(self):
        super().setUp()
        self.lists(self.a, LISTS_PROJECT)
        self.lists(self.b, LISTS_SHARED)

    def rules(self, text, root=None, name="contents/to.concept/c.001.x.dita"):
        """Writes one topic, returns the numbers of the violated rules."""
        self.write(root or self.a, name, text)
        code, output = self.call(self.a, self.b)
        self.assertNotIn("could not be checked", output)
        found = [line.split("Rule ")[1].split(":")[0] for line in output.splitlines()
                 if line.startswith("[ERROR]") and "Rule " in line]
        self.assertEqual(code, 1 if found else 0, output)
        return found

    def test_valid_topics_of_all_types(self):
        for kind in DOCTYPES:
            with self.subTest(kind):
                self.assertEqual(self.rules(topic(kind=kind)), [])

    def test_template_placeholders_and_empty_values(self):
        placeholder = '<audience type="[AUDIENCE TYPE]" job="[AUDIENCE JOB]"/>' + STATUS
        self.assertEqual(self.rules(topic(placeholder, ' product="[PRODUCT]"')), ["2", "3", "13"])
        empty = '<audience type="" job=""/><othermeta name="status" content=""/>'
        self.assertEqual(self.rules(topic(empty, ' product=""')), ["2", "3", "8", "13"])
        self.assertEqual(self.rules(topic("<audience/>" + STATUS)), ["2", "3"])

    def test_missing_prolog_or_metadata(self):
        self.assertEqual(self.rules(topic(None)), ["1", "7"])
        self.assertEqual(self.rules(topic("")), ["1", "7"])
        self.assertEqual(self.rules(topic(STATUS)), ["1"])
        self.assertEqual(self.rules(topic(AUDIENCE)), ["7"])

    def test_experiencelevel_is_optional(self):
        metadata = '<audience type="user" job="cleaning" experiencelevel="expert"/>' + STATUS
        self.assertEqual(self.rules(topic(metadata)), ["4"])

    def test_several_audience_elements(self):
        self.assertEqual(self.rules(topic(AUDIENCE + AUDIENCE + STATUS)), [])
        self.assertEqual(self.rules(
            topic(AUDIENCE + '<audience type="user" job="x"/>' + STATUS)), ["3"])

    def test_prodinfo_is_forbidden(self):
        prodinfo = ("<prodinfo><prodname>X</prodname><vrmlist><vrm version='1'/></vrmlist>"
                    "</prodinfo>")
        self.assertEqual(self.rules(topic(AUDIENCE + prodinfo + STATUS)), ["12"])

    def test_every_product_value_is_checked(self):
        self.assertEqual(self.rules(topic(attributes=' product="x200.xl  a800"')), [])
        self.assertEqual(self.rules(topic(attributes=' product="x200 a900"')), ["13"])
        self.assertEqual(self.rules(topic(body='<p product="z">x</p>')), ["13"])

    def test_component(self):
        def component(value):
            return topic(AUDIENCE + f'<othermeta name="component" content="{value}"/>' + STATUS)
        self.assertEqual(self.rules(component("")), [])
        self.assertEqual(self.rules(component("drive.motor")), [])
        self.assertEqual(self.rules(component("motor")), ["14"])

    def test_product_is_mandatory_in_a_only(self):
        plain = topic(attributes="")
        self.assertEqual(self.rules(plain, name="contents/to.concept/c.sh.001.x.dita"), ["15"])
        (self.a / "contents/to.concept/c.sh.001.x.dita").unlink()
        self.assertEqual(self.rules(plain, root=self.b, name="contents/to.concept/any.dita"), [])

    def test_exceptions_from_audience(self):
        for outputclass in ("titlepage", "imprint", "big titlepage"):
            self.assertEqual(self.rules(
                topic(STATUS, f' outputclass="{outputclass}" product="x200"')), [])
        self.assertEqual(self.rules(topic(STATUS, ' outputclass="other" product="x200"')), ["1"])
        (self.a / "contents/to.concept/c.001.x.dita").unlink()
        self.assertEqual(self.rules(topic(STATUS, ""), self.b, "contents/fr.warn/c.dita"), [])
        self.assertEqual(self.rules(topic("", ""), self.b, "contents/fr.warn/c.dita"), ["7"])

    def test_status_value(self):
        self.assertEqual(self.rules(
            topic(AUDIENCE + '<othermeta name="status" content="done"/>')), ["8"])

    def test_translation_status(self):
        translated = topic(AUDIENCE + '<othermeta name="translation-status" content="draft"/>')
        source = topic(AUDIENCE + '<othermeta name="status" content="approved"/>')
        self.assertEqual(self.rules(translated), ["7", "9"])
        (self.a / "contents/to.concept/c.001.x.dita").unlink()
        self.assertEqual(self.rules(translated, name="translations/en/c.dita"), ["10"])
        self.write(self.a, "docs/c.dita", source)
        self.assertEqual(self.rules(translated, name="translations/en/c.dita"), [])

    def test_templates_are_skipped(self):
        self.write(self.b, "templates/c.000.concept.dita", topic('<audience type="[X]"/>', ""))
        self.assertEqual(self.call(self.a, self.b)[0], 1)
        code, output = self.call(self.a, self.b, "--exclude", self.b / "templates",
                                 self.a / "missing")
        self.assertEqual(code, 0)
        self.assertIn("not present", output)

    def test_b_alone(self):
        self.write(self.b, "contents/to.concept/c.dita", topic(attributes=""))
        for project in ("", self.b):
            code, output = self.call(project, self.b)
            self.assertEqual(code, 0, output)
            self.assertIn("(A: 0, B: 1)", output)

    def test_a_alone_without_lists_in_a_is_a_warning_with_b_the_lists_of_b_apply(self):
        (self.a / "metadata/valuelists.xml").unlink()
        self.write(self.a, "contents/c.dita", topic(attributes=' product="wrong"'))
        code, output = self.call(self.a, self.b)
        self.assertEqual(code, 1)
        self.assertIn("value lists of A not found", output)

    def test_list_of_a_replaces_list_of_b(self):
        self.lists(self.a, {"product": ["a800"]})
        self.assertEqual(self.rules(topic()), ["13"])

    def test_wrong_value_in_list_blocks_and_topics_are_still_checked(self):
        self.lists(self.a, {"component": ["Motor 1"]})
        self.write(self.a, "contents/c.dita", topic(None))
        code, output = self.call(self.a, self.b, github=True)
        self.assertEqual(code, 1)
        self.assertIn("value 'Motor 1'", output)
        self.assertIn("Rule 1:", output)
        self.assertIn("::error file=", output)

    def test_unreadable_topic_blocks(self):
        self.write(self.a, "contents/c.dita", "<concept id='x'><title>x</concept>")
        code, output = self.call(self.a, self.b)
        self.assertEqual(code, 1)
        self.assertIn("could not be checked", output)

    def test_file_name_with_special_characters(self):
        self.assertEqual(self.rules(topic(None), name="contents/a b#c%20ä.dita"), ["1", "7"])


if __name__ == "__main__":
    unittest.main()
