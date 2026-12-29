import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import Vault
from context_builder import build_context,excerpt

class ContextTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.v=Vault(Path(self.temp.name)/'context.sqlite')
    def tearDown(self): self.v.close(); self.temp.cleanup()
    def test_explicit_backlinks_feedback_and_history_are_sourced(self):
        origin=self.v.save('Atlas','The system supports offline document access. [[Manual]]')
        manual=self.v.save('Manual','Offline document access is available here.')
        backlink=self.v.save('Glossary','See [[Atlas]] for offline access.')
        approved=self.v.save('Approved','A completely unrelated observation.')
        self.v.set_feedback(origin,approved,1)
        self.v.save('Atlas','The system supports offline document access. [[Manual]] Added history.',note_id=origin)
        context=build_context(self.v,origin); sources={item['note_id']:item for item in context['sources']}
        self.assertIn('Explicit outgoing link',sources[manual]['reasons'])
        self.assertIn('Explicit backlink',sources[backlink]['reasons'])
        self.assertIn('User-approved relationship',sources[approved]['reasons'])
        self.assertTrue(context['history']); self.assertEqual(context['history'][0]['note_id'],origin)
        self.assertIn(context['history'][0]['excerpt'],self.v.revisions(origin)[1]['body'])
        for item in context['sources']: self.assertIn(item['excerpt'],self.v.get(item['note_id'])['body'])
    def test_rejected_suggestion_not_returned_without_explicit_link(self):
        a=self.v.save('One','shared forest tree'); b=self.v.save('Two','shared forest tree')
        self.v.set_feedback(a,b,-1)
        self.assertNotIn(b,[item['note_id'] for item in build_context(self.v,a)['sources']])
    def test_possible_difference_retains_both_sources(self):
        a=self.v.save('First','The system supports offline document access.')
        b=self.v.save('Second','The system does not support offline document access.')
        self.v.set_feedback(a,b,1)
        pair=build_context(self.v,a)['possible_differences'][0]
        self.assertEqual({pair['first_id'],pair['second_id']},{a,b})
        self.assertIn(pair['first_text'],self.v.get(pair['first_id'])['body'])
        self.assertIn(pair['second_text'],self.v.get(pair['second_id'])['body'])
    def test_empty_and_trashed_source(self):
        a=self.v.save('Empty',''); self.assertEqual(build_context(self.v,a)['sources'],[])
        self.v.trash(a)
        with self.assertRaises(ValueError): build_context(self.v,a)
        self.assertEqual(excerpt('',{'word'}),'')

if __name__=='__main__': unittest.main()
