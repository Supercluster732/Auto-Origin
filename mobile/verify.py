"""Compare the built mobile calculator against the desktop version with Node.js."""
import json
import math
import subprocess

from auto_origin.molar_calculator import (
    ATOMIC_MASS, calculate_element_masses, calculate_masses_from_known_element,
)
from .build import build, out


def verify():
    build()
    html = (out / "index.html").read_text(encoding="utf-8")
    js = html.split("<script>")[1].split("const byId")[0]
    formulas = [*ATOMIC_MASS, "H2O", "Co", "CO", "Ca(OH)2", "Fe2(SO4)3",
                "(NH4)0.5H2PO4", "K4[Fe(CN)6]", "CuSO4*5H2O", "CuSO4·5H2O",
                "Ba0.5Sr0.5TiO3", "Bi2Te3", "C0.5H1.5"]
    invalid = ["", "H0", "H2O*", "(OH]", "Ca()", "Po", "Na..3", "2", "co"]
    cases = []
    expected = []
    for formula in formulas:
        molar, rows = calculate_element_masses(formula, 2.5)
        cases.append([formula, 2.5, None])
        expected.append((2.5, molar, rows))
        for row in rows:
            args = (formula, row["element"], 1.25)
            cases.append([formula, 1.25, row["element"]])
            expected.append(calculate_masses_from_known_element(*args))
    js += """
const [cases, invalid] = JSON.parse(require('fs').readFileSync(0,'utf8'))
for (const formula of invalid) {
  require('assert').throws(() => parseFormula(formula))
}
require('assert').deepStrictEqual(parseFormula('H₂O'), parseFormula('H2O'))
require('assert').strictEqual(calculate(parseFormula('H2O'),0,'O').total,0)
console.log(JSON.stringify(cases.map(([f,g,k]) => calculate(parseFormula(f),g,k))))
"""
    actual = json.loads(subprocess.check_output(
        ["node", "-e", js], input=json.dumps([cases, invalid]).encode()))
    for case, result, (total, molar, rows) in zip(cases, actual, expected, strict=True):
        assert math.isclose(total, result["total"], rel_tol=1e-13), case
        assert math.isclose(molar, result["molar"], rel_tol=1e-13), case
        for row, mobile in zip(rows, result["rows"], strict=True):
            assert row["element"] == mobile["symbol"], case
            for key, field in [("count", "count"), ("atomic_mass", "atomic"),
                               ("relative_mass", "relative"), ("mass_fraction", "fraction"),
                               ("needed_mass", "needed")]:
                assert math.isclose(row[key], mobile[field], rel_tol=1e-13), case
    print(len(cases), "desktop comparisons passed")


if __name__ == "__main__":
    verify()
