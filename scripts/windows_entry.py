"""Entry point for the standalone Windows GUI build."""

from __future__ import annotations

import sys

if __name__ == "__main__":
    if "--smoke-test" in sys.argv:
        from tkinter import Tk

        from zapret_keenetic.deployer import RouterApi
        from zapret_keenetic.gui import ConverterApp

        # No network request: building the opener validates the frozen SSL
        # runtime, which is initialized even for an HTTP router address.
        try:
            RouterApi("https://router.invalid/")
        except Exception:
            if sys.stderr is not None:
                import traceback
                traceback.print_exc()
            raise SystemExit(1)

        root = Tk()
        root.withdraw()
        try:
            ConverterApp(root)
            root.update_idletasks()
        finally:
            root.destroy()

        raise SystemExit(0)
    from zapret_keenetic.gui import main

    main()
