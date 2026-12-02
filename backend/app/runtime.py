class Runtime:
    """Test and worker hooks. Production leaves every override empty."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.collector_override = None
        self.llm_override = None
        self.buffer_factory = None
        self.fail_stages: list[str] = []

    def checkpoint(self, stage: str) -> None:
        if stage in self.fail_stages:
            self.fail_stages.remove(stage)
            raise RuntimeError(f"Injected failure at {stage}")


runtime = Runtime()
