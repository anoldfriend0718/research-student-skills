"""Regression checks for value-preserving scientific number/unit typography."""
import unittest
from normalize_scientific_units import normalize_text,audit_html_typography

class ScientificUnitsTests(unittest.TestCase):
    def test_user_visible_number_and_unit(self):
        source='6.88×10<sup>−9</sup> (m<sup>2</sup>∙K)/W'
        fixed,changes=normalize_text(source)
        self.assertEqual(fixed,r'$6.88\times10^{-9}\ \mathrm{m^2\,K\,W^{-1}}$')
        self.assertEqual(changes[0]['original'],source)
    def test_shared_unit_preserves_three_values(self):
        text='6.81×10<sup>−9</sup>, 6.91×10<sup>−9</sup>, 6.88×10<sup>−9</sup> (m<sup>2</sup>∙K)/W'
        fixed,_=normalize_text(text)
        self.assertEqual(fixed.count(r'\times10^{-9}'),3)
        self.assertEqual(fixed.count('W^{-1}'),1)
    def test_citations_and_author_markers_are_untouched(self):
        text='Name <sup>a,*</sup>. Work <sup>1-3</sup>, m<sup>2</sup>.'
        fixed,_=normalize_text(text)
        self.assertIn('<sup>a,*</sup>',fixed);self.assertIn('<sup>1-3</sup>',fixed)
    def test_math_and_code_are_protected(self):
        text='$x=6.81×10<sup>-9</sup>$\n`W/(m·K)`\n```md\nW/(m·K)\n```\n    W/(m·K)\n'
        self.assertEqual(normalize_text(text)[0],text)
    def test_unicode_powers_and_unchanged_scale(self):
        text='0.103 g/cm³; 5 W/m²; 1.95 Å<sup>-1</sup>'
        fixed,_=normalize_text(text)
        self.assertIn(r'0.103 $\mathrm{g\,cm^{-3}}$',fixed)
        self.assertIn(r'5 $\mathrm{W\,m^{-2}}$',fixed)
        self.assertIn(r'1.95 $\text{Å}^{-1}$',fixed)
    def test_energy_bond_units(self):
        text='kcal∙mol<sup>-1</sup>∙Å<sup>-4</sup>'
        fixed,_=normalize_text(text)
        self.assertEqual(fixed,r'$\mathrm{kcal\,mol^{-1}}\,\text{Å}^{-4}$')
    def test_unknown_compound_is_not_guessed(self):
        text='(m<sup>3</sup>∙K)/W'
        self.assertEqual(normalize_text(text)[0],text)
    def test_baseline_exponent_is_not_guessed(self):
        text='6.81×10−9; 6.81×10 - 9'
        self.assertEqual(normalize_text(text)[0],text)
    def test_idempotence(self):
        fixed,_=normalize_text('1.5724×10<sup>-7</sup>; W∙m<sup>-1</sup>∙K<sup>-1</sup>')
        self.assertEqual(normalize_text(fixed),(fixed,[]))
    def test_unclosed_and_longer_fences_are_protected(self):
        for text in ('```md\nW/(m·K)\n','```md\nW/(m·K)\n````\n'):
            self.assertEqual(normalize_text(text)[0],text)
    def test_html_fragment_audit_distinguishes_citations(self):
        self.assertEqual(len(audit_html_typography('6.81×10<sup>−9</sup> (m<sup>2</sup>∙K)/W')),1)
        self.assertFalse(audit_html_typography('Work <sup>1-3</sup>; Name <sup>a,*</sup>'))

if __name__=='__main__':unittest.main()
