import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from cz_dic_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Czech DIC', 'CZ DIC', 'Czech DIC number', 'CZ VAT', 'CZ VAT'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate VAT', 'We check a number', 'Czech DIC support'):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate CZ VAT\n```\n~~~\ncheck Czech DIC\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.cz.dic\nstdnum.cz.dic.validate(x)', 'import stdnum.cz.dic as c\nc.is_valid(x)', 'from stdnum.cz import dic\ndic.validate(x)', 'from stdnum.cz import dic as c\nc.validate(x)', 'from stdnum.cz.dic import validate as v\nv(x)', 'validate_cz_dic(x)', 'is_valid_cz_dic(x)', 'check_cz_dic(x)', 'verify_cz_dic(x)', 'validate_czech_dic(x)', 'validate_czech_vat(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.cz.dic import validate\nvalidate = other\nvalidate(x)', 'from stdnum.cz import dic as c\nc = other\nc.validate(x)', 'import stdnum.cz.rc\nstdnum.cz.rc.validate(x)', 'from stdnum.cz.rc import validate as validate_cz_dic\nvalidate_cz_dic(x)', 'import stdnum.ch.vat as c\nc.validate(x)', 'import stdnum.cz.rc as c\nc.validate(x)', 'import stdnum.cy.vat as c\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Czech DIC.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.cz.dic import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'cz_dic_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-cz-dic-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Czech DIC.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.cz.dic import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-cz-dic-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check CZ VAT.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'cz_dic_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec("stdnum"), "python-stdnum not installed")
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.cz import dic as m
        for name in ("validate", "is_valid", "compact", "calc_check_digit_legal", "calc_check_digit_special"):
            self.assertTrue(callable(getattr(m, name)))
        for name in ("format", "calc_check_digit", "calc_check_digits", "checksum", "info", "split", "mask"):
            self.assertFalse(hasattr(m, name))
        self.assertEqual(m.calc_check_digit_legal("2512389"), "1")
        self.assertEqual(m.calc_check_digit_special("4090392"), "6")

    def test_valid_and_compact(self):
        from stdnum.cz import dic as m
        for value in ("25123891", "CZ 25123891", "cz25123891", "2512/3891", "7103192745", "640903926"):
            self.assertTrue(m.is_valid(value))
            self.assertEqual(m.validate(value), m.compact(value))
        for value, expected in (("abc", "ABC"), ("", ""), ("a b/c", "ABC"), ("CZ", ""), ("CZCZ25123891", "CZ25123891"), ("CZ-25123891", "-25123891"), ("a–b—", "A-B-"), ("12_3", "12_3"), ("12=3", "12=3"), ("12.3", "12.3"), ("12\\3", "12\\3")):
            self.assertEqual(m.compact(value), expected)

    def test_errors(self):
        from stdnum.cz import dic as m
        from stdnum.exceptions import InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength
        cases = ((InvalidChecksum, ("25123890", "640903920", "7103192740")), (InvalidComponent, ("95123891",)), (InvalidFormat, ("", "abcdefgh", "2512389a", "2512_3891", "2512-3891")), (InvalidLength, ("123", "12345678901")))
        for exc, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
