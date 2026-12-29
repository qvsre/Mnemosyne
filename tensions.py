"""Bounded linguistic prompts for review; not contradiction verification."""
import re
from core import words

NEGATION={'no','not','never','none','without','neither','cannot'}
STOP={'a','an','the','a','and','or','is','are','was','were','be','been','being','does','do','did','it','its','of','to','in','on','for','with','that','this','as','by','can','could','may','might','will','would','should','have','has','had'}


def potential_differences(notes, limit=50):
    """Find similarly worded statements with different negation, retaining sources.

    This English-only surface heuristic cannot determine factual disagreement,
    provenance, scope, time, sarcasm or which statement is correct.
    """
    sentences=[]
    for note in list(notes)[:100]:
        for sentence in re.split(r'(?<=[.!?])\s+|\n+',note['body'][:40_000]):
            sentence=sentence.strip()
            if not 10<=len(sentence)<=500: continue
            tokens=words(sentence); negative=bool(set(tokens)&NEGATION)
            terms={w[:-1] if w.endswith('s') and len(w)>4 else w for w in tokens if w not in STOP and w not in NEGATION and len(w)>2}
            if len(terms)>=3: sentences.append((note['id'],note['title'],sentence,negative,terms))
            if len(sentences)>=1000: break
        if len(sentences)>=1000: break
    result=[]; comparisons=0
    for index,left in enumerate(sentences):
        for right in sentences[index+1:]:
            if left[0]==right[0] or left[3]==right[3]: continue
            comparisons+=1
            if comparisons>50_000: return result
            overlap=len(left[4]&right[4]); union=len(left[4]|right[4])
            if overlap>=3 and overlap/union>=.6:
                result.append({'first_id':left[0],'first_title':left[1],'first_text':left[2],
                               'second_id':right[0],'second_title':right[1],'second_text':right[2]})
                if len(result)>=limit: return result
    return result
