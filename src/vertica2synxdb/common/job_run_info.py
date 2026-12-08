"""Job run record, ported from com.hashdata.vt2hd.common.JobRunInfo."""

from dataclasses import dataclass
from typing import Optional


@dataclass
class JobRunInfo:
    job_id: Optional[str] = None
    job_operator: Optional[str] = None
    job_type: Optional[str] = None
    source_warehouse: Optional[str] = None
    target_warehouse: Optional[str] = None
    input_model_python: Optional[str] = None
    job_start_date: Optional[str] = None
    job_end_date: Optional[str] = None
    job_execution_time: Optional[str] = None
    job_execution_state: Optional[str] = None
