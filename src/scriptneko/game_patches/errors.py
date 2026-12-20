class PatchError(ValueError):
    """Stable public code, never a machine path or plugin exception."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code
