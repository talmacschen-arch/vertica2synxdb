"""Job interface, ported from com.hashdata.vt2hd.common.Job.

A job runs against a JobContext and returns a boolean overall result. The ctx
type is left unannotated (forward reference) to avoid an import cycle with the
context module.
"""

import abc


class Job(abc.ABC):
    @abc.abstractmethod
    def do_it(self, ctx) -> bool:
        """Run the job against ``ctx``; return True on success."""
        raise NotImplementedError
