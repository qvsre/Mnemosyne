import ctypes.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from encrypted_vault import EncryptedVault

@unittest.skipUnless(ctypes.util.find_library('sodium') and os.name=='posix','libsodium and POSIX required')
class EncryptedVaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'vault.mnv'; self.password='a synthetic long password'
    def tearDown(self): self.tmp.cleanup()
    def test_roundtrip_notes_revisions_attachments_and_search(self):
        v=EncryptedVault(self.path,self.password,create=True)
        note=v.save('Confidential title','confidential 954123 body',tags='private')
        attachment=Path(self.tmp.name)/'input.bin'; attachment.write_bytes(b'unique attachment bytes')
        v.add_attachment(note,attachment); v.save('Confidential title','updated secret 241313',tags='other',note_id=note)
        self.assertEqual(v.search('updated')[0]['id'],note); self.assertEqual(len(v.revisions(note)),2)
        v.close(); ciphertext=self.path.read_bytes()
        for secret in (b'Confidential title',b'updated secret 241313',b'unique attachment bytes'): self.assertNotIn(secret,ciphertext)
        v=EncryptedVault(self.path,self.password)
        try: self.assertEqual(v.get(note)['body'],'updated secret 241313'); self.assertEqual(len(v.attachments(note)),1); self.assertTrue(v.integrity_check())
        finally: v.close()
        self.assertFalse(any(p.suffix in ('.sqlite','-wal','-shm','.tmp') for p in Path(self.tmp.name).iterdir()))
    def test_wrong_password_and_tampering(self):
        v=EncryptedVault(self.path,self.password,create=True); v.save('A','body'); v.close(); original=self.path.read_bytes()
        with self.assertRaises(ValueError): EncryptedVault(self.path,'wrong password is long')
        data=bytearray(original); data[-1]^=1; self.path.write_bytes(data)
        with self.assertRaises(ValueError): EncryptedVault(self.path,self.password)
        self.assertEqual(self.path.read_bytes(),data)
    def test_exclusive_lock_and_create_no_overwrite(self):
        v=EncryptedVault(self.path,self.password,create=True)
        try:
            with self.assertRaisesRegex(ValueError,'already open'): EncryptedVault(self.path,self.password)
            with self.assertRaisesRegex(ValueError,'already open'): EncryptedVault(self.path,self.password,create=True)
        finally: v.close()
        with self.assertRaises(FileExistsError): EncryptedVault(self.path,self.password,create=True)
    def test_failed_persistence_rolls_back_in_memory(self):
        v=EncryptedVault(self.path,self.password,create=True); a=v.save('A','old'); initial=self.path.read_bytes()
        try:
            with patch.object(v,'_persist',side_effect=OSError('disk failure')):
                with self.assertRaises(OSError): v.save('A','new',note_id=a)
            self.assertEqual(v.get(a)['body'],'old'); self.assertEqual(self.path.read_bytes(),initial)
        finally: v.close()
        reopened=EncryptedVault(self.path,self.password)
        try: self.assertEqual(reopened.get(a)['body'],'old')
        finally: reopened.close()
    def test_failed_atomic_replace_preserves_previous_snapshot(self):
        v=EncryptedVault(self.path,self.password,create=True); a=v.save('A','old'); original=self.path.read_bytes()
        try:
            with patch('encrypted_vault.os.replace',side_effect=OSError('disk failure')):
                with self.assertRaises(OSError): v.save('A','new',note_id=a)
            self.assertEqual(v.get(a)['body'],'old'); self.assertEqual(self.path.read_bytes(),original)
            self.assertFalse(list(Path(self.tmp.name).glob('.mnemosyne-*.tmp')))
        finally: v.close()
    def test_directory_sync_failure_surfaces_durability_warning(self):
        v=EncryptedVault(self.path,self.password,create=True)
        try:
            with patch.object(v,'_sync_directory',side_effect=OSError('unsupported')):
                a=v.save('A','new')
            self.assertIn('durability',v.warning); self.assertEqual(v.get(a)['body'],'new')
        finally: v.close()
        reopened=EncryptedVault(self.path,self.password)
        try: self.assertEqual(reopened.get(a)['body'],'new')
        finally: reopened.close()
    def test_encrypted_working_vault_can_create_encrypted_backup(self):
        v=EncryptedVault(self.path,self.password,create=True); a=v.save('A','private backup source')
        backup=Path(self.tmp.name)/'backup.mnbak'
        try: v.encrypted_backup(backup,'different backup password')
        finally: v.close()
        from core import Vault
        restored=Path(self.tmp.name)/'restore.sqlite'; Vault.restore_encrypted_backup(backup,restored,'different backup password'); plain=Vault(restored)
        try: self.assertEqual(plain.get(a)['body'],'private backup source')
        finally: plain.close()
    def test_restore_backup_directly_to_new_encrypted_vault(self):
        v=EncryptedVault(self.path,self.password,create=True); a=v.save('Secret','encrypted restore content')
        backup=Path(self.tmp.name)/'backup.mnbak'; v.encrypted_backup(backup,'backup secret password'); v.close()
        target=Path(self.tmp.name)/'new.mnv'
        with self.assertRaises(ValueError): EncryptedVault.restore_backup(backup,target,'wrong backup password','new vault password')
        self.assertFalse(target.exists())
        EncryptedVault.restore_backup(backup,target,'backup secret password','new vault password')
        self.assertNotIn(b'encrypted restore content',target.read_bytes())
        restored=EncryptedVault(target,'new vault password')
        try: self.assertEqual(restored.get(a)['body'],'encrypted restore content')
        finally: restored.close()
        with self.assertRaises(FileExistsError): EncryptedVault.restore_backup(backup,target,'backup secret password','new vault password')
    def test_memory_signals_remain_encrypted_and_clear(self):
        v=EncryptedVault(self.path,self.password,create=True); a=v.save('Topic','private facts')
        v.touch(a); v.set_importance(a,5); v.close()
        v=EncryptedVault(self.path,self.password)
        try:
            self.assertEqual(v.memory_rerank([v.get(a)])[0]['id'],a)
            self.assertEqual(tuple(v._inner.db.execute('SELECT accesses,importance FROM memory_signals').fetchone()),(1,5))
            v.clear_memory()
        finally: v.close()
        v=EncryptedVault(self.path,self.password)
        try: self.assertEqual(v._inner.db.execute('SELECT count(*) FROM memory_signals').fetchone()[0],0)
        finally: v.close()
    def test_external_change_does_not_get_overwritten(self):
        v=EncryptedVault(self.path,self.password,create=True); a=v.save('A','old')
        try:
            original=self.path.read_bytes(); changed=bytearray(original); changed[-1]^=1; self.path.write_bytes(changed)
            with self.assertRaisesRegex(RuntimeError,'changed outside'): v.save('A','new',note_id=a)
            self.assertEqual(v.get(a)['body'],'old'); self.assertEqual(self.path.read_bytes(),changed)
        finally: v.close()

if __name__=='__main__': unittest.main()
