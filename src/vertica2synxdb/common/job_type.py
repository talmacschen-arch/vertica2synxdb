"""Job type enum, ported from common.JobType."""

from enum import Enum, auto


class JobType(Enum):
    SCHEMA_MIGRATION_JOB = auto()
    DATA_MIGRATION_JOB = auto()
    APPLICATION_PYTHON_MIGRATION_JOB = auto()
    DATA_COMPARISON_JOB = auto()
    TESTDATA_JOB = auto()
    QUERY_JOB = auto()
    TRANSFER_JOB = auto()
    UNKNOWN_JOB = auto()
