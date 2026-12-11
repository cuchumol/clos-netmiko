import paramiko
from paramiko.kex_group14 import KexGroup14SHA256
from hashlib import sha1
from paramiko.rsakey import RSAKey
from cryptography.hazmat.primitives import hashes

class KexGroup14SHA1(KexGroup14SHA256):
    name = "diffie-hellman-group14-sha1"
    hash_algo = sha1


def enable_legacy_ssh() -> None:
    paramiko.Transport._preferred_kex = ("diffie-hellman-group14-sha1",) + paramiko.Transport._preferred_kex
    paramiko.Transport._kex_info["diffie-hellman-group14-sha1"] = KexGroup14SHA1
    RSAKey.HASHES["ssh-rsa"] = hashes.SHA1
    paramiko.Transport._preferred_keys = ("ssh-rsa",) + paramiko.Transport._preferred_keys
    paramiko.Transport._key_info["ssh-rsa"] = RSAKey
    