"""Run private Hall and MR previews; never attach to an existing Origin app."""

from auto_origin.electrical import preprocess
from auto_origin.hall import HallSettings, prepare_hall
from auto_origin.hall_origin import start_preview
from auto_origin.mr import MRSettings, prepare_mr
from scripts.verify_cleaning_gui import demo


def main():
    plan = preprocess(demo())
    for item, settings in (
        (prepare_hall(plan)[0], HallSettings(points=101)),
        (prepare_mr(plan)[0], MRSettings(points=101)),
    ):
        process, receiver = start_preview(item, settings)
        assert receiver.poll(90), "Preview timed out"
        result = receiver.recv()
        process.join(15)
        assert process.exitcode == 0, process.exitcode
        assert result[0] == "done", result
        assert len(result[1]["columns"]) == 26
        print(type(settings).__name__, "PREVIEW_PASS", flush=True)
        receiver.close()
        process.close()


if __name__ == "__main__":
    main()
