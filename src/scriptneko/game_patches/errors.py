class PatchError(ValueError):
    """Stable public code, never a machine path or plugin exception."""

    def __init__(self, code, *, differences=()):
        super().__init__(code)
        self.code = code
        self.differences = tuple(differences)
