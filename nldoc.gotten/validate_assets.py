#!/usr/bin/env python3
"""Validate EMF serialization, mrDSL/bridge contract and model-encoded MR semantics.

This checks generated XML AST semantics, NOT Xtext grammar or Eclipse evaluator.
"""
from __future__ import annotations
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

PROJECT=Path(__file__).resolve().parent
ROOT=PROJECT.parent
sys.path.insert(0,str(ROOT/'nldoc.processor'))
from nlp_gotten_adapter import FEATURE_KINDS,MR_IDS,MR_OPERATORS,read_case
XSI='http://www.w3.org/2001/XMLSchema-instance'
ECORE='http://www.eclipse.org/emf/2002/Ecore'
GOTTEN='http://gotten/1.0'
CONTRACT=json.loads((PROJECT/'tools/mr_contract.json').read_text())


def ensure(condition,reason):
    if not condition:raise AssertionError(reason)


def validate_ecore():
    root=ET.parse(PROJECT/'model/nldoc.ecore').getroot()
    ensure(root.tag==f'{{{ECORE}}}EPackage','not an EPackage')
    cls={x.get('name'):x for x in root.findall('eClassifiers')}
    for name in ('Corpus','Document','Section','Paragraph','Sentence','Token',
            'MetamorphicCase','TextVariant','MutationEvidence','TextEdit','LexicalChange','AlignmentOverride',
            'JudgeEvidence','CorpusProvenance','ReferenceToken','ReferenceEntity',
            'NLPAnalysis','ObservedToken','ObservedEntity','ObservedChunk','AlignedToken'):
        ensure(name in cls,'missing EClass '+name)
    for name,obj in cls.items():
        attrs=[f.get('name') for f in obj.findall('eStructuralFeatures')]
        ensure(len(attrs)==len(set(attrs)),f'duplicate EStructuralFeatures in {name}')
        for f in obj.findall('eStructuralFeatures'):
            typ=f.get('eType','')
            if typ.startswith('#//'):ensure(typ[3:] in cls,'dangling ref '+name+'.'+f.get('name',''))
    child={s.get('name') for s in cls['MetamorphicCase'].findall('eStructuralFeatures')}
    ensure({'source','followup','control','mutation','judge','analysisResults','alignmentObservations'} <=child,'missing case concepts')
    return len(cls)


def typed_feature_lists(root):
    defs=root.findall('featureDefinitions')
    ensure(len(defs)==2,'input/output feature definitions missing')
    ins=[(f.get('name'),f.get('dataType','Boolean')) for f in defs[0].findall('features')]
    outs=[(f.get('name'),f.get('dataType','Boolean')) for f in defs[1].findall('features')]
    for f in defs[0].findall('features'):
        ensure(f.find('featureType').get('href')=='nldoc.ecore#//MetamorphicCase','wrong OCL context')
        attr=f.find('.//structuralFeature')
        ensure(attr is not None,'missing OCL attribute')
        ensure(attr.get('href').endswith('/'+dict((n,p) for n,_,p in CONTRACT['inputs'])[f.get('name')]),'wrong OCL path')
    return ins,outs


def serialized_eval(elem,inputs,outputs,ref_features):
    kind=elem.get(f'{{{XSI}}}type')
    if kind=='gotten:AtomicExpression':
        ref=elem.get('feature','')
        m=re.fullmatch(r'//@featureDefinitions\.([01])/@features\.(\d+)',ref)
        ensure(m is not None,'invalid atomic feature reference '+ref)
        ix,idx=int(m[1]),int(m[2]);names=inputs if ix==0 else outputs
        ensure(0<=idx<len(names),'feature index out of range')
        ensure(elem.get('model')=='//@definition/@metamodel.0/@instances.0','unexpected alias')
        key=names[idx][0]
        ref_features.add(key)
        return ('I' if ix==0 else 'O',key)
    if kind=='gotten:LiteralExpression':
        if 'stringLiteral' in elem.attrib:return ('L',elem.attrib['stringLiteral'])
        if 'intLiteral' in elem.attrib:return ('L',int(elem.attrib['intLiteral']))
        raise AssertionError('unrecognised literal')
    ensure(kind=='gotten:MetamorphicExpression','unsupported expression '+str(kind))
    left=elem.find('exp1');right=elem.find('exp2');op=elem.find('opType')
    ensure(left is not None and right is not None and op is not None,'malformed binary expression')
    return (op.text,serialized_eval(left,inputs,outputs,ref_features),serialized_eval(right,inputs,outputs,ref_features))


def compute(expr,iv,ov):
    op=expr[0]
    if op=='L':return expr[1]
    if op=='I':return iv[expr[1]]
    if op=='O':return ov[expr[1]]
    left=compute(expr[1],iv,ov)
    if op=='and' and not left:return False
    right=compute(expr[2],iv,ov)
    return {
        'and':lambda:bool(left and right), 'or':lambda:bool(left or right),
        '==':lambda:left==right,'<>':lambda:left!=right,
        '>':lambda:left>right,'>=':lambda:left>=right,
        '-':lambda:left-right,
    }[op]()


def validate_dsl_xml():
    root=ET.parse(PROJECT/'model/nldoc.model').getroot()
    ensure(root.tag==f'{{{GOTTEN}}}GottenEnvironment','not GottenEnvironment')
    meta=root.find('definition/metamodel')
    ensure(meta.get('metamodel')=='/nldoc.gotten/model/nldoc.ecore','metamodel path')
    ensure([x.get('name') for x in meta.findall('instances')]==['c1'],'one complete case model must be used')
    ensure(meta.find('model').get('model')=='/nldoc.gotten/model/mrcases','wrong model directory')
    ins,outs=typed_feature_lists(root)
    ensure(ins==[(n,t) for n,t,_ in CONTRACT['inputs']],'input contract drift')
    ensure(outs==[tuple(x) for x in CONTRACT['outputs']],'output contract drift')
    kind_map={'Set':'SET','Int':'INT','Double':'DOUBLE','Boolean':'BOOL','String':'STRING'}
    ensure({n:kind_map[k] for n,k in outs}==FEATURE_KINDS,'Python-vs-Gotten contract drift')
    dsl=(PROJECT/'src/nldoc.gotten').read_text(encoding='utf8')
    ensure('MRPass' not in dsl and 'MRApplicable' not in dsl,'old Python oracle referenced')
    ensure(len(re.findall(r'\s\w+ = \[',dsl))==11,'expected 11 textual MRs')
    for name,kind in outs:ensure(f'{name}: {kind}' in dsl,f'missing DSL output {name}')
    rules=root.findall('rules')
    ensure(len(rules)==11,'expected 11 XML MRs')
    for rule,(mr,name,operator,kind) in zip(rules,CONTRACT['relations']):
        ensure(rule.get('name')==name,'rule name mismatch')
        ensure(name+' = [' in dsl,'missing mrDSL rule')
        refs=set();lhs=serialized_eval(rule.find('leftHandSide'),ins,outs,refs)
        rhs=serialized_eval(rule.find('rightHandSide'),ins,outs,refs)
        required={'RelationId','Operation','ValidTransformation','MutationApplied'}
        ensure(required<=refs,'missing MR guard '+name)
        expected_extra=({'JudgeApproved','JudgeControl','JudgeContrast','JudgeDelta',
            'HasDocumentVectors','SimilarityControl','SimilarityContrast'} if kind=='REL' else
            {'HasPOS','HasDependencies','HasAlignedTokens','ComparedPosSource','ComparedPosFollowup',
            'ComparedDepsSource','ComparedDepsFollowup','ComparedHeadsSource','ComparedHeadsFollowup'})
        if kind=='NER':expected_extra|={'HasNER','SourceEntitiesProjected','FollowupEntitiesInTarget',
            'FollowupEntitiesProjected','SourceEntitiesInOrigin'}
        ensure(expected_extra<=refs,'missing MR output comparison '+name)
        iv={n:False if typ=='Boolean' else 0.0 if typ=='Double' else '' for n,typ in ins}
        iv.update({'RelationId':mr,'Operation':operator,'ValidTransformation':True,'MutationApplied':True,
                    'JudgeApproved':True,'JudgeControl':0.9,'JudgeContrast':0.5,'JudgeDelta':0.05})
        ov={n:True if typ=='Boolean' else set() if typ=='Set' else 0.0 for n,typ in outs}
        ov.update({'HasAlignedTokens':True,'HasPOS':True,'HasDependencies':True,'HasNER':True,
                   'HasDocumentVectors':True,'SimilarityControl':0.8,'SimilarityContrast':0.2})
        for n,typ in outs:
            if typ=='Set':ov[n]={'test:GOOD'}
        ensure(compute(lhs,iv,ov) is True,'case should be eligible '+name)
        ensure(compute(rhs,iv,ov) is True,'positive observation should satisfy '+name)
        if kind=='REL':ov['SimilarityContrast']=0.95
        else:ov['ComparedPosFollowup']={'test:FAIL'}
        ensure(compute(rhs,iv,ov) is False,'negative observation not caught '+name)
        iv['ValidTransformation']=False
        ensure(compute(lhs,iv,ov) is False,'unreviewed case should be ineligible '+name)
        iv['ValidTransformation']=True
        if kind=='REL':
            iv['JudgeControl']=0.51;iv['JudgeContrast']=0.50
            ensure(compute(lhs,iv,ov) is False,'judge below delta must be ineligible')
    return len(rules)


def validate_examples():
    files=list((PROJECT/'model/illustrative_unreviewed').glob('*.model'))
    ensure(len(files)==22,'expected 11x2 examples')
    for lang in ('es','en'):
        for mr in MR_IDS:
            q=PROJECT/'model/illustrative_unreviewed'/f'{lang}_{mr}.model'
            c=read_case(q)
            ensure(c.mr_id==mr and c.language==lang and c.operator==MR_OPERATORS[mr],'bad case '+str(q))
            ensure(not c.transformation_valid and c.mutation_applied,'unreviewed examples must be disabled')
    return len(files)

def validate_active_models():
    from tools.check_active_cases import inspect
    invalid, count = inspect(PROJECT / 'model/mrcases')
    ensure(not invalid, 'Incompatible model(s) in active model/mrcases: '
           + '; '.join(f'{p.name}: {reason}' for p, reason in invalid)
           + '. Run tools/check_active_cases.py --quarantine before Eclipse build.')
    return count

if __name__=='__main__':
    print('Ecore classifiers:',validate_ecore())
    print('Serialized and textual Gotten MRs:',validate_dsl_xml())
    print('Valid bilingual illustrative case models:',validate_examples())
    print('Active MetamorphicCase models:',validate_active_models())
    print('PASS: all static contracts and positive/negative serialized expression semantics')
    print('NOT TESTED: Gotten Xtext parser, Eclipse EMF model loading and end-to-end evaluator')
