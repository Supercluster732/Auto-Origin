"""Summary labels follow the user-supplied worksheet reference templates."""


def summary_labels(mode, temperature, protocol, field_oe, elements, *, sample=None):
    # Element symbols identify the normalization basis, not an assumed valence.
    atom = f"({elements})" if "+" in elements else elements
    moment_unit = f"emu/(mol · {atom})"
    chi_unit = f"emu/(mol · Oe · {atom})"
    bohr_unit = f"μB/{atom}"
    sample_label = f"-{sample.formula}-{sample.mass_g:.12g}g" if sample else ""
    if mode == "MH":
        t = f"{temperature:g}K"
        return (
            [
                "Magnetic Field",
                "Magnetic Field",
                "Moment",
                "Molar Magnetization",
                "Magnetization",
                "Magnetization",
            ],
            ["Oe", "T", "emu", "emu/mol", moment_unit, bohr_unit],
            ["", "", t + sample_label, "per f.u.", t, t],
        )
    condition = f"{protocol}-{field_oe / 10000:g}T"
    return (
        [
            "Temperature",
            "Moment",
            "Molar Magnetization",
            "Magnetization",
            "χ",
            "1/χ",
            "Magnetization",
            "χT",
        ],
        [
            "K",
            "emu",
            "emu/mol",
            moment_unit,
            chi_unit,
            f"(mol · Oe · {atom})/emu",
            bohr_unit,
            f"emu·K/(mol · Oe · {atom})",
        ],
        [
            "",
            condition + sample_label,
            "per f.u.",
            condition,
            condition,
            condition,
            condition,
            condition,
        ],
    )
