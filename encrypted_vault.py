"""Encrypted, in-memory SQLite working vault for POSIX systems.

This is a prototype, not a substitute for an audited database encryption layer.
Plaintext and passwords reside in process memory, which Python cannot guarantee
will be wiped; swap, crash dumps and malware can expose them.
"""
import hashlib
import os
import stat
import tempfile
from pathlib import Path
import encrypted_backup
from core import Vault, read_regular_file

MAGIC=b'MNEMOVLT\x01'
LIMIT=encrypted_backup.MAX_DATABASE+len(MAGIC)+encrypted_backup.SALT_BYTES+encrypted_backup.NONCE_BYTES+encrypted_backup.MAC_BYTES
READ_METHODS=frozenset(('get','notes','notes_summary','analysis_sample','semantic_snapshot','search','search_summary','related','graph','backlinks','observations','revisions','attachments','integrity_check','rebuild_search','backup','export_portable','encrypted_backup','export_attachment','memory_rerank','approved_relationships','timeline_events','get_revision'))
WRITE_METHODS=frozenset(('save','trash','purge','set_feedback','restore_revision','add_attachment','touch','set_importance','clear_memory'))

class EncryptedVault:
    """Advisory single-writer vault; each mutation writes an atomic encrypted snapshot."""
    def __init__(self, path, password, *, create=False):
        try: import fcntl
        except ImportError as error: raise RuntimeError('Encrypted working vaults currently require POSIX file locking.') from error
        self.path=Path(path); self._password=password; self._inner=None; self._lockfd=None; self._digest=None; self._closed=False; self.warning=None
        if self.path.is_symlink(): raise ValueError('Vault path must not be a symbolic link.')
        lockpath=self.path.with_name(self.path.name+'.lock')
        flags=os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0)
        self._lockfd=os.open(os.fspath(lockpath),flags,0o600)
        try:
            if not stat.S_ISREG(os.fstat(self._lockfd).st_mode): raise ValueError('Invalid vault lock file.')
            try: fcntl.flock(self._lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as error: raise ValueError('This encrypted vault is already open.') from error
            if create:
                if self.path.exists() or self.path.is_symlink(): raise FileExistsError('Vault already exists.')
                self._inner=Vault(None)
                payload=encrypted_backup.encrypt(self._inner._portable_bytes(),password,magic=MAGIC)
                fd=os.open(os.fspath(self.path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                try:
                    with os.fdopen(fd,'wb') as out: out.write(payload); out.flush(); os.fsync(out.fileno())
                except BaseException:
                    try: self.path.unlink()
                    except OSError: pass
                    raise
                self._digest=hashlib.sha256(payload).digest()
                try: self._sync_directory()
                except OSError: self.warning='The vault was created, but filesystem durability could not be confirmed.'
            else:
                payload=read_regular_file(self.path,LIMIT)
                raw=encrypted_backup.decrypt(payload,password,magic=MAGIC)
                self._inner=Vault._import_portable_bytes(raw,None,memory=True)
                self._digest=hashlib.sha256(payload).digest()
        except BaseException:
            if self._inner: self._inner.close()
            os.close(self._lockfd); self._lockfd=None; self._password=None
            raise

    @classmethod
    def restore_backup(cls, source, target, backup_password, vault_password):
        """Authenticate an encrypted backup and restore directly into a new encrypted vault."""
        limit=encrypted_backup.MAX_DATABASE+len(encrypted_backup.MAGIC)+encrypted_backup.SALT_BYTES+encrypted_backup.NONCE_BYTES+encrypted_backup.MAC_BYTES
        envelope=read_regular_file(source,limit)
        raw=encrypted_backup.decrypt(envelope,backup_password)
        restored=Vault._import_portable_bytes(raw,None,memory=True)
        vault=None
        try:
            vault=cls(target,vault_password,create=True)
            vault._inner.close(); vault._inner=restored; restored=None
            vault._persist()
            vault.close(); vault=None
        except BaseException:
            if vault:
                # Remove only the file that this restore still owns; never remove an externally changed file.
                try:
                    current=read_regular_file(vault.path,LIMIT)
                    if hashlib.sha256(current).digest()==vault._digest: vault.path.unlink()
                except OSError: pass
                vault.close()
            if restored: restored.close()
            raise

    def _sync_directory(self):
        # POSIX directory fsync requests durability of the renamed directory entry.
        fd=os.open(os.fspath(self.path.parent),os.O_RDONLY | getattr(os,'O_DIRECTORY',0))
        try: os.fsync(fd)
        finally: os.close(fd)

    def _persist(self):
        payload=encrypted_backup.encrypt(self._inner._portable_bytes(),self._password,magic=MAGIC)
        current=read_regular_file(self.path,LIMIT)
        if hashlib.sha256(current).digest()!=self._digest: raise RuntimeError('Vault file changed outside this process; changes were not saved.')
        fd,tmp=tempfile.mkstemp(prefix='.mnemosyne-',suffix='.tmp',dir=self.path.parent)
        replaced=False
        try:
            with os.fdopen(fd,'wb') as out: out.write(payload); out.flush(); os.fsync(out.fileno())
            os.replace(tmp,self.path); replaced=True
            self._digest=hashlib.sha256(payload).digest()
            try: self._sync_directory()
            except OSError:
                # Replacement already happened; keep memory and file aligned and surface the warning.
                self.warning='The vault was updated, but filesystem durability could not be confirmed.'
        finally:
            if not replaced:
                try: os.unlink(tmp)
                except FileNotFoundError: pass

    def _change(self, name, *args, **kwargs):
        if self._closed: raise ValueError('Vault is closed.')
        before=self._inner._portable_bytes()
        try:
            result=getattr(self._inner,name)(*args,**kwargs)
            after=self._inner._portable_bytes()
            if before!=after: self._persist()
            return result
        except BaseException:
            previous=Vault._import_portable_bytes(before,None,memory=True)
            self._inner.close(); self._inner=previous
            raise

    def __getattr__(self, name):
        if name in WRITE_METHODS:
            return lambda *args,**kwargs:self._change(name,*args,**kwargs)
        if name in READ_METHODS:
            if self._closed: raise ValueError('Vault is closed.')
            return getattr(self._inner,name)
        raise AttributeError(name)

    def close(self):
        if self._closed: return
        self._inner.close(); self._password=None; os.close(self._lockfd); self._lockfd=None; self._closed=True

