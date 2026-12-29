import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from graph_tools import graph_view

class GraphViewTests(unittest.TestCase):
    def test_filter_neighborhood_and_components(self):
        notes=[{'id':i,'title':str(i)} for i in range(1,6)]
        edges=[(1,2,'link',1),(2,3,'suggestion',0.6),(4,5,'link',1)]
        nodes,shown,groups=graph_view(notes,edges,kind='link')
        self.assertEqual(len(shown),2); self.assertEqual(groups[1],groups[2]); self.assertNotEqual(groups[2],groups[3])
        self.assertEqual(groups[4],groups[5]); self.assertNotEqual(groups[1],groups[4])
        nodes,shown,groups=graph_view(notes,edges,center=2)
        self.assertEqual([n['id'] for n in nodes],[2,1,3]); self.assertEqual(len(shown),2)
        nodes,shown,groups=graph_view(notes,edges,center=2,kind='link')
        self.assertEqual({n['id'] for n in nodes},{1,2}); self.assertEqual(len(shown),1)
    def test_limit_and_invalid_filter(self):
        nodes,edges,groups=graph_view([{'id':i} for i in range(10)],[],limit=3)
        self.assertEqual(len(nodes),3)
        with self.assertRaises(ValueError): graph_view([],[],kind='unexpected')

if __name__=='__main__': unittest.main()
