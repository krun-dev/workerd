"""Check the topic exporter and the patch manifest used for releases."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
import distro
import export_patches


class PatchTests(unittest.TestCase):
    def test_series_rejects_duplicate_and_stale_patches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'series').write_text('a.patch\na.patch\n')
            (root / 'a.patch').touch()
            with self.assertRaisesRegex(RuntimeError, 'Duplicate'):
                distro.patch_inputs(root)
            (root / 'series').write_text('a.patch\n')
            (root / 'old.patch').touch()
            with self.assertRaisesRegex(RuntimeError, 'Unlisted.*old.patch'):
                distro.patch_inputs(root)

    def test_export_topics_with_overlapping_edits(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(export_patches, 'ROOT', Path(tmp)):
            root = Path(tmp)
            repo = root / 'source'
            target = root / 'next'

            def git(directory, *args):
                return subprocess.check_output(['git', '-C', directory, '-c', 'user.name=Test',
                                                '-c', 'user.email=test@example.test',
                                                '-c', 'commit.gpgsign=false', *args], text=True).strip()

            git(root, 'init', '-q')
            git(root, 'init', '-q', 'source')
            for text in ['base', 'first', 'second']:
                (repo / 'shared').write_text(text + '\n')
                git(repo, 'add', 'shared')
                git(repo, 'commit', '-qm', text)
                if text == 'base':
                    git(root, 'update-index', '--add', '--cacheinfo',
                        '160000,' + git(repo, 'rev-parse', 'HEAD') + ',upstream/workerd')
            with self.assertRaisesRegex(ValueError, 'one commit'):
                export_patches.export(repo, target, ['first'])
            export_patches.export(repo, target, ['first', 'second'])
            series = distro.patch_inputs(target)
            self.assertEqual([p['file'] for p in series], ['0001-first.patch', '0002-second.patch'])
            self.assertEqual(git(repo, 'status', '--porcelain'), '')
            self.assertIn('-first\n+second', (target / '0002-second.patch').read_text())
            with self.assertRaises(FileExistsError):
                export_patches.export(repo, target, ['first', 'second'])
