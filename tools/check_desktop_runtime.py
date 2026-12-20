"""Check the installed desktop interpreter without opening an overlay window."""
import tkinter


if __name__ == '__main__':
    print('Tk runtime:', tkinter.Tcl().eval('info patchlevel'))
