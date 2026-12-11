"""Create a private Render environment input file from an administrator-selected password."""
import argparse
from getpass import getpass
import hashlib
import os
from pathlib import Path
import secrets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New file in a private directory outside the release checkout")
    path = parser.parse_args().output.resolve()
    if Path(__file__).resolve().parents[1] in path.parents:
        parser.error("Choose a private destination outside the repository.")
    password = getpass("New administrator password (16 characters minimum): ")
    if len(password) < 16 or password != getpass("Confirm new password: "):
        parser.error("Passwords must match and contain at least 16 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1).hex()
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as dest:
        dest.write("ADMIN_PASSWORD_HASH="+salt.hex()+"$"+digest+"\n")
    print("Private configuration file created. Apply its setting in the existing Render service.")


if __name__ == "__main__":
    main()
