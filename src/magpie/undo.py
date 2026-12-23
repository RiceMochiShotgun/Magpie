class Steps:
    """Remembers how something looked after each change, to go back and forth between them."""

    def __init__(self) -> None:
        self.start(None)

    def start(self, state: object) -> None:
        self.current = state
        self.earlier: list = []
        self.later: list = []

    def add(self, state: object) -> None:
        if state != self.current:
            self.earlier.append(self.current)
            self.later = []
            self.current = state

    def undo(self) -> object:
        self.later.append(self.current)
        self.current = self.earlier.pop()
        return self.current

    def redo(self) -> object:
        self.earlier.append(self.current)
        self.current = self.later.pop()
        return self.current
