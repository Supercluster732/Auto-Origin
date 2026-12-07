"""Executable entry point; dispatch spawned workers before importing Tk."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        from auto_origin.packaging_check import run

        run(sys.argv[2])
    else:
        from auto_origin.gui import main

        main()
