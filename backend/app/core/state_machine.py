"""Instance state management with state machine."""

from enum import Enum
from typing import Optional, Dict
from datetime import datetime
from dataclasses import dataclass, field


class InstanceStatus(str, Enum):
    """Instance status enumeration."""
    NOT_INSTALLED = "NOT_INSTALLED"
    INSTALLING = "INSTALLING"
    INSTALLED = "INSTALLED"
    INSTALL_FAILED = "INSTALL_FAILED"
    RUNNING = "RUNNING"
    ERROR = "ERROR"


# Valid state transitions
VALID_TRANSITIONS = {
    InstanceStatus.NOT_INSTALLED: [InstanceStatus.INSTALLING, InstanceStatus.ERROR],
    InstanceStatus.INSTALLING: [InstanceStatus.INSTALLED, InstanceStatus.INSTALL_FAILED, InstanceStatus.ERROR],
    InstanceStatus.INSTALLED: [InstanceStatus.RUNNING, InstanceStatus.INSTALLING, InstanceStatus.ERROR],
    InstanceStatus.INSTALL_FAILED: [InstanceStatus.INSTALLING, InstanceStatus.ERROR],
    InstanceStatus.RUNNING: [InstanceStatus.INSTALLED, InstanceStatus.ERROR],
    InstanceStatus.ERROR: [InstanceStatus.INSTALLING, InstanceStatus.NOT_INSTALLED],
}


@dataclass
class InstanceState:
    """State of a single instance."""
    eip: str
    status: InstanceStatus = InstanceStatus.NOT_INSTALLED
    target_path: str = "/tmp/unixbench_test"
    version: Optional[str] = None
    os_type: Optional[str] = None
    last_check: Optional[datetime] = None
    error_message: Optional[str] = None

    def can_transition_to(self, new_status: InstanceStatus) -> bool:
        """Check if transition to new status is valid."""
        return new_status in VALID_TRANSITIONS.get(self.status, [])


class InstanceStateManager:
    """Manager for instance states."""

    def __init__(self):
        self._states: Dict[str, InstanceState] = {}

    def get_state(self, eip: str) -> InstanceState:
        """Get or create state for instance."""
        if eip not in self._states:
            self._states[eip] = InstanceState(eip=eip)
        return self._states[eip]

    def update_state(
        self,
        eip: str,
        status: InstanceStatus,
        error_message: Optional[str] = None,
        version: Optional[str] = None,
        os_type: Optional[str] = None
    ) -> InstanceState:
        """Update instance state with validation."""
        state = self.get_state(eip)

        if not state.can_transition_to(status):
            raise ValueError(
                f"Invalid state transition from {state.status} to {status} for {eip}"
            )

        state.status = status
        state.last_check = datetime.utcnow()

        if error_message is not None:
            state.error_message = error_message
        if version is not None:
            state.version = version
        if os_type is not None:
            state.os_type = os_type

        return state

    def set_error(self, eip: str, error_message: str) -> InstanceState:
        """Set instance to error state."""
        return self.update_state(eip, InstanceStatus.ERROR, error_message=error_message)

    def set_installing(self, eip: str, force: bool = False) -> InstanceState:
        """Set instance to installing state."""
        state = self.get_state(eip)

        # If force=True, allow reinstallation from any state
        if force:
            # Directly set status without transition validation
            state.status = InstanceStatus.INSTALLING
            state.last_check = datetime.utcnow()
            return state

        allowed_states = [InstanceStatus.NOT_INSTALLED, InstanceStatus.INSTALL_FAILED, InstanceStatus.ERROR]
        # Still allow INSTALLING -> INSTALLING (idempotent)
        if state.status == InstanceStatus.INSTALLING:
            return state
        if state.status not in allowed_states:
            raise ValueError(f"Cannot start installation from state {state.status}")
        return self.update_state(eip, InstanceStatus.INSTALLING)

    def set_installed(self, eip: str, version: str, os_type: str) -> InstanceState:
        """Set instance to installed state."""
        return self.update_state(
            eip,
            InstanceStatus.INSTALLED,
            version=version,
            os_type=os_type
        )

    def set_install_failed(self, eip: str, error_message: str) -> InstanceState:
        """Set instance to install failed state."""
        return self.update_state(eip, InstanceStatus.INSTALL_FAILED, error_message=error_message)

    def set_running(self, eip: str) -> InstanceState:
        """Set instance to running state."""
        return self.update_state(eip, InstanceStatus.RUNNING)

    def set_completed(self, eip: str) -> InstanceState:
        """Set instance back to installed after test completion."""
        return self.update_state(eip, InstanceStatus.INSTALLED)

    def remove_state(self, eip: str) -> bool:
        """Remove instance state."""
        if eip in self._states:
            del self._states[eip]
            return True
        return False

    def get_all_states(self) -> Dict[str, InstanceState]:
        """Get all instance states."""
        return self._states.copy()
