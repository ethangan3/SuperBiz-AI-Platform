from backend.app.memory.policies import decide_memory_policy
from backend.app.memory.schemas import MemoryCandidate


def validate_candidate_memory(candidate: MemoryCandidate) -> tuple[bool, str | None]:
    """Validate whether a candidate is safe and useful enough for long-term memory."""
    decision = decide_memory_policy(candidate, auto_save_min_confidence=0.4, pending_min_confidence=0.4)
    return decision.should_persist, None if decision.should_persist else decision.reason
