"""Offline release signing. No GitHub, network access, or publication."""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import desktop_updates as updates


def write_new(path, data):
    with Path(path).open("xb") as stream:
        stream.write(data)


def main():
    parser = argparse.ArgumentParser()
    command = parser.add_subparsers(dest="action", required=True)
    generate = command.add_parser("generate-key")
    generate.add_argument("directory", type=Path)
    sign = command.add_parser("sign")
    sign.add_argument("private_key", type=Path)
    sign.add_argument("tag")
    sign.add_argument("installer", type=Path)
    args = parser.parse_args()
    if args.action == "generate-key":
        if args.directory.resolve().is_relative_to(Path(__file__).resolve().parent):
            parser.error("Keep the signing key outside the repository.")
        password = getpass.getpass("Новый пароль закрытого ключа: ").encode()
        if len(password) < 16 or getpass.getpass("Повторите пароль: ").encode() != password:
            parser.error("Passwords must match and contain at least 16 characters.")
        args.directory.mkdir(parents=True, exist_ok=True)
        private = Ed25519PrivateKey.generate()
        write_new(args.directory / "release_private_key.pem", private.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(password)))
        write_new(args.directory / "release_public_key.pem", private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        return
    if args.installer.name != updates.installer_name(args.tag):
        parser.error("Installer name does not match stable tag.")
    key = serialization.load_pem_private_key(args.private_key.read_bytes(),
                                             password=getpass.getpass("Пароль закрытого ключа: ").encode())
    if not isinstance(key, Ed25519PrivateKey):
        parser.error("Expected an Ed25519 private key.")
    hasher = hashlib.sha256()
    size = 0
    with args.installer.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
            size += len(chunk)
    raw = json.dumps({"repository": updates.REPO, "version": args.tag,
                      "installer": args.installer.name, "size": size,
                      "sha256": hasher.hexdigest()}, separators=(",", ":")).encode()
    signature = base64.b64encode(key.sign(raw))
    updates.verify_manifest(raw, signature, args.tag, key.public_key())
    write_new(args.installer.parent / updates.MANIFEST, raw)
    write_new(args.installer.parent / updates.SIGNATURE, signature + b"\n")


if __name__ == "__main__":
    main()
