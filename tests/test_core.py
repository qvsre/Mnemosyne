import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import Vault, similarity

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'vault.sqlite'; self.v=Vault(self.path)
    def tearDown(self): self.v.close(); self.tmp.cleanup()
    def test_save_search_trash_restore(self):
        a=self.v.save('Café','A multilingual mémoire of stars',tags='astronomy')
        self.assertEqual(self.v.search('mémoire')[0]['id'],a)
        self.assertEqual(self.v.search('" OR *'),[])
        self.v.trash(a); self.assertFalse(self.v.search('stars')); self.v.trash(a,False); self.assertTrue(self.v.search('stars'))
    def test_revisions_are_non_destructive(self):
        a=self.v.save('First','one'); self.v.save('Second','two',note_id=a)
        first=self.v.revisions(a)[-1]; self.v.restore_revision(first['id'])
        self.assertEqual(self.v.get(a)['body'],'one'); self.assertEqual(len(self.v.revisions(a)),3)
    def test_revision_restore_rejects_concurrent_edit(self):
        from unittest.mock import patch
        a=self.v.save('First','one'); self.v.save('Second','two',note_id=a)
        revision=self.v.revisions(a)[-1]['id']; original=self.v.save
        other=Vault(self.path)
        try:
            def concurrent_save(*args,**kwargs):
                other.save('Concurrent','preserve this edit',note_id=a)
                return original(*args,**kwargs)
            with patch.object(self.v,'save',side_effect=concurrent_save):
                with self.assertRaisesRegex(ValueError,'changed in another window'): self.v.restore_revision(revision)
            self.assertEqual(self.v.get(a)['body'],'preserve this edit')
        finally: other.close()
    def test_feedback_and_related(self):
        a=self.v.save('Stars','stars and planets'); b=self.v.save('Planets','planets and stars')
        self.assertGreater(similarity('stars','stars'),0.99); self.assertTrue(self.v.related(a))
        self.v.set_feedback(a,b,-1); self.assertFalse(self.v.related(a))
        self.v.set_feedback(a,b,1); self.assertTrue(self.v.related(a))
    def test_backup_consistent_and_no_overwrite(self):
        self.v.save('Note','original'); p=Path(self.tmp.name)/'backup.sqlite'; self.v.backup(p)
        with self.assertRaises(FileExistsError): self.v.backup(p)
        copy=Vault(p)
        try: self.assertEqual(copy.notes()[0]['body'],'original'); self.assertEqual(copy.db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        finally: copy.close()
    def test_invalid_inputs_and_parameterization(self):
        with self.assertRaises(ValueError): self.v.save('','test')
        a=self.v.save("'; DROP TABLE notes;--",'ok'); self.assertEqual(self.v.get(a)['body'],'ok')
        with self.assertRaises(ValueError): self.v.save('x','a'*2_000_001)
    def test_graph_links_backlinks_and_trash(self):
        a=self.v.save('Alpha','See [[Beta]] and shared words')
        b=self.v.save('Beta','shared words')
        nodes,edges=self.v.graph()
        self.assertIn((a,b,'link',1.0),edges)
        self.assertEqual([n['id'] for n in self.v.backlinks(b)],[a])
        self.v.trash(b)
        self.assertFalse(any(b in (edge[0],edge[1]) for edge in self.v.graph()[1]))
    def test_observations_are_suggestions(self):
        a=self.v.save('A','Why is this?')
        observations=self.v.observations()
        self.assertTrue(any(n==a and 'Question' in reason for n,reason in observations))
        self.assertTrue(any(n==a and 'No connections' in reason for n,reason in observations))
    def test_portable_roundtrip_and_existing_destination(self):
        a=self.v.save('Résumé','Unicode and [[other]]',tags='one'); self.v.save('Updated','second',note_id=a)
        b=self.v.save('other','example'); self.v.set_feedback(a,b,-1); self.v.trash(b)
        export=Path(self.tmp.name)/'export.json'; dest=Path(self.tmp.name)/'restored.sqlite'
        self.v.export_portable(export)
        with self.assertRaises(FileExistsError): self.v.export_portable(export)
        Vault.import_portable(export,dest)
        copy=Vault(dest)
        try:
            self.assertEqual(copy.get(a)['title'],'Updated'); self.assertEqual(len(copy.revisions(a)),2)
            self.assertTrue(copy.get(b)['deleted']); self.assertEqual(copy.db.execute('SELECT value FROM feedback').fetchone()[0],-1)
            self.assertEqual(copy.search('second')[0]['id'],a)
        finally: copy.close()
        with self.assertRaises(FileExistsError): Vault.import_portable(export,dest)
    def test_malformed_export_does_not_create_vault(self):
        p=Path(self.tmp.name)/'bad.json'; target=Path(self.tmp.name)/'no.sqlite'
        p.write_text('{"format":"mnemosyne-v1","notes":[{}],"revisions":[],"feedback":[]}')
        with self.assertRaises(ValueError): Vault.import_portable(p,target)
        self.assertFalse(target.exists())
    def test_attachment_roundtrip_and_no_overwrite(self):
        a=self.v.save('Note','Text'); src=Path(self.tmp.name)/'source.bin'; src.write_bytes(b'\x00hello\xff')
        aid=self.v.add_attachment(a,src); self.assertEqual(self.v.attachments(a)[0]['size'],7)
        output=Path(self.tmp.name)/'copy.bin'; self.v.export_attachment(aid,output); self.assertEqual(output.read_bytes(),src.read_bytes())
        with self.assertRaises(FileExistsError): self.v.export_attachment(aid,output)
        export=Path(self.tmp.name)/'portable.json'; dest=Path(self.tmp.name)/'restored.db'; self.v.export_portable(export); Vault.import_portable(export,dest)
        restored=Vault(dest)
        try:
            copied=Path(self.tmp.name)/'restored.bin'; restored.export_attachment(restored.attachments(a)[0]['id'],copied); self.assertEqual(copied.read_bytes(),src.read_bytes())
        finally: restored.close()
    def test_attachment_rejects_symlink(self):
        import os
        if not hasattr(os,'O_NOFOLLOW'): self.skipTest('O_NOFOLLOW unavailable')
        a=self.v.save('Note','Text'); src=Path(self.tmp.name)/'source'; src.write_text('data'); link=Path(self.tmp.name)/'link'; link.symlink_to(src)
        with self.assertRaises(OSError): self.v.add_attachment(a,link)
    def test_revision_restores_folder_and_tags(self):
        a=self.v.save('Title','one','old','alpha'); self.v.save('Title','two','new','beta',a)
        self.v.restore_revision(self.v.revisions(a)[-1]['id']); row=self.v.get(a)
        self.assertEqual((row['body'],row['folder'],row['tags']),('one','old','alpha'))
    def test_rejects_unknown_database_without_modifying_it(self):
        path=Path(self.tmp.name)/'other.db'; db=sqlite3.connect(path); db.execute('CREATE TABLE private(value)'); db.execute('INSERT INTO private VALUES (42)'); db.commit(); db.close()
        with self.assertRaises(ValueError): Vault(path)
        db=sqlite3.connect(path)
        try: self.assertEqual(db.execute('SELECT value FROM private').fetchone()[0],42); self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],0)
        finally: db.close()
    def test_refuses_future_version(self):
        path=Path(self.tmp.name)/'future.db'; db=sqlite3.connect(path); db.execute('PRAGMA user_version=99'); db.close()
        with self.assertRaises(ValueError): Vault(path)
    def test_migrates_version_one_without_losing_history(self):
        path=Path(self.tmp.name)/'old.db'; db=sqlite3.connect(path)
        db.executescript("""
        CREATE TABLE notes(id INTEGER PRIMARY KEY,title TEXT NOT NULL,body TEXT NOT NULL,folder TEXT NOT NULL DEFAULT '',tags TEXT NOT NULL DEFAULT '',updated REAL NOT NULL,deleted INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE revisions(id INTEGER PRIMARY KEY,note_id INTEGER NOT NULL REFERENCES notes(id),title TEXT NOT NULL,body TEXT NOT NULL,created REAL NOT NULL);
        CREATE TABLE feedback(a INTEGER NOT NULL REFERENCES notes(id),b INTEGER NOT NULL REFERENCES notes(id),value INTEGER NOT NULL,PRIMARY KEY(a,b));
        CREATE VIRTUAL TABLE notes_fts USING fts5(title,body,tags,content='notes',content_rowid='id');
        CREATE TRIGGER notes_ai AFTER INSERT ON notes BEGIN INSERT INTO notes_fts(rowid,title,body,tags) VALUES(new.id,new.title,new.body,new.tags); END;
        CREATE TRIGGER notes_au AFTER UPDATE ON notes BEGIN INSERT INTO notes_fts(notes_fts,rowid,title,body,tags) VALUES('delete',old.id,old.title,old.body,old.tags); INSERT INTO notes_fts(rowid,title,body,tags) VALUES(new.id,new.title,new.body,new.tags); END;
        INSERT INTO notes VALUES(1,'Earlier','body','folder','tag',1,0);
        INSERT INTO revisions VALUES(1,1,'Earlier','body',1);
        PRAGMA user_version=1;
        """); db.close()
        migrated=Vault(path)
        try:
            self.assertEqual(migrated.db.execute('PRAGMA user_version').fetchone()[0],4)
            self.assertEqual(migrated.get(1)['body'],'body'); self.assertEqual(len(migrated.revisions(1)),1)
            migrated.save('New','changed','folder','tag',1); self.assertEqual(len(migrated.revisions(1)),2)
            self.assertEqual(migrated.search('changed')[0]['id'],1)
        finally: migrated.close()
    def test_portable_rejects_malformed_reference(self):
        import json
        p=Path(self.tmp.name)/'bad.json'; target=Path(self.tmp.name)/'new.db'
        p.write_text(json.dumps({'format':'mnemosyne-v2','notes':[],'revisions':[{'id':1,'note_id':[],'title':'x','body':'x','created':1}],'feedback':[],'attachments':[]}))
        with self.assertRaises(ValueError): Vault.import_portable(p,target)
        self.assertFalse(target.exists())
    def test_index_corruption_can_be_detected_and_rebuilt(self):
        a=self.v.save('Recoverable','constellation')
        with self.v.db:
            self.v.db.execute("INSERT INTO notes_fts(notes_fts,rowid,title,body,tags) VALUES('delete',?,?,?,?)",(a,'Recoverable','constellation',''))
        with self.assertRaises(ValueError): self.v.integrity_check()
        self.assertTrue(self.v.rebuild_search()); self.assertEqual(self.v.search('constellation')[0]['id'],a)
    def test_storage_operations_do_not_open_network_sockets(self):
        from unittest.mock import patch
        with patch('socket.socket',side_effect=AssertionError('Network socket attempted')):
            a=self.v.save('Offline','only local data'); self.assertTrue(self.v.search('local'))
            self.v.related(a); self.v.graph(); self.v.integrity_check()
            self.v.backup(Path(self.tmp.name)/'offline.db')
    def test_purge_requires_trash_and_removes_dependencies(self):
        a=self.v.save('A','first'); b=self.v.save('B','second'); self.v.set_feedback(a,b,1)
        src=Path(self.tmp.name)/'a.bin'; src.write_bytes(b'123'); self.v.add_attachment(a,src)
        self.v.related(a); self.assertIn(a,self.v._vector_cache)
        with self.assertRaises(ValueError): self.v.purge(a)
        self.v.trash(a); self.v.purge(a); self.assertNotIn(a,self.v._vector_cache)
        self.assertIsNone(self.v.get(a)); self.assertEqual(self.v.attachments(a),[])
        self.assertEqual(self.v.revisions(a),[]); self.assertEqual(self.v.db.execute('SELECT count(*) FROM feedback').fetchone()[0],0)
        self.assertEqual(self.v.db.execute('SELECT count(*) FROM relationship_events').fetchone()[0],0)
        self.assertTrue(self.v.integrity_check()); self.assertIsNotNone(self.v.get(b))
    def test_concurrent_edit_rejected_without_losing_other_changes(self):
        a=self.v.save('One','original'); version=self.v.get(a)['updated']; other=Vault(self.path)
        try:
            other.save('One','other writer',note_id=a)
            with self.assertRaisesRegex(ValueError,'another window'): self.v.save('One','stale changes',note_id=a,expected_updated=version)
            self.assertEqual(self.v.get(a)['body'],'other writer')
        finally: other.close()
    def test_encrypted_backup_recovery_and_tampering(self):
        import ctypes.util
        if not ctypes.util.find_library('sodium'): self.skipTest('libsodium unavailable')
        secret='Synthetic confidential note 481726' ; password='correct horse synthetic password'
        a=self.v.save('Private',secret); source=Path(self.tmp.name)/'file'; source.write_bytes(b'attachment secret')
        self.v.add_attachment(a,source)
        backup=Path(self.tmp.name)/'encrypted.mnbak'; self.v.encrypted_backup(backup,password)
        data=backup.read_bytes(); self.assertNotIn(secret.encode(),data); self.assertNotIn(b'attachment secret',data)
        restored=Path(self.tmp.name)/'restored.db'; Vault.restore_encrypted_backup(backup,restored,password)
        copy=Vault(restored)
        try:
            self.assertEqual(copy.get(a)['body'],secret); self.assertEqual(copy.attachments(a)[0]['size'],17)
            self.assertTrue(copy.integrity_check())
        finally: copy.close()
        wrong=Path(self.tmp.name)/'wrong.db'
        with self.assertRaises(ValueError): Vault.restore_encrypted_backup(backup,wrong,'wrong password is long')
        self.assertFalse(wrong.exists())
        for pos in (10,30,len(data)-1):
            modified=bytearray(data); modified[pos]^=1; tampered=Path(self.tmp.name)/f'tampered-{pos}'; tampered.write_bytes(modified)
            target=Path(self.tmp.name)/f'not-restored-{pos}.db'
            with self.assertRaises(ValueError): Vault.restore_encrypted_backup(tampered,target,password)
            self.assertFalse(target.exists())
    def test_encrypted_backup_rejects_short_password(self):
        import ctypes.util
        if not ctypes.util.find_library('sodium'): self.skipTest('libsodium unavailable')
        target=Path(self.tmp.name)/'short.mnbak'
        with self.assertRaises(ValueError): self.v.encrypted_backup(target,'short')
        self.assertFalse(target.exists())
    def test_portable_export_rejects_too_many_notes_before_creation(self):
        with self.v.db:
            self.v.db.executemany('INSERT INTO notes(title,body,updated) VALUES(?,?,?)',(('n','',1) for _ in range(10001)))
        target=Path(self.tmp.name)/'excess.json'
        with self.assertRaisesRegex(ValueError,'too many'): self.v.export_portable(target)
        self.assertFalse(target.exists())
    def test_optional_memory_ranking_and_export(self):
        a=self.v.save('A','shared [[B]]'); b=self.v.save('B','shared')
        original=[self.v.get(a),self.v.get(b)]
        self.v.set_importance(b,5)
        for _ in range(5): self.v.touch(b)
        ranked=self.v.memory_rerank(original)
        self.assertEqual(ranked[0]['id'],b); self.assertEqual(len(self.v.notes()),2)
        with self.assertRaises(ValueError): self.v.set_importance(a,6)
        backup=Path(self.tmp.name)/'memory.json'; target=Path(self.tmp.name)/'memory.sqlite'
        self.v.export_portable(backup); Vault.import_portable(backup,target); copy=Vault(target)
        try:
            row=copy.db.execute('SELECT accesses,importance FROM memory_signals WHERE note_id=?',(b,)).fetchone()
            self.assertEqual(tuple(row),(5,5)); self.assertEqual(copy.memory_rerank([copy.get(a),copy.get(b)])[0]['id'],b)
            copy.clear_memory(); self.assertEqual(copy.db.execute('SELECT count(*) FROM memory_signals').fetchone()[0],0); self.assertEqual(len(copy.notes()),2)
        finally: copy.close()
    def test_v2_portable_export_remains_compatible(self):
        import json
        a=self.v.save('Legacy','content'); data=json.loads(self.v._portable_bytes()); data['format']='mnemosyne-v2'; data.pop('memory_signals')
        target=Path(self.tmp.name)/'legacy.sqlite'; Vault._import_portable_bytes(json.dumps(data).encode(),target)
        copy=Vault(target)
        try: self.assertEqual(copy.get(a)['body'],'content'); self.assertEqual(copy.db.execute('SELECT count(*) FROM memory_signals').fetchone()[0],0)
        finally: copy.close()
    def test_related_index_reuses_unchanged_vectors_and_updates_after_edits(self):
        from unittest.mock import patch
        import core
        a=self.v.save('A','forest tree'); b=self.v.save('B','forest canopy')
        original=core.vector
        with patch('core.vector',wraps=original) as indexed:
            first=self.v.related(a); self.assertEqual(indexed.call_count,2)
            self.assertEqual(self.v.related(a)[0][1]['id'],first[0][1]['id']); self.assertEqual(indexed.call_count,2)
            self.v.save('B','ocean fish',note_id=b)
            self.assertEqual(self.v.related(a),[]); self.assertEqual(indexed.call_count,3)
    def test_vault_timeline_lists_active_revisions_without_loading_body(self):
        a=self.v.save('Alpha','first content'); b=self.v.save('Beta','second content'); self.v.save('Alpha','updated content',note_id=a)
        events=self.v.timeline_events(); self.assertEqual(len(events),3)
        self.assertNotIn('body',events[0].keys()); self.assertEqual(self.v.get_revision(events[0]['id'])['body'],'updated content')
        self.assertEqual(len(self.v.timeline_events(1)),1)
        with self.assertRaises(ValueError): self.v.timeline_events(1001)
        self.v.trash(b); self.assertNotIn(b,[event['note_id'] for event in self.v.timeline_events()])
    def test_relationship_decisions_are_in_timeline_and_portable_backups(self):
        a=self.v.save('Alpha','shared terms'); b=self.v.save('Beta','shared terms')
        self.v.set_feedback(a,b,1); self.v.set_feedback(a,b,1); self.v.set_feedback(b,a,-1)
        events=[e for e in self.v.timeline_events() if e['kind']=='relationship']
        self.assertEqual(len(events),2); self.assertEqual([e['value'] for e in events],[-1,1])
        self.assertTrue(all((e['note_id'],e['other_id'])==(a,b) for e in events))
        portable=Path(self.tmp.name)/'events.json'; target=Path(self.tmp.name)/'events.sqlite'
        self.v.export_portable(portable); Vault.import_portable(portable,target); restored=Vault(target)
        try: self.assertEqual([e['value'] for e in restored.timeline_events() if e['kind']=='relationship'],[-1,1])
        finally: restored.close()
        self.v.trash(b); self.assertFalse([e for e in self.v.timeline_events() if e['kind']=='relationship'])
        with self.assertRaises(ValueError): self.v.set_feedback(a,b,1)
    def test_v3_portable_snapshot_imports_without_invented_decision_history(self):
        import json
        a=self.v.save('First','one'); b=self.v.save('Second','two'); self.v.set_feedback(a,b,1)
        data=json.loads(self.v._portable_bytes()); data['format']='mnemosyne-v3'; data.pop('relationship_events')
        target=Path(self.tmp.name)/'old.sqlite'; Vault._import_portable_bytes(json.dumps(data).encode(),target); restored=Vault(target)
        try:
            self.assertEqual(len(restored.approved_relationships(a)),1)
            self.assertFalse([e for e in restored.timeline_events() if e['kind']=='relationship'])
        finally: restored.close()
    def test_summaries_and_streamed_memory_ranking(self):
        a=self.v.save('First','shared [[Second]]'); b=self.v.save('Second','shared content'); self.v.set_importance(b,5); self.v.touch(b)
        summaries=self.v.notes_summary(); self.assertNotIn('body',summaries[0].keys())
        self.assertNotIn('body',self.v.search_summary('shared')[0].keys()); self.assertIn('body',self.v.search('shared',limit=1)[0].keys())
        full=self.v.notes(); self.assertEqual([r['id'] for r in self.v.memory_rerank(summaries)],[r['id'] for r in self.v.memory_rerank(full)])
        with self.assertRaises(ValueError): self.v.search('shared',limit=201)
    def test_large_graph_degrades_to_explicit_links_and_caps_edges(self):
        from unittest.mock import patch
        a=self.v.save('First','common [[Second]] [[Third]] [[Fourth]]'); b=self.v.save('Second','common content')
        self.v.save('Third','common content'); self.v.save('Fourth','common content')
        with patch('core.MAX_GRAPH_TEXT',10), patch('core.MAX_GRAPH_EDGES',2):
            nodes,edges=self.v.graph()
        self.assertNotIn('body',nodes[0].keys()); self.assertEqual(len(edges),2); self.assertTrue(all(edge[2]=='link' for edge in edges))
        self.assertTrue(all(a==edge[0] for edge in edges)); self.assertIn(b,[edge[1] for edge in edges])
    def test_backlinks_can_be_bounded_without_changing_note_data(self):
        target=self.v.save('Target','body')
        for index in range(4): self.v.save(f'Source {index}','See [[Target]]')
        self.assertEqual(len(self.v.backlinks(target,limit=2)),2); self.assertEqual(len(self.v.notes()),5)
        with self.assertRaises(ValueError): self.v.backlinks(target,limit=501)
    def test_bounded_analysis_reads_prefixes_and_related_candidates(self):
        from unittest.mock import patch
        origin=self.v.save('Origin','common shared')
        for i in range(5): self.v.save(f'Note {i}','common shared '+('x'*100))
        sample=self.v.analysis_sample(limit=2,text_limit=12)
        self.assertEqual(len(sample),2); self.assertTrue(all(len(row['body'])<=12 for row in sample))
        with patch('core.MAX_RELATED_CANDIDATES',2): self.assertLessEqual(len(self.v.related(origin)),2)
        self.assertEqual(len(self.v.notes()),6)
        with self.assertRaises(ValueError): self.v.analysis_sample(limit=101)
    def test_semantic_snapshot_bounds_text_scope_and_preserves_notes(self):
        a=self.v.save('Large','x'*210000); b=self.v.save('Small','short'); self.v.trash(b)
        rows=self.v.semantic_snapshot([a,b,a]); self.assertEqual(len(rows),1); self.assertEqual(rows[0]['id'],a)
        self.assertEqual(len(rows[0]['body']),200000); self.assertEqual(len(self.v.get(a)['body']),210000)
        with self.assertRaises(ValueError): self.v.semantic_snapshot(list(range(201)))
    def test_reopen(self):
        a=self.v.save('Persistent','data'); self.v.close(); self.v=Vault(self.path); self.assertEqual(self.v.get(a)['body'],'data')

if __name__=='__main__': unittest.main()
