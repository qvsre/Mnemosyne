"""Authenticated encrypted backup envelope using the system libsodium library.

Vaults themselves remain plaintext. Passwords and database bytes are held in
Python process memory, which this module cannot reliably erase.
"""
import ctypes
import ctypes.util
import os

MAGIC = b'MNEMOBAK\x01'
SALT_BYTES = 16
NONCE_BYTES = 24
KEY_BYTES = 32
MAC_BYTES = 16
MAX_DATABASE = 48_000_000
# Fixed v1 Argon2id parameters, so files remain portable across library versions.
OPS_LIMIT = 2
MEM_LIMIT = 64 * 1024 * 1024


def _sodium():
    name = ctypes.util.find_library('sodium')
    if not name:
        raise RuntimeError('Encrypted backup requires the libsodium library.')
    try:
        lib = ctypes.CDLL(name)
        lib.sodium_init.argtypes = []
        lib.sodium_init.restype = ctypes.c_int
        lib.crypto_pwhash.argtypes = [ctypes.c_void_p, ctypes.c_ulonglong, ctypes.c_void_p,
                                      ctypes.c_ulonglong, ctypes.c_void_p, ctypes.c_ulonglong,
                                      ctypes.c_size_t, ctypes.c_int]
        lib.crypto_pwhash.restype = ctypes.c_int
        lib.crypto_pwhash_alg_argon2id13.argtypes = []
        lib.crypto_pwhash_alg_argon2id13.restype = ctypes.c_int
        lib.crypto_secretbox_easy.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulonglong,
                                              ctypes.c_void_p, ctypes.c_void_p]
        lib.crypto_secretbox_easy.restype = ctypes.c_int
        lib.crypto_secretbox_open_easy.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulonglong,
                                                   ctypes.c_void_p, ctypes.c_void_p]
        lib.crypto_secretbox_open_easy.restype = ctypes.c_int
        lib.sodium_memzero.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        lib.sodium_memzero.restype = None
        if lib.sodium_init() < 0: raise RuntimeError('Could not initialize libsodium.')
        return lib
    except (OSError, AttributeError) as error:
        raise RuntimeError('A compatible libsodium library is required for encrypted backup.') from error


def _derive(lib, password, salt):
    if not isinstance(password, str) or not 12 <= len(password) <= 1024:
        raise ValueError('Use a backup password between 12 and 1024 characters.')
    encoded = password.encode('utf-8')
    if len(encoded) > 4096: raise ValueError('Backup password is too long.')
    pw = ctypes.create_string_buffer(encoded, len(encoded))
    key = ctypes.create_string_buffer(KEY_BYTES)
    try:
        result = lib.crypto_pwhash(key, KEY_BYTES, pw, len(encoded), salt, OPS_LIMIT,
                                   MEM_LIMIT, lib.crypto_pwhash_alg_argon2id13())
        if result != 0:
            lib.sodium_memzero(key, KEY_BYTES)
            raise RuntimeError('Could not derive backup key; check available memory.')
        return key
    finally:
        lib.sodium_memzero(pw, len(encoded))


def encrypt(data, password, *, magic=MAGIC):
    if not isinstance(data, bytes) or len(data) > MAX_DATABASE:
        raise ValueError('Database exceeds the 48 MB encrypted-backup limit.')
    lib = _sodium()
    salt = os.urandom(SALT_BYTES)
    nonce = os.urandom(NONCE_BYTES)
    key = _derive(lib, password, salt)
    message = None
    try:
        message = ctypes.create_string_buffer(data, len(data))
        ciphertext = ctypes.create_string_buffer(len(data) + MAC_BYTES)
        if lib.crypto_secretbox_easy(ciphertext, message, len(data), nonce, key) != 0:
            raise RuntimeError('Could not encrypt backup.')
        return magic + salt + nonce + ciphertext.raw
    finally:
        lib.sodium_memzero(key, KEY_BYTES)
        if message is not None: lib.sodium_memzero(message, len(data))


def decrypt(envelope, password, *, magic=MAGIC):
    header = len(magic) + SALT_BYTES + NONCE_BYTES
    if (not isinstance(envelope, bytes) or not envelope.startswith(magic) or
            not header + MAC_BYTES <= len(envelope) <= header + MAC_BYTES + MAX_DATABASE):
        raise ValueError('Invalid or unsupported encrypted backup.')
    lib = _sodium()
    salt = envelope[len(magic):len(magic) + SALT_BYTES]
    nonce = envelope[len(magic) + SALT_BYTES:header]
    ciphertext = envelope[header:]
    key = _derive(lib, password, salt)
    plaintext = None
    try:
        plaintext = ctypes.create_string_buffer(len(ciphertext) - MAC_BYTES)
        if lib.crypto_secretbox_open_easy(plaintext, ciphertext, len(ciphertext), nonce, key) != 0:
            raise ValueError('Incorrect password or damaged backup.')
        return plaintext.raw
    finally:
        lib.sodium_memzero(key, KEY_BYTES)
        if plaintext is not None: lib.sodium_memzero(plaintext, len(plaintext))
