"""Signs a built exe so that other players' copies accept it as an update.

    sign.py dist/TenThousand.exe      sign it (build.ps1 does this)
    sign.py --new-key                 make the private key, once

The private key stays out of the project. Anyone who has it can make updates
that every copy of the game will trust; without it, no more can be made.
"""
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).parent.parent))
from tenthousand import VERSION, update  # noqa: E402

KEY = Path(os.environ["APPDATA"]) / "TenThousand-signing" / "private.key"


def public(key):
    return key.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)


def sign(data, version, key):
    if data[-16:] == update.MAGIC:
        data = data[:-update.TRAILER]
    return data + key.sign(update.statement(version, data)) + version.encode().ljust(16, b"\0") + update.MAGIC


def main():
    if sys.argv[1] == "--new-key":
        key = Ed25519PrivateKey.generate()
        KEY.parent.mkdir(parents=True, exist_ok=True)
        with open(KEY, "x") as f:                       # never replaces an existing key
            f.write(key.private_bytes(ser.Encoding.Raw, ser.PrivateFormat.Raw, ser.NoEncryption()).hex())
        print(f"Private key: {KEY}\nPUBLIC_KEY for tenthousand/update.py: {public(key).hex()}")
        return
    if not KEY.exists():
        sys.exit(f"NOT SIGNED: no key at {KEY}. The exe works, but others cannot update from it.")
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(KEY.read_text()))
    if public(key) != update.PUBLIC_KEY:
        sys.exit("NOT SIGNED: the private key does not match PUBLIC_KEY in tenthousand/update.py.")
    exe = Path(sys.argv[1])
    exe.write_bytes(sign(exe.read_bytes(), VERSION, key))
    if update.check(exe.read_bytes()) != VERSION:
        sys.exit("NOT SIGNED: the signature did not check out.")
    print(f"Signed {exe.name} {VERSION}")


if __name__ == "__main__":
    main()
