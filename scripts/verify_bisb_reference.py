import csv
import sys
from pathlib import Path

import numpy as np
import originpro as op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from auto_origin.thermal import (
    ThermalSettings,
    discover_thermal,
    load_thermal,
    process_thermal,
)
from auto_origin.thermal_origin import origin_smoother


def main():
    src = Path("testdata")
    data = load_thermal(discover_thermal(src / "Thermo"))
    op.set_show(False)
    try:
        assert op.open(str((src / "BiSb-12-1.opju").resolve()), readonly=True)
        ref = {}
        for b in op.pages("w"):
            if b.lname.startswith("Thermo-"):
                t = int(b.lname.split("-")[1].split()[0])
                ws = b["Sheet4" if t == 40 else "Sheet1"]
                ref[t] = np.array([ws.to_list(i) for i in range(5)])
            if b.lname == "80K_3T_n3T_8mA":
                aux = b["Sheet1"]
                j, n, p, r, total = (
                    np.array(aux.to_list(i)) for i in (9, 13, 15, 17, 19)
                )
                print("Aux P replay max error", np.max(abs(0.9796 * j / n - p)))
                print("Aux T replay max error", np.max(abs((p + r) / 2 - total)))
        op.new()
        out = process_thermal(
            data, ThermalSettings(), smoother=origin_smoother(op.new_sheet())
        )
        with Path("artifacts/BiSb_reference_replay.csv").open(
            "w", newline="", encoding="utf-8-sig"
        ) as f:
            writer = csv.writer(f)
            writer.writerow(
                "T_K B_T dT_recomputed dT_reference S_using_aux_factor S_reference N_before_geometry N_reference k_using_reference_factor k_reference".split()
            )
            nerr = []
            serr = []
            kerr = []
            formulaerr = []
            for curve in out.curves:
                b, dt, s, n, k = ref[curve.temperature]
                assert np.allclose(curve.field_t, b, rtol=0, atol=1e-12)
                even = np.array(curve.stages["K1"][6])
                sc = -0.9796 * np.array(curve.seebeck)
                nc = np.array(curve.stages["N"][29])
                kc = 2.8791 / even
                writer.writerows(
                    zip(
                        np.full(b.size, curve.temperature),
                        b,
                        even,
                        dt,
                        sc,
                        s,
                        nc,
                        n,
                        kc,
                        k,
                    )
                )
                formulaerr.extend(abs(2.8791 / dt - k))
                serr.extend(abs(sc - s))
                kerr.extend(abs(kc - k))
                factor = np.dot(nc, n) / np.dot(nc, nc)
                nerr.extend(abs(nc * factor - n))
                print(
                    curve.temperature,
                    "N fitted factor / residual",
                    factor,
                    max(abs(nc * factor - n)),
                )
                if curve.temperature == 80:
                    print(
                        "80K -3T: S,ref,N before geometry,ref,k,ref",
                        sc[0],
                        s[0],
                        nc[0],
                        n[0],
                        kc[0],
                        k[0],
                    )
            print(
                "Matched points",
                len(serr),
                "max errors: k formula, S, k, fitted N",
                max(formulaerr),
                max(serr),
                max(kerr),
                max(nerr),
            )
    finally:
        op.exit()


if __name__ == "__main__":
    main()
