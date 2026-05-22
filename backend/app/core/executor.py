"""UnixBench execution engine."""

import asyncio
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Callable, Any
from pathlib import Path
import os

from app.config import get_settings
from app.core.ssh_manager import SSHConnectionPool, SSHExecutor
from app.core.deployer import UnixBenchDeployer
from app.core.parser import UnixBenchParser, BenchmarkResult


class BenchmarkExecutor:
    """
    UnixBench execution engine with streaming support.

    Features:
    - Parameter customization (-c, -i, test selection)
    - Background execution via nohup
    - Real-time log streaming
    - Progress tracking
    - Task cancellation
    """

    # Default test suite
    DEFAULT_TESTS = ["index"]

    def __init__(
        self,
        ssh_pool: SSHConnectionPool,
        ws_manager=None
    ):
        self.ssh = ssh_pool
        self.executor = SSHExecutor(ssh_pool)
        self.parser = UnixBenchParser()
        self.ws_manager = ws_manager
        self.settings = get_settings()

        # Running tasks tracking
        self._running_tasks: Dict[str, Dict[str, Any]] = {}

    def build_command(
        self,
        target_path: str,
        concurrency: Optional[List[int]] = None,
        iterations: Optional[int] = None,
        tests: Optional[List[str]] = None,
        output_file: Optional[str] = None,
        csv_output: bool = True
    ) -> str:
        """
        Build UnixBench Run command with parameters.

        Args:
            target_path: Installation path
            concurrency: List of concurrency levels, e.g., [1, 4]
            iterations: Number of iterations per test
            tests: Specific tests to run
            output_file: Output file name
            csv_output: Enable CSV output

        Returns:
            Command string
        """
        unixbench_dir = f"{target_path}/byte-unixbench-master/UnixBench"
        cmd_parts = [f"cd {unixbench_dir}"]

        # Environment variables
        env_vars = []
        if csv_output:
            env_vars.append("UB_OUTPUT_CSV=true")
        if output_file:
            env_vars.append(f'UB_OUTPUT_FILE_NAME="{output_file}"')

        if env_vars:
            cmd_parts.append(" && ".join(["export " + v for v in env_vars]))

        # Build Run command
        run_cmd = "./Run"

        if concurrency:
            for c in concurrency:
                run_cmd += f" -c {c}"

        if iterations:
            run_cmd += f" -i {iterations}"

        if tests:
            run_cmd += " " + " ".join(tests)
        else:
            run_cmd += " " + " ".join(self.DEFAULT_TESTS)

        cmd_parts.append(run_cmd)

        return " && ".join(cmd_parts)

    def build_command_with_log(
        self,
        target_path: str,
        log_file: str,
        concurrency: Optional[List[int]] = None,
        iterations: Optional[int] = None,
        tests: Optional[List[str]] = None,
        csv_output: bool = True
    ) -> str:
        """Build command that redirects output to log file."""
        unixbench_dir = f"{target_path}/byte-unixbench-master/UnixBench"

        # Build Run arguments
        run_args = ""
        if concurrency:
            for c in concurrency:
                run_args += f" -c {c}"
        if iterations:
            run_args += f" -i {iterations}"
        if tests:
            run_args += " " + " ".join(tests)
        else:
            run_args += " " + " ".join(self.DEFAULT_TESTS)

        # Ensure Run script has execute permission
        # Set PATH to include unixbench_dir first (for fake make in prebuilt mode)
        # Use system perl to run
        return f"cd {unixbench_dir} && chmod +x Run pgms/*.sh 2>/dev/null && rm -f {log_file}; PATH=\"{unixbench_dir}:$PATH\" perl Run{run_args} 2>&1 | tee {log_file}"

    async def execute(
        self,
        client,
        instance_eip: str,
        target_path: str,
        task_id: str,
        params: Optional[Dict[str, Any]] = None,
        log_callback: Optional[Callable[[str, str], None]] = None,
        db_session=None
    ) -> Dict[str, Any]:
        """
        Execute benchmark with streaming output.

        Args:
            client: SSH client
            instance_eip: Instance IP
            target_path: Installation path
            task_id: Task ID
            params: Execution parameters
            log_callback: Callback for log lines (line, level)
            db_session: Database session for updates

        Returns:
            {
                'task_id': str,
                'status': str,
                'start_time': datetime,
                'end_time': datetime,
                'log_file': str,
                'report_file': str,
                'result': BenchmarkResult
            }
        """
        params = params or {}
        result = {
            'task_id': task_id,
            'status': 'pending',
            'start_time': datetime.utcnow(),
            'end_time': None,
            'log_file': None,
            'report_file': None,
            'result': None,
            'error_message': None
        }

        # Track task
        self._running_tasks[task_id] = {
            'instance_eip': instance_eip,
            'started_at': result['start_time'],
            'cancelled': False
        }

        try:
            # Set log file path
            unixbench_dir = f"{target_path}/byte-unixbench-master/UnixBench"
            log_file = f"{unixbench_dir}/result-{task_id}.log"
            result['log_file'] = log_file

            # Build command with log redirection
            command = self.build_command_with_log(
                target_path=target_path,
                log_file=log_file,
                concurrency=params.get('concurrency'),
                iterations=params.get('iterations'),
                tests=params.get('tests'),
                csv_output=True
            )

            # Debug: print actual command
            print(f"[DEBUG] Task {task_id} executing command: {command}")

            result['status'] = 'running'

            # Broadcast status update
            if self.ws_manager:
                await self.ws_manager.broadcast_status(
                    task_id, 'running', 'Benchmark execution started'
                )

            # Execute with streaming
            import threading
            log_lines = []  # Collect logs to broadcast later
            log_lock = threading.Lock()

            def stream_callback(line: str):
                """Process each line of output."""
                # Detect line type
                level = 'info'
                if 'error' in line.lower() or 'fail' in line.lower():
                    level = 'error'
                elif 'warning' in line.lower():
                    level = 'warning'

                # Call user callback
                if log_callback:
                    log_callback(line, level)

                # Collect log for later broadcast
                with log_lock:
                    log_lines.append((line, level))

            # Run command with streaming
            exit_code, stdout, stderr = await asyncio.to_thread(
                self.ssh.execute_streaming,
                client,
                command,
                stream_callback,
                timeout=self.settings.execution_timeout
            )

            # Broadcast collected logs
            if self.ws_manager:
                with log_lock:
                    for line, level in log_lines[-100:]:  # Last 100 lines
                        try:
                            await self.ws_manager.broadcast_log(task_id, line, level)
                        except:
                            pass

            # Check if cancelled
            if self._running_tasks.get(task_id, {}).get('cancelled'):
                result['status'] = 'cancelled'
                result['error_message'] = 'Task cancelled by user'
                return result

            if exit_code != 0:
                result['status'] = 'failed'
                result['error_message'] = stderr[:1000] if stderr else 'Unknown error'

                if self.ws_manager:
                    await self.ws_manager.broadcast_error(
                        task_id, result['error_message']
                    )
            else:
                result['status'] = 'completed'

                # Download and parse results
                try:
                    result['result'] = await self._fetch_and_parse_results(
                        client, log_file
                    )

                    if self.ws_manager and result['result']:
                        await self.ws_manager.broadcast_result(
                            task_id, result['result']
                        )
                except Exception as e:
                    result['error_message'] = f"Failed to parse results: {str(e)}"

            result['end_time'] = datetime.utcnow()

            # Broadcast final status
            if self.ws_manager:
                await self.ws_manager.broadcast_status(
                    task_id, result['status'], result['error_message'] or 'Completed'
                )

        except Exception as e:
            result['status'] = 'failed'
            result['error_message'] = str(e)
            result['end_time'] = datetime.utcnow()

            if self.ws_manager:
                await self.ws_manager.broadcast_error(task_id, str(e))

        finally:
            # Cleanup tracking
            if task_id in self._running_tasks:
                del self._running_tasks[task_id]

        return result

    async def _fetch_and_parse_results(
        self,
        client,
        log_file: str
    ) -> Optional[BenchmarkResult]:
        """Fetch result file and parse it."""
        exit_code, stdout, _ = await asyncio.to_thread(
            self.ssh.execute_command,
            client,
            f"cat {log_file} 2>/dev/null"
        )

        if exit_code == 0 and stdout:
            return self.parser.parse_log_file(stdout)

        return None

    def cancel_task(self, task_id: str) -> bool:
        """Cancel running task."""
        if task_id in self._running_tasks:
            self._running_tasks[task_id]['cancelled'] = True
            return True
        return False

    def get_running_tasks(self) -> Dict[str, Dict[str, Any]]:
        """Get all running tasks."""
        return self._running_tasks.copy()

    async def get_progress(self, client, log_file: str) -> Dict[str, Any]:
        """
        Get execution progress from log file.

        Returns:
            Progress dict with current_test, tests_completed, etc.
        """
        exit_code, stdout, _ = await asyncio.to_thread(
            self.ssh.execute_command,
            client,
            f"cat {log_file} 2>/dev/null | tail -100"
        )

        if exit_code == 0 and stdout:
            return self.parser.parse_progress(stdout)

        return {
            'current_test': None,
            'tests_completed': 0,
            'tests_total': 0,
            'elapsed_time': 0
        }
