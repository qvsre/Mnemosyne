import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tensions import potential_differences

class TensionTests(unittest.TestCase):
    def test_returns_sourced_candidates_not_assertions(self):
        notes=[{'id':1,'title':'First','body':'The system supports offline document access.'},
               {'id':2,'title':'Second','body':'The system does not support offline document access.'},
               {'id':3,'title':'Unrelated','body':'Plants grow slowly without direct sunlight.'}]
        pairs=potential_differences(notes)
        self.assertEqual(len(pairs),1); pair=pairs[0]
        self.assertEqual((pair['first_id'],pair['second_id']),(1,2)); self.assertIn('not',pair['second_text'])
    def test_no_negation_or_empty_input(self):
        self.assertEqual(potential_differences([]),[])
        self.assertEqual(potential_differences([{'id':1,'title':'a','body':'A small local library stores notes.'},{'id':2,'title':'b','body':'A small local library stores notes.'}]),[])

if __name__=='__main__': unittest.main()
