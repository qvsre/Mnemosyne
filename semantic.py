"""Small local latent-semantic index trained on a bounded note collection.

Uses TF-IDF and a low-rank approximation of its document Gram matrix. This is
corpus-specific statistical association, not a pretrained language model.
"""
import math
import random
from collections import Counter, defaultdict
from core import words

MAX_NOTES=200
MAX_TOKENS=400
MAX_TERMS=2000
MAX_DIMENSIONS=8


def _normalise(vector):
    norm=math.sqrt(sum(x*x for x in vector))
    return [x/norm for x in vector] if norm>1e-12 else None


def _orthogonalise(vector, basis):
    result=list(vector)
    for axis in basis:
        projection=sum(x*y for x,y in zip(result,axis))
        result=[x-projection*y for x,y in zip(result,axis)]
    return result


class LocalSemanticIndex:
    def __init__(self, notes, *, cancel=None):
        notes=list(notes)
        if len(notes)>MAX_NOTES: raise ValueError(f'Local semantic index supports at most {MAX_NOTES} active notes.')
        self.ids=[n['id'] for n in notes]
        n=len(notes); counts=[]; df=Counter()
        for note in notes:
            if cancel is not None and cancel.is_set(): raise RuntimeError('Concept indexing cancelled.')
            terms=Counter(words((note['title']+' '+note['body'])[:200_000])[:MAX_TOKENS])
            counts.append(terms); df.update(terms.keys())
        vocabulary={term for term,_ in sorted(df.items(),key=lambda item:(-item[1],item[0]))[:MAX_TERMS]}
        self.idf={term:math.log((n+1)/(df[term]+1))+1 for term in vocabulary}
        docs=[]; postings=defaultdict(list)
        for index,count in enumerate(counts):
            vector={term:(1+math.log(freq))*self.idf[term] for term,freq in count.items() if term in self.idf}
            norm=math.sqrt(sum(value*value for value in vector.values()))
            vector={term:value/norm for term,value in vector.items()} if norm else {}
            docs.append(vector)
            for term,value in vector.items(): postings[term].append((index,value))
        self.docs=docs
        gram=[[0.0]*n for _ in range(n)]
        for entries in postings.values():
            if cancel is not None and cancel.is_set(): raise RuntimeError('Concept indexing cancelled.')
            for i,x in entries:
                for j,y in entries: gram[i][j]+=x*y
        self.axes=[]; self.singular=[]
        rng=random.Random(71843)
        for _ in range(min(MAX_DIMENSIONS,max(0,n-1),max(1,int(math.sqrt(n))))):
            axis=_normalise(_orthogonalise([rng.uniform(-1,1) for _ in range(n)],self.axes))
            if axis is None: break
            for _ in range(15):
                if cancel is not None and cancel.is_set(): raise RuntimeError('Concept indexing cancelled.')
                product=[sum(x*y for x,y in zip(row,axis)) for row in gram]
                axis=_normalise(_orthogonalise(product,self.axes))
                if axis is None: break
            if axis is None: break
            product=[sum(x*y for x,y in zip(row,axis)) for row in gram]
            eigenvalue=sum(x*y for x,y in zip(axis,product))
            if eigenvalue<1e-9: break
            self.axes.append(axis); self.singular.append(math.sqrt(eigenvalue))

    def search(self,query,limit=30):
        counts=Counter(words(query)[:MAX_TOKENS]); q={term:(1+math.log(freq))*self.idf[term] for term,freq in counts.items() if term in self.idf}
        norm=math.sqrt(sum(value*value for value in q.values()))
        if not norm: return []
        q={term:value/norm for term,value in q.items()}
        lexical=[sum(value*doc.get(term,0.0) for term,value in q.items()) for doc in self.docs]
        if not self.axes: return sorted([(score,self.ids[i]) for i,score in enumerate(lexical) if score>0],reverse=True)[:limit]
        query_coordinates=[sum(axis[i]*lexical[i] for i in range(len(self.ids)))/sigma for axis,sigma in zip(self.axes,self.singular)]
        qnorm=math.sqrt(sum(x*x for x in query_coordinates))
        if qnorm<1e-10: return []
        results=[]
        for i,note_id in enumerate(self.ids):
            coords=[axis[i]*sigma for axis,sigma in zip(self.axes,self.singular)]
            dnorm=math.sqrt(sum(x*x for x in coords))
            if dnorm<1e-10: continue
            score=sum(x*y for x,y in zip(coords,query_coordinates))/(dnorm*qnorm)
            if score>0.05: results.append((min(1.0,score),note_id))
        return sorted(results,key=lambda item:(-item[0],item[1]))[:limit]
