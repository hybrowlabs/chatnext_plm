# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.

"""The part page shows a rich-text description as text, not as markup."""

import unittest

from chatnext_plm.logic.persona import plain_text


class TestPlainText(unittest.TestCase):
    def test_tags_go_and_blocks_become_lines(self):
        html = ('<div class="ql-editor read-mode"><p>M6 &amp; M8 <strong>bolts</strong></p>'
                "<ol><li>zinc</li><li>steel<br>grade 8.8</li></ol></div>")
        self.assertEqual(plain_text(html), "M6 & M8 bolts\nzinc\nsteel\ngrade 8.8")

    def test_text_that_was_never_markup_is_kept(self):
        self.assertEqual(plain_text("Gap < 2 mm\nDeburr"), "Gap < 2 mm\nDeburr")

    def test_words_of_two_blocks_or_cells_stay_apart(self):
        self.assertEqual(plain_text("<p>Teeth</p>a &lt; b"), "Teeth\na < b")
        self.assertEqual(plain_text("<table><tr><th>Bore</th><td>8 mm</td></tr><tr><td>H7</td></tr></table>note"),
                         "Bore 8 mm\nH7\nnote")

    def test_the_last_letters_of_a_text_are_kept(self):
        self.assertEqual(plain_text("bolts &amp"), "bolts &")

    def test_an_empty_description_is_empty(self):
        for value in (None, "", "<div><p><br></p></div>"):
            self.assertEqual(plain_text(value), "")


if __name__ == "__main__":
    unittest.main()
