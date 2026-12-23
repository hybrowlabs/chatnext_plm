# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Form scripts may only call methods that exist and are whitelisted."""
import ast
import pathlib
import re
import unittest

DT = pathlib.Path(__file__).resolve().parent.parent / "chatnext_plm" / "chatnext_plm" / "doctype"


def _whitelisted(py_path):
    out = set()
    for node in ast.walk(ast.parse(py_path.read_text())):
        if isinstance(node, ast.FunctionDef):
            for d in node.decorator_list:
                text = ast.unparse(d)
                if text.startswith("frappe.whitelist"):
                    out.add(node.name)
    return out


class TestFormScripts(unittest.TestCase):
    def test_scripts_call_whitelisted_methods(self):
        scripts = list(DT.glob("*/*.js"))
        self.assertGreaterEqual(len(scripts), 2)
        for js in scripts:
            py = js.with_suffix(".py")
            allowed = _whitelisted(py)
            text = js.read_text()
            for name in re.findall(r'frm\.call\("(\w+)"', text):
                self.assertIn(name, allowed, (js, name))
            for name in re.findall(r'PLM_REV \+ "\.(\w+)"', text):
                self.assertIn(name, allowed, (js, name))
            for module, name in re.findall(r'"(chatnext_plm\.[\w.]+)\.(\w+)"', text):
                if name != js.stem:  # the module path constant itself
                    target = DT.parent.parent.parent / (module.replace(".", "/") + ".py")
                    self.assertIn(name, _whitelisted(target), (js, module, name))

    def test_one_way_document_actions_ask_first(self):
        source = (DT / "plm_document" / "plm_document.js").read_text()
        for method in ("release", "make_obsolete"):
            call = r'frm\.call\("%s"\)' % method
            confirmed = re.findall(r"frappe\.confirm\([^;]*?" + call, source)
            self.assertEqual((len(re.findall(call, source)), len(confirmed)), (1, 1), method)


if __name__ == "__main__":
    unittest.main()
