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
import gateway


def write_new(path, data):
    with Path(path).open("xb") as stream:
        stream.write(data)


def require_external(path):
    if path.resolve().is_relative_to(Path(__file__).resolve().parent):
        raise ValueError("Хранилище закрытого ключа должно быть вне репозитория.")


def new_password():
    password = getpass.getpass("Новый пароль закрытого ключа: ").encode()
    if len(password) < 16 or getpass.getpass("Повторите пароль: ").encode() != password:
        raise ValueError("Пароли должны совпадать и содержать минимум 16 символов.")
    return password


def load_dpapi_key(path):
    require_external(path)
    private = serialization.load_der_private_key(gateway.dpapi(path.read_bytes(), decrypt=True), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("Неверный ключ подписи.")
    return private


def generate_key(directory, windows=False):
    require_external(directory)
    directory.mkdir(parents=True, exist_ok=True)
    private_path = directory / ("release_private_key.dpapi" if windows else "release_private_key.pem")
    public_path = directory / "release_public_key.pem"
    if private_path.exists() or public_path.exists() or (directory / "release_private_key.pem").exists() or (
            directory / "release_private_key.dpapi").exists():
        raise FileExistsError("Ключ выпуска уже существует; он не заменён.")
    private = Ed25519PrivateKey.generate()
    if windows:
        encrypted = gateway.dpapi(private.private_bytes(serialization.Encoding.DER,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    else:
        encrypted = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.BestAvailableEncryption(new_password()))
    write_new(private_path, encrypted)
    try:
        write_new(public_path, private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    except BaseException:
        private_path.unlink(missing_ok=True)
        raise
    print("Ключ создан. Закрытая часть зашифрована и остаётся вне репозитория.")


def main():
    parser = argparse.ArgumentParser()
    command = parser.add_subparsers(dest="action", required=True)
    generate = command.add_parser("generate-key")
    generate.add_argument("directory", type=Path)
    generate.add_argument("--windows-dpapi", action="store_true")
    sign = command.add_parser("sign")
    sign.add_argument("private_key", type=Path)
    sign.add_argument("tag")
    sign.add_argument("installer", type=Path)
    backup = command.add_parser("backup-dpapi")
    backup.add_argument("private_key", type=Path)
    backup.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.action == "generate-key":
        generate_key(args.directory, args.windows_dpapi)
        return
    if args.action == "backup-dpapi":
        require_external(args.destination)
        key = load_dpapi_key(args.private_key)
        write_new(args.destination, key.private_bytes(serialization.Encoding.PEM,
                  serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(new_password())))
        return
    if args.installer.name != updates.installer_name(args.tag):
        parser.error("Installer name does not match stable tag.")
    require_external(args.private_key)
    key = load_dpapi_key(args.private_key) if args.private_key.suffix.lower() == ".dpapi" else serialization.load_pem_private_key(
        args.private_key.read_bytes(), password=getpass.getpass("Пароль закрытого ключа: ").encode())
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
