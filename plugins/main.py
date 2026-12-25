"""KiCad starts this file, in a process of its own, when the button is pressed."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main() -> int:
    try:
        import wx
    except ImportError:
        print(
            "This plugin needs wxPython, which KiCad brings along on Windows and macOS. "
            "On Linux install your distribution's package (python3-wxgtk4.0).",
            file=sys.stderr,
        )
        return 1

    from sheetsdata_kicad import service, settings
    from sheetsdata_kicad.libraries import find_places
    from sheetsdata_kicad.window import Window

    app = wx.App()
    places = find_places(os.environ, HERE)
    endpoint = os.environ.get("SHEETSDATA_KICAD_URL") or service.ENDPOINT

    def ask(part: str, key: str, *, kicad: str) -> service.Answer:
        return service.ask(part, key, endpoint=endpoint, kicad=kicad)

    window = Window(
        places, settings.load(places.settings), ask=ask, kicad=places.settings.name
    )
    window.ShowModal()
    window.Destroy()
    del app
    return 0


if __name__ == "__main__":
    # What a plugin prints, KiCad shows. An error's own text could hold anything a
    # request had, so its kind and place are all that is said.
    try:
        sys.exit(main())
    except Exception as exc:
        trace = exc.__traceback__
        while trace is not None and trace.tb_next is not None:
            trace = trace.tb_next
        where = f"{Path(trace.tb_frame.f_code.co_filename).name}:{trace.tb_lineno}" if trace else ""
        print(f"SheetsData plugin: {type(exc).__name__} at {where}", file=sys.stderr)
        sys.exit(1)
