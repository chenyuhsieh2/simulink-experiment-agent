"""Dependency-free filesystem smoke checks using temporary dummy files only.
These do not validate SLX contents or execute MATLAB/LLM.
"""
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / 'tools.py'


class ToolSmoke(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        target = self.root / 'tools.py'
        shutil.copyfile(SOURCE, target)
        spec = importlib.util.spec_from_file_location('isolated_tools', target)
        self.tools = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tools)
        self.models = self.root / 'models'

    def test_missing_directory(self):
        self.assertEqual(self.tools.list_simulink_models()['status'], 'error')
        self.assertEqual(self.tools.check_simulink_model('A.slx')['status'], 'error')

    def test_file_instead_of_directory(self):
        self.models.touch()
        self.test_missing_directory()

    def test_empty_and_missing(self):
        self.models.mkdir()
        self.assertEqual(self.tools.list_simulink_models()['models'], [])
        self.assertFalse(self.tools.check_simulink_model('A.slx')['exists'])

    def test_regular_file_and_directory(self):
        self.models.mkdir()
        (self.models / 'A.slx').touch()
        (self.models / 'B.slx').mkdir()
        self.assertEqual(self.tools.list_simulink_models()['models'], ['A.slx'])
        self.assertTrue(self.tools.check_simulink_model('A.slx')['exists'])
        self.assertFalse(self.tools.check_simulink_model('B.slx')['exists'])

    def test_symlink_consistency(self):
        self.models.mkdir()
        real = self.root / 'real.slx'
        real.touch()
        try:
            (self.models / 'Link.slx').symlink_to(real)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'Symlink unavailable: {exc}')
        self.assertEqual(self.tools.list_simulink_models()['models'], [])
        self.assertEqual(self.tools.check_simulink_model('Link.slx')['status'], 'error')

    def test_invalid_name(self):
        self.models.mkdir()
        for name in ('../A.slx', 'sub/A.slx', 'sub\\A.slx', '.slx', 'A.txt', None):
            with self.subTest(name=name):
                self.assertEqual(self.tools.check_simulink_model(name)['status'], 'error')


if __name__ == '__main__':
    unittest.main(verbosity=2)
