"""Regression for 2026-11-21 Eclipse error: malformed MR5 edit metadata."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

WORKSPACE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKSPACE / 'nldoc.gotten/tools'))
sys.path.insert(0, str(WORKSPACE / 'nldoc.processor'))

from check_active_cases import inspect, repair_invalid_spans
from nlp_gotten_adapter import read_case, AdapterError

SAMPLE = WORKSPACE / 'nldoc.gotten/model/migrated_unreviewed/en_mr5_polisemia_followup.model'


class SpanRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.active = self.directory / 'active'
        self.active.mkdir()
        self.path = self.active / SAMPLE.name
        shutil.copy2(SAMPLE, self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def corrupt(self, **attributes):
        tree = ET.parse(self.path)
        root = tree.getroot()
        edit = root.find('mutation/edits')
        for key, value in attributes.items():
            if value is None:
                edit.attrib.pop(key, None)
            else:
                edit.set(key, str(value))
        root.set('transformationValid', 'true')
        root.set('judgeApproved', 'true')
        tree.write(self.path, encoding='utf-8', xml_declaration=True)

    def test_read_case_reports_missing_span_attribute(self):
        self.corrupt(end=None)
        with self.assertRaisesRegex(AdapterError, r'mutation/edits\[1\].*missing end'):
            read_case(self.path)
        invalid, count = inspect(self.active)
        self.assertEqual(count, 0)
        self.assertEqual(len(invalid), 1)
        self.assertIn('missing end', invalid[0][1])

    def test_read_case_reports_noninteger_span(self):
        self.corrupt(start='[0,6]')
        with self.assertRaisesRegex(AdapterError, "start='\\[0,6\\]'.*must be integers"):
            read_case(self.path)

    def test_read_case_reports_out_of_bounds_span(self):
        self.corrupt(end=2000)
        with self.assertRaisesRegex(AdapterError, 'Invalid character span'):
            read_case(self.path)

    def test_checker_detects_invalid_but_does_not_modify(self):
        self.corrupt(start='[0,6]')
        before = self.path.read_bytes()
        invalid, count = inspect(self.active)
        self.assertEqual(len(invalid), 1)
        self.assertEqual(count, 0)
        self.assertEqual(before, self.path.read_bytes())

    def test_repair_backs_up_and_revokes_approval(self):
        self.corrupt(start='[0,6]', end=None)
        before = self.path.read_bytes()
        backup = self.directory / 'backups'
        count, errors = repair_invalid_spans(self.active, backup)
        self.assertEqual(errors, [])
        self.assertEqual(count, 1)
        self.assertEqual((backup / SAMPLE.name).read_bytes(), before)
        case = read_case(self.path)
        self.assertEqual(case.mr_id, 'mr5_polisemia')
        self.assertFalse(case.transformation_valid)
        self.assertFalse(case.judge_approved)
        self.assertTrue(case.edited_spans)
        self.assertEqual(inspect(self.active)[0], [])
        root = ET.parse(self.path).getroot()
        self.assertEqual(root.find('mutation').get('validInContext'), 'false')
        self.assertEqual(root.find('judge').get('approved'), 'false')
        self.assertIn('UNREVIEWED', root.get('notes', ''))

    def test_valid_case_is_not_rewritten(self):
        original = self.path.read_bytes()
        count, errors = repair_invalid_spans(self.active, self.directory / 'backup')
        self.assertEqual(count, 0)
        self.assertEqual(errors, [])
        self.assertEqual(self.path.read_bytes(), original)

    def test_does_not_repair_wrong_root(self):
        self.path.write_text('<Corpus />', encoding='utf-8')
        count, errors = repair_invalid_spans(self.active, self.directory / 'backup')
        self.assertEqual(count, 0)
        self.assertIn('incompatible root', errors[0])

    def test_cannot_repair_unrelated_invalid_case(self):
        tree = ET.parse(self.path)
        tree.getroot().set('operator', 'WRONG')
        tree.getroot().find('mutation/edits').attrib.pop('start')
        tree.write(self.path, encoding='utf-8', xml_declaration=True)
        before = self.path.read_bytes()
        count, errors = repair_invalid_spans(self.active, self.directory / 'backup')
        self.assertEqual(count, 0)
        self.assertIn('repair not applied', errors[0])
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
