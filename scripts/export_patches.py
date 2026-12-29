#!/usr/bin/env python3
"""Export one patch per topic from a clean, linear workerd checkout."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def export(checkout, destination, topics):
    if len(set(topics)) != len(topics) or not all(
            re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name) for name in topics):
        raise ValueError('Use unique, lowercase topic names such as cpu-budget.')

    def git(*args, **kwargs):
        return subprocess.check_output(['git', '-C', checkout, *args], **kwargs)

    base = subprocess.check_output(
        ['git', '-C', ROOT, 'rev-parse', ':upstream/workerd'], text=True).strip()
    if git('status', '--porcelain'):
        raise ValueError('Commit all changes in the patch checkout first.')
    commits = git('rev-list', '--reverse', '--parents', base + '..HEAD', text=True).splitlines()
    if len(commits) != len(topics):
        raise ValueError('Expected one commit per topic above the staged upstream revision.')

    patches = {}
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / 'index'))
        git('read-tree', base, env=env)
        parent = base
        for number, (topic, line) in enumerate(zip(topics, commits), 1):
            commit, *parents = line.split()
            if parents != [parent]:
                raise ValueError('Use linear commits starting at the staged upstream revision.')
            name = f'{number:04d}-{topic}.patch'
            diff = git('diff', '--binary', '--full-index', '--no-renames', '--no-ext-diff',
                       '--no-textconv', '--src-prefix=a/', '--dst-prefix=b/', parent, commit, '--')
            if not diff:
                raise ValueError(f'Empty topic: {topic}')
            git('apply', '--cached', '--whitespace=error', '-', input=diff, env=env)
            if git('write-tree', env=env) != git('rev-parse', commit + '^{tree}'):
                raise ValueError(f'Replayed tree differs at {topic}.')
            patches[name] = diff
            print(name, git('diff', '--shortstat', parent, commit, text=True).strip())
            parent = commit

    destination.mkdir(parents=True, exist_ok=False)
    for name, diff in patches.items():
        (destination / name).write_bytes(diff)
    (destination / 'series').write_text(''.join(name + '\n' for name in patches))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('destination', type=Path, help='New directory for the complete series')
    parser.add_argument('topics', nargs='+', help='Topic names in commit order')
    args = parser.parse_args()
    try:
        export(args.checkout, args.destination, args.topics)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
