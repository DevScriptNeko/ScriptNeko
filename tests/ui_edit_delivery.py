"""Own UI fixtures need periodic outbox delivery even without job/provider startup."""


def start_edit_delivery(runtime):
    def deliver():
        while not runtime.closing.is_set():
            runtime.editing.deliver(force=False)
            runtime.closing.wait(2)  # Same cadence as the production supervisor.
    return runtime.start_background(deliver)
