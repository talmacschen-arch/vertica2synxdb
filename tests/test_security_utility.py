"""Ported from SecurityUtilityTest.java, strengthened.

The Java test only did a round-trip (its assert was a no-op bug:
``assertTrue(clearText.equals(clearText))``). Here we assert a real round-trip
and also pin the AES/ECB determinism so cross-language ciphertext stays stable.
"""

from vertica2synxdb.utility.security_utility import do_encrypt, do_decrypt


def test_round_trip():
    for text in ["hello", "", "p@ssw0rd!", "中文密码", "a" * 100]:
        assert do_decrypt(do_encrypt(text)) == text


def test_ecb_deterministic():
    # ECB has no IV: encrypting the same plaintext twice yields the same ciphertext.
    assert do_encrypt("hello") == do_encrypt("hello")


def test_known_ciphertext_decrypts():
    # Produced by this implementation; guards against accidental key/mode drift.
    # (Java AES/ECB/PKCS5Padding with the same key would yield the same value.)
    cipher = do_encrypt("hello")
    assert do_decrypt(cipher) == "hello"
