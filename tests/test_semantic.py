import math
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from semantic import LocalSemanticIndex, MAX_NOTES

class SemanticTests(unittest.TestCase):
    def test_discovers_corpus_cooccurrence_without_shared_query_word(self):
        notes=[{'id':1,'title':'orchard','body':'apple fruit sweet'},
               {'id':2,'title':'garden','body':'apple orchard tree fruit'},
               {'id':3,'title':'botany','body':'tree forest leaves garden'},
               {'id':4,'title':'sea','body':'ocean water fish'},
               {'id':5,'title':'marine','body':'ocean fish coral water'},
               {'id':6,'title':'reef','body':'coral reef marine sea'}]
        results=LocalSemanticIndex(notes).search('apple')
        self.assertIn(3,[id for score,id in results]); self.assertNotIn(6,[id for score,id in results])
        self.assertTrue(all(math.isfinite(score) and 0<score<=1 for score,id in results))
        self.assertEqual(results,LocalSemanticIndex(notes).search('apple'))
    def test_unknown_words_and_empty_documents(self):
        index=LocalSemanticIndex([{'id':1,'title':'','body':''},{'id':2,'title':'test','body':'apple'}])
        self.assertEqual(index.search('absent'),[])
        self.assertEqual(LocalSemanticIndex([]).search('word'),[])
    def test_cancel_before_indexing(self):
        from threading import Event
        cancel=Event(); cancel.set()
        with self.assertRaisesRegex(RuntimeError,'cancelled'): LocalSemanticIndex([{'id':1,'title':'a','body':'b'}],cancel=cancel)
    def test_input_limit(self):
        with self.assertRaises(ValueError): LocalSemanticIndex([{'id':i,'title':'a','body':'b'} for i in range(MAX_NOTES+1)])

if __name__=='__main__': unittest.main()
