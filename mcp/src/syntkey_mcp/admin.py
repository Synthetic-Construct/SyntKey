"""Local-only account administration. Run with the same state directory as the server."""

import argparse
import getpass
import json
import os
from pathlib import Path
from urllib.parse import urlencode

from .accounts import Accounts


def main():
    parser = argparse.ArgumentParser(description='SyntKey beta account administration')
    parser.add_argument('--state-dir', type=Path, required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('invite', help='Print a private, single-use invitation valid for seven days')
    commands.add_parser('users', help='List usernames and enabled status')
    for command in ('disable', 'reset-password'):
        sub = commands.add_parser(command)
        sub.add_argument('username')
    args = parser.parse_args()
    os.umask(0o077)
    path = args.state_dir / 'config.json'
    if not path.is_file():
        parser.error('Initialize the hosted server first.')
    config = json.loads(path.read_text())
    if config.get('mode') != 'hosted':
        parser.error('This state directory does not belong to a hosted account server.')
    accounts = Accounts(args.state_dir / 'accounts.sqlite')
    try:
        if args.command == 'invite':
            print(config['public_url'].rstrip('/') + '/?' + urlencode({'invite': accounts.invite()}))
        elif args.command == 'users':
            for login, active in accounts.db.execute('SELECT login,active FROM users ORDER BY login'):
                print(f'{login}\t{"enabled" if active else "disabled"}')
        else:
            password = None
            if args.command == 'reset-password':
                password = getpass.getpass('New password (12–256 characters): ')
                if password != getpass.getpass('Confirm new password: '):
                    parser.error('Passwords do not match. Nothing changed.')
            accounts.manage_user(args.username, password=password, disable=args.command == 'disable')
            print('Account updated. Sessions, Master access and OAuth tokens were revoked.')
            print('Restart the server now to discard pending approvals and active relay sessions.')
    except ValueError as error:
        parser.error(str(error))
    finally:
        accounts.close()


if __name__ == '__main__':
    main()
