"""Independent v3 model/extraction tests. No TFG code or external spaCy model downloads."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
WORKSPACE=ROOT.parent
sys.path.insert(0,str(ROOT))
from nlp_gotten_adapter import (AdapterError, read_case, NlpGottenAdapter, FEATURE_KINDS,
    NS_URI, MR_IDS, RELATIVE_MRS, aligned_tokens, observations, to_wire, stripped_accents)

SAMPLES=WORKSPACE/'nldoc.gotten/model/illustrative_unreviewed'

class Token:
    def __init__(self,text,i,idx,pos,dep,head):
        self.text,self.i,self.idx,self.pos_,self.dep_,self.head_index=text,i,idx,pos,dep,head
        self.head=None

class Entity:
    def __init__(self,start,end,label):self.start,self.end,self.label_=start,end,label

class Doc:
    def __init__(self,words,pos=None,dep=None,heads=None,entities=(),vector=(1.,0.),annotations=('POS','DEP','ENT_IOB')):
        self._tokens=[];start=0
        for i,word in enumerate(words):
            s=self._tokens
            s.append(Token(word,i,start, (pos or ['NOUN']*len(words))[i],(dep or ['ROOT']*len(words))[i],(heads or list(range(len(words))))[i]))
            start+=len(word)+1
        for token in self._tokens:token.head=self._tokens[token.head_index]
        self.ents=[Entity(*t) for t in entities]
        self.noun_chunks=[]
        self.vector=vector
        self.annotations=set(annotations)
    def __iter__(self):return iter(self._tokens)
    def __len__(self):return len(self._tokens)
    def __getitem__(self,index):return self._tokens[index]
    def has_annotation(self,name):return name in self.annotations


def mock_case(**kwargs):
    p=ET.Element(f'{{{NS_URI}}}MetamorphicCase',{
        'name':'test','caseId':'1','familyId':'1','mrId':'mr2_numeros','operator':'NUMERIC_REPLACEMENT',
        'language':'es','transformationValid':'true','mutationApplied':'true','alignmentMode':'IDENTITY',
        **{k:str(v) for k,v in kwargs.items() if k not in ('source','followup','control','spans')}})
    ET.SubElement(p,'source',{'role':'SOURCE','text':kwargs.get('source','Precio 10.')})
    ET.SubElement(p,'followup',{'role':'FOLLOWUP','text':kwargs.get('followup','Precio 20.')})
    if kwargs.get('control'):ET.SubElement(p,'control',{'role':'CONTROL','text':kwargs['control']})
    mutation=ET.SubElement(p,'mutation',{'operator':p.attrib['operator']})
    for i,j in kwargs.get('spans',[(7,9)]):ET.SubElement(mutation,'edits',{'start':str(i),'end':str(j)})
    tmp=tempfile.NamedTemporaryFile(suffix='.model',delete=False)
    tmp.close()
    ET.ElementTree(p).write(tmp.name,encoding='utf-8',xml_declaration=True)
    return Path(tmp.name)


class FixtureTests(unittest.TestCase):
    def test_all_22_example_cases(self):
        for lang in ('es','en'):
            for mr in MR_IDS:
                with self.subTest(lang=lang,mr=mr):
                    c=read_case(SAMPLES/f'{lang}_{mr}.model')
                    self.assertEqual((c.language,c.mr_id),(lang,mr))
                    self.assertFalse(c.transformation_valid)
                    self.assertTrue(c.mutation_applied)
                    if mr in RELATIVE_MRS:self.assertTrue(c.control)
    def test_reject_old_pair_root(self):
        with self.assertRaisesRegex(AdapterError,'MetamorphicCase'):
            read_case(WORKSPACE/'nldoc.gotten/model/paired_examples_2026/es_mr1a_espacios_followup.model')
    def test_reject_wrong_operator(self):
        file=mock_case(operator='FOO')
        try:
            with self.assertRaisesRegex(AdapterError,'requires operator'):read_case(file)
        finally:file.unlink()
    def test_reject_invalid_spans(self):
        for spans in [[(1,500)],[(4,1)]]:
            file=mock_case(spans=spans)
            try:
                with self.assertRaisesRegex(AdapterError,'Invalid character span'):read_case(file)
            finally:file.unlink()
    def test_reject_missing_semantic_control(self):
        file=mock_case(mrId='mr4_antonimos',operator='ANTONYM_CONTRAST',spans=[])
        try:
            with self.assertRaisesRegex(AdapterError,'three distinct'):read_case(file)
        finally:file.unlink()
    def test_accent_special_cases(self):
        self.assertEqual(stripped_accents('MÁLAGA piñüí'),'malaga piñüi')
    def test_generic_curated_jsonl_export(self):
        sys.path.insert(0,str(WORKSPACE/'nldoc.gotten/tools'))
        from import_cases import convert
        key,doc=convert({'caseId':'other','language':'es','mrId':'mr2_numeros',
            'sourceText':'Cuesta 20.', 'followupText':'Cuesta 21.','edits':[[7,9]],
            'dataset':'custom corpus'},1)
        p=Path(tempfile.mktemp(suffix='.model'))
        try:
            doc.write(p,encoding='utf-8',xml_declaration=True)
            self.assertEqual(read_case(p).case_id,'other')
        finally:p.unlink()

class SignatureTests(unittest.TestCase):
    def setUp(self):
        self.file=mock_case(source='The cat sees 10', followup='The cat sees 20',spans=[(13,15)])
        self.case=read_case(self.file)
        self.a=Doc(['The','cat','sees','10'],pos=['DET','NOUN','VERB','NUM'],dep=['det','nsubj','ROOT','nummod'],heads=[1,2,2,2])
        self.b=Doc(['The','cat','sees','20'],pos=['DET','NOUN','VERB','NUM'],dep=['det','nsubj','ROOT','nummod'],heads=[1,2,2,2])
    def tearDown(self):self.file.unlink()
    def features(self,a=None,b=None):return observations(a or self.a,b or self.b,None,self.case,1.0)
    def test_equal_signatures(self):
        f=self.features()
        for left,right in [('ComparedPosSource','ComparedPosFollowup'),('ComparedDepsSource','ComparedDepsFollowup'),('ComparedHeadsSource','ComparedHeadsFollowup')]:
            self.assertEqual(f[left],f[right])
        self.assertEqual(f['AlignedCount'],4)
    def test_changed_pos_detectable_in_mrdsl(self):
        self.b[3].pos_='PROPN'
        f=self.features()
        self.assertNotEqual(f['ComparedPosSource'],f['ComparedPosFollowup'])
    def test_substituted_dep_is_not_compared(self):
        self.b[3].dep_='obj'
        self.assertEqual(self.features()['ComparedDepsSource'],self.features()['ComparedDepsFollowup'])
    def test_changed_dependency_detectable(self):
        self.b[1].dep_='obj'
        f=self.features()
        self.assertNotEqual(f['ComparedDepsSource'],f['ComparedDepsFollowup'])
    def test_changed_head_detectable(self):
        self.b[1].head=self.b[0]
        f=self.features()
        self.assertNotEqual(f['ComparedHeadsSource'],f['ComparedHeadsFollowup'])
    def test_ner_entity_label_and_bidirectional_check(self):
        self.a.ents=[Entity(1,2,'ORG')]
        self.b.ents=[Entity(1,2,'PERSON')]
        f=self.features()
        self.assertNotEqual(f['SourceEntitiesProjected'],f['FollowupEntitiesInTarget'])
        self.assertNotEqual(f['FollowupEntitiesProjected'],f['SourceEntitiesInOrigin'])
    def test_new_entity_detectable(self):
        self.b.ents=[Entity(1,2,'ORG')]
        f=self.features()
        self.assertEqual(f['SourceEntitiesProjected'],set())
        self.assertNotEqual(f['SourceEntitiesProjected'],f['FollowupEntitiesInTarget'])
    def test_no_vacuous_parse_if_annotations_missing(self):
        self.b.annotations=set()
        self.assertFalse(self.features()['HasPOS'])
        self.assertFalse(self.features()['HasDependencies'])
        self.assertFalse(self.features()['HasNER'])
    def test_wire_v3(self):
        f=self.features();wire=to_wire(f)
        self.assertTrue(wire.startswith('NLP_GOTTEN_V3\n'))
        self.assertEqual(len(wire.strip().splitlines()),len(FEATURE_KINDS)+1)

class RelativeTests(unittest.TestCase):
    def test_similarity_control_higher_and_lower(self):
        p=mock_case(mrId='mr4_antonimos',operator='ANTONYM_CONTRAST',source='good',followup='bad',control='nice',spans=[])
        try:
            c=read_case(p)
            a=Doc(['good'],vector=(1.,0.))
            b=Doc(['bad'],vector=(-1.,0.))
            ctrl=Doc(['nice'],vector=(0.9,0.1))
            f=observations(a,b,ctrl,c,0)
            self.assertTrue(f['HasDocumentVectors'])
            self.assertGreater(f['SimilarityControl'],f['SimilarityContrast'])
            b.vector=(1.,0.)
            f2=observations(a,b,ctrl,c,0)
            self.assertLess(f2['SimilarityControl'],f2['SimilarityContrast'])
            ctrl.vector=()
            self.assertFalse(observations(a,b,ctrl,c,0)['HasDocumentVectors'])
        finally:p.unlink()
    def test_not_reviewed_case_is_not_promoted(self):
        case=read_case(SAMPLES/'es_mr4_antonimos.model')
        self.assertFalse(case.judge_approved)

class StandaloneSpacyTests(unittest.TestCase):
    def test_blank_spacy_extracts_without_tfg_code(self):
        import spacy
        case=read_case(SAMPLES/'es_mr1a_espacios.model')
        adapter=NlpGottenAdapter('es_core_news_sm',nlp=spacy.blank('es'))
        result=adapter.analyse(case)
        self.assertEqual(set(result['features']),set(FEATURE_KINDS))
        self.assertFalse(result['features']['HasPOS'])
        self.assertNotIn('MRPass',result['features'])
        self.assertEqual(result['metadata']['comparison_decision'],'mrDSL-only')

if __name__=='__main__':unittest.main()
