from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]


class CodexSkillPreferencesTests(unittest.TestCase):
    def run_merge(self, source, target, *optional):
        installer = (REPO_ROOT / 'install.sh').read_text()
        marker = "<<'PY_CODEX_SKILLS'\n"
        if marker not in installer:
            self.fail("Codex skill preference merger is missing")
        code = installer.split(marker, 1)[1].split('\nPY_CODEX_SKILLS', 1)[0]
        return subprocess.run([sys.executable, '-', str(source), str(target), *optional],
                              input=code, text=True, capture_output=True)

    def test_preferences_preserve_user_settings_and_are_repeatable(self):
        # A synced skill preference must not replace model, permissions, or manual overrides.
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / 'skills.toml', Path(tmp) / 'config.toml'
            original = ('# User comment\nmodel = "chosen-model"\n'
                        '[features]\nexample = true\n'
                        '[[skills.config]]\nname = "other"\nenabled = false\n')
            target.write_text(original)
            target.chmod(0o600)
            source.write_text('[[skills.config]]\nname = "sales"\nenabled = false\n')
            result = self.run_merge(source, target)
            self.assertEqual(result.returncode, 0, result.stderr)
            first = target.read_text()
            self.assertTrue(first.startswith(original))
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            data = tomllib.loads(first)
            self.assertEqual(data['model'], 'chosen-model')
            self.assertEqual(data['features'], {'example': True})
            self.assertEqual(data['skills']['config'], [
                {'name': 'other', 'enabled': False}, {'name': 'sales', 'enabled': False}])
            self.assertEqual(self.run_merge(source, target).returncode, 0)
            self.assertEqual(target.read_text(), first)
            source.write_text('[[skills.config]]\nname = "sales"\nenabled = true\n')
            self.assertEqual(self.run_merge(source, target).returncode, 0)
            updated = tomllib.loads(target.read_text())['skills']['config']
            self.assertEqual(updated, [
                {'name': 'other', 'enabled': False}, {'name': 'sales', 'enabled': True}])
            source.write_text('')
            self.assertEqual(self.run_merge(source, target).returncode, 0)
            self.assertEqual(tomllib.loads(target.read_text())['skills']['config'],
                             [{'name': 'other', 'enabled': False}])

    def test_delegation_is_scoped_repeatable_and_removable(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs, target, grants = [Path(tmp) / f for f in ("skills", "config", "policy")]
            prefs.write_text("")
            grants.write_text('Only "reviewed" drafts.\nRequire verification.')
            original = ('sandbox_mode = "workspace-write"\n[auto_review]\n'
                        '  policy = "Keep local rules.\\n" # local\n[other]\npolicy = "untouched"\n')
            target.write_text(original)
            def merge():
                result = self.run_merge(prefs, target, grants)
                self.assertEqual(result.returncode, 0, result.stderr)
                return target.read_text()
            first = merge()
            self.assertEqual(first, merge())
            self.assertIn('# local', first)
            data = tomllib.loads(first)
            self.assertEqual(data['other']['policy'], 'untouched')
            self.assertEqual(data['sandbox_mode'], 'workspace-write')
            self.assertIn(grants.read_text(), data['auto_review']['policy'])
            grants.write_text('Revised permission')
            replaced = merge()
            self.assertEqual(replaced.count('Revised permission'), 1)
            self.assertNotIn('Require verification', replaced)
            grants.unlink()
            self.assertTrue(merge().startswith(original))

    def test_delegation_does_not_enable_review_or_replace_malformed_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefs, target, grants = [Path(tmp) / f for f in ("skills", "config", "policy")]
            prefs.write_text("")
            grants.write_text("Test permission")
            target.write_text('model = "existing"\n')
            self.assertEqual(self.run_merge(prefs, target, grants).returncode, 0)
            self.assertNotIn("auto_review", tomllib.loads(target.read_text()))
            for broken in ('"<!-- BEGIN wihli-dotfiles delegation -->"', '"""a\nb"""'):
                original = '[auto_review]\npolicy = ' + broken + '\n'
                target.write_text(original)
                self.assertNotEqual(self.run_merge(prefs, target, grants).returncode, 0)
                self.assertEqual(target.read_text(), original)

    def test_invalid_preferences_leave_existing_config_intact(self):
        invalid = [
            '[[skills.config]]\nname = "sales"\nenabled = "no"\n',
            '[[skills.config]]\nname = "sales"\npath = "/skill/SKILL.md"\nenabled = false\n',
            'model = "unexpected"\n',
            '[[skills.config]]\nname = ""\nenabled = false\n',
            'not valid toml',
        ]
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / 'skills.toml', Path(tmp) / 'config.toml'
            for content in invalid:
                with self.subTest(content=content):
                    original = 'model = "chosen-model"\n'
                    target.write_text(original)
                    source.write_text(content)
                    self.assertNotEqual(self.run_merge(source, target).returncode, 0)
                    self.assertEqual(target.read_text(), original)

    def test_unfinished_managed_block_is_not_silently_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / 'skills.toml', Path(tmp) / 'config.toml'
            original = '# BEGIN wihli-dotfiles skill preferences\nmodel = "keep"\n'
            target.write_text(original)
            source.write_text('[[skills.config]]\nname = "sales"\nenabled = false\n')
            self.assertNotEqual(self.run_merge(source, target).returncode, 0)
            self.assertEqual(target.read_text(), original)


if __name__ == '__main__':
    unittest.main()
