"""Source-preserving contextual retrieval using local notes and revisions."""
import re
from collections import Counter
from core import LINK, words
from tensions import potential_differences

STOP={'a','an','the','and','or','is','are','was','were','to','of','in','on','for','with','by','it','its','this','that','from','as','at','be','has','have','can','will','not','no'}


def excerpt(text, terms, maximum=280):
    """Return an actual contiguous excerpt; never generate source content."""
    if not text: return ''
    best=(0,0)
    for match in re.finditer(r'[^\n.!?]+(?:[.!?]|$)',text[:100_000]):
        sentence=match.group(0)
        score=len(set(words(sentence))&terms)
        if score>best[0]: best=(score,match.start())
    start=best[1]
    return text[start:start+maximum].strip()


def build_context(vault, note_id, limit=30):
    """Return source-linked evidence, explanations and bounded review candidates."""
    if type(limit) is not int or not 1<=limit<=100: raise ValueError('Context limit must be between 1 and 100.')
    origin=vault.get(note_id)
    if not origin or origin['deleted']: raise ValueError('Active note not found.')
    notes=vault.notes_summary()
    terms={term for term in words(origin['title']+' '+origin['body'][:100_000]) if len(term)>2 and term not in STOP}
    source_terms=Counter(term for term in words(origin['title']+' '+origin['body'][:100_000]) if len(term)>2 and term not in STOP)
    titles={}
    for note in notes: titles.setdefault(note['title'].casefold(),[]).append(note)
    found={}
    def add(note, reason, score=None):
        if note['id']==note_id: return
        if note['id'] not in found:
            if len(found)>=limit: return
            detail=note if 'body' in note.keys() else vault.get(note['id'])
            found[note['id']]={'note_id':note['id'],'title':note['title'],'reasons':[],
                               'score':None,'excerpt':excerpt(detail['body'],terms)}
        item=found[note['id']]
        if reason not in item['reasons']: item['reasons'].append(reason)
        if score is not None: item['score']=score
    for target in LINK.findall(origin['body']):
        for note in titles.get(target.strip().casefold(),[]): add(note,'Explicit outgoing link')
    for note in vault.backlinks(note_id,limit=limit): add(note,'Explicit backlink')
    for note in vault.approved_relationships(note_id,limit=limit): add(note,'User-approved relationship')
    for score,note in vault.related(note_id): add(note,'Lexical overlap and feedback',score)
    revisions=vault.revisions(note_id)
    history=[]
    for revision in revisions[1:6]:
        history.append({'note_id':note_id,'revision_id':revision['id'],'title':revision['title'],
                        'created':revision['created'],'excerpt':excerpt(revision['body'],terms)})
    # Prioritize the accessed note and candidate sources; every result retains both IDs and text.
    candidate_ids=list(found)[:min(limit,20)]
    sample=[{'id':origin['id'],'title':origin['title'],'body':origin['body'][:40_000]}]
    for nid in candidate_ids:
        note=vault.get(nid); sample.append({'id':nid,'title':note['title'],'body':note['body'][:40_000]})
    differences=[p for p in potential_differences(sample,limit=20)
                 if p['first_id']==note_id or p['second_id']==note_id]
    return {'note_id':note_id,'sources':list(found.values())[:limit],
            'history':history,'possible_differences':differences,
            'concepts':[term for term,_ in source_terms.most_common(8)],
            'scope_note':f'Up to {limit} sources, five revisions and bounded comparisons; results are not exhaustive. Scores are suggestions, not facts.'}
