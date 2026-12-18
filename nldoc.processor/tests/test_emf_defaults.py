"""Regression: EMF suppresses zero-valued EInt attributes on Resource.save()."""
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

PROCESSOR=Path(__file__).resolve().parents[1]
WORKSPACE=PROCESSOR.parent
sys.path.insert(0,str(PROCESSOR))
from nlp_gotten_adapter import AdapterError, read_case

SAMPLE=WORKSPACE/'nldoc.gotten/model/migrated_unreviewed/en_mr5_polisemia_followup.model'

class EmfDefaultTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'emf-snapshot.xmi'
        self.tree=ET.parse(SAMPLE)
        self.original=read_case(SAMPLE)

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self, **changes):
        edit=self.tree.getroot().find('mutation/edits')
        for key, value in changes.items():
            if value is None:edit.attrib.pop(key, None)
            else:edit.set(key,str(value))
        self.tree.write(self.path,encoding='utf-8',xml_declaration=True)

    def test_missing_zero_start_allowed_only_for_emf_snapshot(self):
        self.assertEqual(self.original.edited_spans[0],(0,2))
        self.snapshot(start=None)
        with self.assertRaisesRegex(AdapterError,'missing start'):
            read_case(self.path)
        case=read_case(self.path,emf_serialized=True)
        self.assertEqual(case.edited_spans,self.original.edited_spans)

    def test_missing_zero_end_allowed_only_for_emf_snapshot(self):
        self.snapshot(start=0,end=None)
        case=read_case(self.path,emf_serialized=True)
        self.assertEqual(case.edited_spans[0],(0,0))
        with self.assertRaisesRegex(AdapterError,'missing end'):
            read_case(self.path)

    def test_missing_both_uses_emf_zero_defaults(self):
        self.snapshot(start=None,end=None)
        case=read_case(self.path,emf_serialized=True)
        self.assertEqual(case.edited_spans[0],(0,0))

    def test_nonnumeric_and_out_of_range_still_rejected(self):
        for bad in ({'start':'[0,6]'},{'end':100000}):
            self.tree=ET.parse(SAMPLE)
            self.snapshot(**bad)
            with self.assertRaises(AdapterError):read_case(self.path,emf_serialized=True)

    def test_preflight_checker_stays_strict(self):
        self.snapshot(start=None)
        sys.path.insert(0,str(WORKSPACE/'nldoc.gotten/tools'))
        from check_active_cases import inspect
        invalid,count=inspect(Path(self.temp.name))
        # The checker only scans .model files; mirror the XMI in that form.
        new_path=Path(self.temp.name)/'emf.model'
        new_path.write_bytes(self.path.read_bytes())
        invalid,count=inspect(Path(self.temp.name))
        self.assertEqual(count,0)
        self.assertEqual(len(invalid),1)
        self.assertIn('missing start',invalid[0][1])

if __name__=='__main__':unittest.main()
