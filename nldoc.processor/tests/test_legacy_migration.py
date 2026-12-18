"""Regression for Eclipse failure: legacy Corpus loaded by MetamorphicCase processor."""
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

WORKSPACE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKSPACE / 'nldoc.gotten/tools'))
sys.path.insert(0, str(WORKSPACE / 'nldoc.processor'))

from check_active_cases import inspect
from migrate_legacy_cases import changed_spans, make_record, migrate
from nlp_gotten_adapter import read_case

LEGACY = WORKSPACE / 'nldoc.gotten/model/paired_examples_2026'
MODEL = LEGACY / 'en_mr10_infrecuente_followup.model'

class LegacyMigrationTests(unittest.TestCase):
    def test_corpus_root_is_incompatible(self):
        root = ET.parse(MODEL).getroot()
        self.assertEqual(root.tag.rsplit('}', 1)[-1], 'Corpus')
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'en_mr10_infrecuente_followup.model'
            path.write_bytes(MODEL.read_bytes())
            invalid, good = inspect(Path(d))
            self.assertEqual(good, 0)
            self.assertEqual(len(invalid), 1)
            self.assertIn('expected MetamorphicCase', invalid[0][1])

    def test_migrate_supplied_mr10_root_and_recomputed_span(self):
        with tempfile.TemporaryDirectory() as d:
            converted = migrate(MODEL, Path(d))
            self.assertEqual(len(converted), 1)
            case = read_case(converted[0])
            self.assertEqual(case.mr_id, 'mr10_infrecuente')
            self.assertEqual(case.source, 'The professor explains the lesson to students.')
            self.assertEqual(case.followup, 'The instructor explains the lesson to students.')
            self.assertFalse(case.transformation_valid)
            self.assertFalse(case.judge_approved)
            self.assertEqual(list(case.edited_spans), [(4,14)])
            invalid, good = inspect(Path(d))
            self.assertEqual(invalid, [])
            self.assertEqual(good, 1)

    def test_migrate_all_22_legacy_followups(self):
        with tempfile.TemporaryDirectory() as d:
            converted = migrate(LEGACY, Path(d))
            self.assertEqual(len(converted), 22)
            for path in converted:
                case = read_case(path)
                self.assertFalse(case.transformation_valid)
                self.assertFalse(case.judge_approved)
                self.assertTrue(case.mutation_applied)

    def test_refuse_migration_into_active_folder(self):
        active = WORKSPACE / 'nldoc.gotten/model/mrcases'
        with self.assertRaisesRegex(ValueError, 'Refusing to populate active'):
            migrate(MODEL, active)

    def test_insert_and_delete_spans(self):
        self.assertEqual(changed_spans('a b', 'a  b'), [[1, 3]])
        self.assertEqual(changed_spans('a b', 'a '), [[2, 2]])

if __name__ == '__main__':
    unittest.main()
