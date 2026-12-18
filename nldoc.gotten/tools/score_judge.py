#!/usr/bin/env python3
"""Optional independent semantic judge; writes *scores*, never approves cases.

Installed separately: pip install sentence-transformers torch. Downloads a pinned
multilingual judge if absent. Curator must review and set judgeApproved/validity.
"""
import argparse
from functools import lru_cache
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

MODEL='sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
REVISION='e8f8c211226b894fcb81acc59f3b34ba3efd5f42'

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases',type=Path,required=True,help='Directory containing *.model cases')
    p.add_argument('--delta',type=float,default=0.05)
    args=p.parse_args(argv)
    if args.delta<0 or args.delta>1:p.error('--delta must be in [0,1]')
    import torch
    import numpy as np
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True,warn_only=True)
    torch.manual_seed(0)
    judge=SentenceTransformer(MODEL,revision=REVISION,device='cpu')
    judge.eval()
    @lru_cache(maxsize=50000)
    def embed(text):
        # one text per embedding to avoid batch padding effects
        return np.asarray(judge.encode([text],convert_to_numpy=True,show_progress_bar=False)[0],dtype='float64')
    def cosine(a,b):
        x=embed(a);y=embed(b);norm=float(np.linalg.norm(x)*np.linalg.norm(y))
        return float(np.dot(x,y)/norm) if norm else 0.0
    num=0
    for file in sorted(args.cases.glob('*.model')):
        doc=ET.parse(file);root=doc.getroot();control=root.find('control')
        if control is None:continue
        source=root.find('source');follow=root.find('followup')
        jc=cosine(source.attrib['text'],control.attrib['text'])
        jx=cosine(source.attrib['text'],follow.attrib['text'])
        root.set('judgeControl',repr(jc));root.set('judgeContrast',repr(jx));root.set('judgeDelta',repr(args.delta))
        # Explicitly NOT automatically certified, even if the numeric margin passes.
        root.set('judgeApproved','false')
        judge_el=root.find('judge')
        if judge_el is None:judge_el=ET.SubElement(root,'judge')
        judge_el.set('model',MODEL);judge_el.set('modelVersion',REVISION)
        judge_el.set('scoreControl',repr(jc));judge_el.set('scoreContrast',repr(jx))
        judge_el.set('margin',repr(args.delta));judge_el.set('approved','false')
        judge_el.set('notes','Scores computed independently. Human review and approval still required.')
        ET.indent(root,space='  ')
        doc.write(file,encoding='utf-8',xml_declaration=True)
        num+=1
        print(f'{file.name}: judge control={jc:.4f} contrast={jx:.4f} margin={jc-jx:.4f} eligible_numeric={jc-jx>=args.delta}')
    print(f'Scored {num} triplets. No case was automatically approved.')

if __name__=='__main__':main()
