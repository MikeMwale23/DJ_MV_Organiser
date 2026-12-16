"""Entry point for the packaged Windows program (and `python run_app.py` from source)."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()  # needed for the heat scan's worker processes in the .exe
    if "--self-test" in sys.argv:
        from djmv.selftest import run

        i = sys.argv.index("--self-test")
        sys.exit(run(sys.argv[i + 1] if len(sys.argv) > i + 1 else None))
    from djmv.ui.app import main

    sys.exit(main())
