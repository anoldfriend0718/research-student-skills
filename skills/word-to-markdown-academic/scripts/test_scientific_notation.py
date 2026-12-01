"""Focused regressions for parser defects and semantic subscript preservation."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from audit_scientific_notation import audit_text
from postprocess_markdown_conversion import repair_scientific_symbols, subscript_math
from audit_markdown_conversion import audit_equations


class ScientificNotationTests(unittest.TestCase):
    def test_nested_interval_reproduces_reported_error(self):
        result = audit_text(r'Window (\[$t_s$,$t_e$\]).')
        self.assertTrue(any(x['code'] == 'nested_math_delimiter' for x in result['errors']))

    def test_extra_bracket_is_not_hidden_by_parseability(self):
        result = audit_text(r'$$\int_a^b\left[T(t)-T_0\right]\bigr]\,dt\tag{6}$$')
        self.assertTrue(any(x['code'] == 'duplicate_right_bracket' for x in result['errors']))

    def test_correct_math_and_tag_are_accepted(self):
        source = r'Window $[t_{\mathrm{s}},t_{\mathrm{e}}]$ and $T_{\mathrm{w}}(t)$.'
        source += '\n$$\n' + r'\begin{aligned}e_m&=Q/M,\\P_V&=P/V\end{aligned}\tag{13}' + '\n$$\n'
        result = audit_text(source)
        self.assertEqual([], result['errors'])
        self.assertEqual([], result['warnings'])
        self.assertEqual(3, result['math_spans'])
        self.assertEqual('not_run', result['engine_validation'])

    def test_literal_examples_are_not_audited_as_live_math(self):
        source = '```latex\n' + r'\[$t_s$,$t_e$\]' + '\n```\n'
        source += r'Example: `\[$a$\]`; actual $x_i$.'
        result = audit_text(source)
        self.assertEqual([], result['errors'])
        self.assertEqual(1, result['math_spans'])

    def test_broken_groups_and_unclosed_math_fail(self):
        for source in (r'$x_{a$', '$$\nx=1\n', r'$\left(x$', r'$\begin{aligned}x=1\end{cases}$'):
            with self.subTest(source=source):
                self.assertTrue(audit_text(source)['errors'])

    def test_literal_price_is_not_a_false_math_error(self):
        self.assertEqual([], audit_text('A test costs $10.00 per unit.')['errors'])
        self.assertEqual([], audit_text('A test costs $10')['errors'])
        self.assertTrue(audit_text('$2 + x')['errors'])
        self.assertEqual(1, audit_text('$2$')['math_spans'])

    def test_intentionally_unnumbered_equations_can_be_preserved(self):
        source = '$$\nx=y\n$$\n'
        self.assertTrue(any('has no' in x for x in audit_equations(source)))
        self.assertFalse(any('has no' in x for x in audit_equations(source, require_tags=False)))

    def test_subscript_repairs_preserve_quantity_and_unknown_letters(self):
        self.assertEqual('$c_{p}$', subscript_math('c', 'p'))
        self.assertEqual('$k_{z}$', subscript_math('k', 'z'))
        self.assertEqual('$e_{m}$', subscript_math('e', 'm'))
        self.assertEqual('$T_{s}$', subscript_math('T', 's'))
        self.assertEqual(r'$k_{\mathrm{eff}}$', subscript_math('k', 'eff'))
        self.assertEqual(r'$T_{\mathrm{PCM}}$', subscript_math('T', 'PCM'))
        self.assertEqual('$M_2$', subscript_math('M', '2'))
        self.assertEqual(r'$\Delta T_{p}$', repair_scientific_symbols('Δ*T*<sub>p</sub>'))

    def test_cli_audits_without_rewriting_input(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'input.md'
            source.write_text(r'Window \[$t_s$,$t_e$\]', encoding='utf-8')
            before = hashlib.sha256(source.read_bytes()).hexdigest()
            report = Path(temp) / 'audit.json'
            run = subprocess.run([sys.executable, str(Path(__file__).with_name('audit_scientific_notation.py')), str(source), '--json-report', str(report)], capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(1, run.returncode)
            self.assertTrue(json.loads(report.read_text(encoding='utf-8'))['errors'])
            self.assertEqual(before, hashlib.sha256(source.read_bytes()).hexdigest())


    def test_parenthesized_upright_unit_is_not_a_function(self):
        result=audit_text(r'$k$ ($\mathrm{W\,m^{-1}\,K^{-1}}$)')
        self.assertNotIn('fragmented_function',{w['code'] for w in result['warnings']})

    def test_report_cannot_overwrite_source_or_existing_report(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'input.md'
            source.write_text('$x_i$ is retained.', encoding='utf-8')
            existing = Path(temp) / 'existing.json'
            existing.write_text('keep existing report', encoding='utf-8')
            script = str(Path(__file__).with_name('audit_scientific_notation.py'))
            for report in (source, existing):
                before = report.read_bytes()
                run = subprocess.run(
                    [sys.executable, script, str(source), '--json-report', str(report)],
                    capture_output=True, text=True, encoding='utf-8',
                )
                self.assertNotEqual(0, run.returncode)
                self.assertEqual(before, report.read_bytes())

if __name__ == '__main__':
    unittest.main()
