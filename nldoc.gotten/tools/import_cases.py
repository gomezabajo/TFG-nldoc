#!/usr/bin/env python3
"""Import *curated* corpus transformations into standalone EMF MetamorphicCases.

Accepts JSONL independent of the TFG codebase; see docs/CASE_SCHEMA.md.
No automatic human validity or judge certification is inferred.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE.parent/'nldoc.processor'))
from nlp_gotten_adapter import MR_OPERATORS,RELATIVE_MRS
NS='http://www.example.org/nldoc';XMI='http://www.omg.org/XMI'
ET.register_namespace('nldoc',NS); ET.register_namespace('xmi',XMI)


def convert(record,index):
    relation=record['mrId'];lang=record['language']
    if relation not in MR_OPERATORS:raise ValueError('unknown mrId')
    if lang not in ('es','en'):raise ValueError('current spaCy model selection supports language es/en only')
    source=record['sourceText'];follow=record['followupText']
    if not source.strip() or not follow.strip() or source==follow:raise ValueError('source/follow-up must differ')
    control=record.get('controlText','')
    if relation in RELATIVE_MRS and (not control.strip() or len({source,follow,control})!=3):
        raise ValueError('semantic relation needs distinct controlText')
    key=str(record.get('caseId') or hashlib.sha256((source+follow+relation).encode()).hexdigest()[:16])
    case={'name':str(record.get('name',key)), 'caseId':key,'familyId':str(record.get('familyId',key)),
        'corpusId':str(record.get('corpusId','external')), 'documentId':str(record.get('documentId','')),
        'language':lang,'mrId':relation,'operator':MR_OPERATORS[relation],
        'mutationApplied':str(bool(record.get('mutationApplied',True))).lower(),
        'transformationValid':str(bool(record.get('transformationValid',False))).lower(),
        'judgeApproved':str(bool(record.get('judgeApproved',False))).lower(),
        'judgeControl':str(float(record.get('judgeControl',0.))),
        'judgeContrast':str(float(record.get('judgeContrast',0.))),
        'judgeDelta':str(float(record.get('judgeDelta',0.05))),
        'alignmentMode':'CASEFOLD' if relation=='mr1b_mayusculas' else
          'STRIP_ACCENTS' if relation=='mr8_tildes' and lang=='es' else 'IDENTITY',
        'notes':str(record.get('notes','Imported; review applicability and judge before counting'))}
    root=ET.Element(f'{{{NS}}}MetamorphicCase',{f'{{{XMI}}}version':'2.0',**case})
    for role,text in [('source',source),('followup',follow),('control',control)]:
        if text:ET.SubElement(root,role,{'role':role.upper(),'text':text,'language':lang})
    mut=ET.SubElement(root,'mutation',{'operator':MR_OPERATORS[relation],
        'intensity':str(record.get('intensity',1.)),'seed':str(record.get('seed',2026)),
        'applied':case['mutationApplied'],'validInContext':case['transformationValid']})
    for item in record.get('edits',[]):
        if not (isinstance(item,list) and len(item)==2 and all(isinstance(x,int) and not isinstance(x,bool) for x in item)
                and 0<=item[0]<=item[1]<=len(follow)):
            raise ValueError('edits must consist of valid [start,end] character positions in followup')
        ET.SubElement(mut,'edits',{'start':str(item[0]),'end':str(item[1]),'operation':MR_OPERATORS[relation]})
    if relation not in RELATIVE_MRS and not mut.findall('edits'):
        raise ValueError('structural relations require edits [start,end]')
    for lex in record.get('lexicalChanges',[]):
        ET.SubElement(mut,'lexicalChanges',{k:str(v) for k,v in lex.items() if k in (
            'original','replacement','lemma','synset','sense','partOfSpeech','zipfOriginal',
            'zipfReplacement','validSense','wordnetLanguage')})
    if relation in RELATIVE_MRS:
        ET.SubElement(root,'judge',{'model':str(record.get('judgeModel','unspecified')),
            'scoreControl':case['judgeControl'],'scoreContrast':case['judgeContrast'],
            'margin':case['judgeDelta'],'approved':case['judgeApproved']})
    ET.SubElement(root,'provenance',{k:str(record.get(k,'')) for k in (
        'dataset','datasetVersion','language','licence','sourceURI','split','sampleId','generator',
        'generatorVersion','reviewer','reviewDate')})
    ET.indent(root,space='  ')
    return key,ET.ElementTree(root)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jsonl',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    args.out.mkdir(parents=True,exist_ok=True)
    n=0
    for index,line in enumerate(args.jsonl.read_text(encoding='utf8').splitlines(),1):
        if not line.strip():continue
        try:
            key,doc=convert(json.loads(line),index)
            name=re.sub('[^A-Za-z0-9_-]','_',key)
            out=args.out/(f'{name}.model')
            if out.exists():raise ValueError('duplicate case ID/file')
            doc.write(out,encoding='utf-8',xml_declaration=True)
            n+=1
        except (ValueError,KeyError,TypeError) as exc:
            parser.error(f'JSONL line {index}: {exc}')
    print(f'Imported {n} curated input cases into {args.out}')

if __name__=='__main__':main()
