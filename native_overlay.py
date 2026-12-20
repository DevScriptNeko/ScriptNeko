"""Source/installed CLI entry point; importing it does not load Tk or Win32."""


def main():
    from pathlib import Path
    import sys
    source = Path(__file__).resolve().parent / 'src'
    if source.is_dir():
        sys.path.insert(0, str(source))
    from scriptneko.platform_requirements import require_supported_runtime
    require_supported_runtime()
    from scriptneko.desktop.launcher import main as launch, prewarm
    if sys.argv[1:] == ['--prewarm']:
        prewarm()
    else:
        launch()


if __name__ == '__main__':
    main()
