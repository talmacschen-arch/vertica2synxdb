"""Password encrypt/decrypt, ported from com.hashdata.vt2hd.utility.SecurityUtility.

The Java original uses ``Cipher.getInstance("AES")``, which on the JVM resolves
to **AES/ECB/PKCS5Padding**, with a fixed base64-encoded 32-byte key (AES-256).
Output must stay byte-identical to the Java version so that passwords already
encrypted in existing config files decrypt correctly.

PKCS5Padding for a 16-byte AES block is identical to PKCS7 padding.
"""

import base64

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding

__all__ = ["do_encrypt", "do_decrypt"]

_KEY_B64 = "1gNrf9kPy11mX3rwugY5UUPDsjDFgSeJttRvC5LzK7A="
_KEY = base64.b64decode(_KEY_B64)  # 32 bytes -> AES-256
_BLOCK_BITS = 128  # AES block size, for PKCS7 padding


def _cipher() -> Cipher:
    return Cipher(algorithms.AES(_KEY), modes.ECB())


def do_encrypt(clear_text: str) -> str:
    """Encrypt ``clear_text`` -> base64 string (AES-256/ECB/PKCS5Padding)."""
    padder = padding.PKCS7(_BLOCK_BITS).padder()
    padded = padder.update(clear_text.encode("utf-8")) + padder.finalize()
    encryptor = _cipher().encryptor()
    encrypted = encryptor.update(padded) + encryptor.finalize()
    return base64.b64encode(encrypted).decode("ascii")


def do_decrypt(cipher_text: str) -> str:
    """Decrypt a base64 string produced by :func:`do_encrypt` back to text."""
    raw = base64.b64decode(cipher_text)
    decryptor = _cipher().decryptor()
    padded = decryptor.update(raw) + decryptor.finalize()
    unpadder = padding.PKCS7(_BLOCK_BITS).unpadder()
    clear = unpadder.update(padded) + unpadder.finalize()
    return clear.decode("utf-8")
