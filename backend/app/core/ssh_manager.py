"""SSH connection pool and command execution."""

import paramiko
import asyncio
import threading
from typing import Dict, Optional, Tuple, Callable
from contextlib import contextmanager
import socket
from datetime import datetime

from app.config import get_settings


class SSHConnectionPool:
    """
    Thread-safe SSH connection pool with async support.

    Features:
    - Connection reuse across requests
    - Automatic reconnection on failure
    - Timeout handling
    - Streaming output support
    """

    def __init__(self, max_connections: int = 20, timeout: int = 30):
        self._pool: Dict[str, paramiko.SSHClient] = {}
        self._locks: Dict[str, threading.Lock] = {}
        self._pool_lock = threading.Lock()
        self._max_connections = max_connections
        self._timeout = timeout

    def _get_connection_key(self, host: str, username: str, port: int = 22) -> str:
        """Generate connection key."""
        return f"{username}@{host}:{port}"

    def _create_connection(
        self,
        host: str,
        username: str,
        password: Optional[str] = None,
        key_filename: Optional[str] = None,
        port: int = 22
    ) -> paramiko.SSHClient:
        """Create new SSH connection."""
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        connect_kwargs = {
            "hostname": host,
            "port": port,
            "username": username,
            "timeout": self._timeout,
            "allow_agent": False,
            "look_for_keys": False,
            "banner_timeout": 30,  # Wait for banner
        }

        if password:
            connect_kwargs["password"] = password
        elif key_filename:
            connect_kwargs["key_filename"] = key_filename

        try:
            client.connect(**connect_kwargs)
            # Set keepalive to prevent connection drops
            transport = client.get_transport()
            if transport:
                transport.set_keepalive(15)  # Send keepalive every 15 seconds
            return client
        except Exception as e:
            client.close()
            raise

    def get_connection(
        self,
        host: str,
        username: str,
        password: Optional[str] = None,
        key_filename: Optional[str] = None,
        port: int = 22
    ) -> paramiko.SSHClient:
        """Get or create SSH connection."""
        key = self._get_connection_key(host, username, port)

        with self._pool_lock:
            if key not in self._locks:
                self._locks[key] = threading.Lock()
            lock = self._locks[key]

        with lock:
            # Check existing connection
            if key in self._pool:
                client = self._pool[key]
                # Test connection and SFTP channel
                try:
                    transport = client.get_transport()
                    if transport and transport.is_active():
                        # Also test SFTP channel
                        try:
                            sftp = client.open_sftp()
                            sftp.close()
                            return client  # Connection is fully healthy
                        except:
                            # SFTP not working, recreate connection
                            pass
                except:
                    pass
                # Connection dead or SFTP not working, remove it
                try:
                    client.close()
                except:
                    pass
                del self._pool[key]

            # Create new connection
            client = self._create_connection(host, username, password, key_filename, port)
            self._pool[key] = client
            return client

    def release_connection(self, host: str, username: str, port: int = 22):
        """Release connection from pool."""
        key = self._get_connection_key(host, username, port)
        with self._pool_lock:
            if key in self._pool:
                try:
                    self._pool[key].close()
                except:
                    pass
                del self._pool[key]

    async def close_all(self):
        """Close all connections."""
        with self._pool_lock:
            for client in self._pool.values():
                try:
                    client.close()
                except:
                    pass
            self._pool.clear()

    def execute_command(
        self,
        client: paramiko.SSHClient,
        command: str,
        timeout: Optional[int] = None,
        environment: Optional[dict] = None
    ) -> Tuple[int, str, str]:
        """
        Execute command and return (exit_code, stdout, stderr).
        """
        timeout = timeout or self._timeout

        # Build environment string if provided
        if environment:
            env_str = " ".join(f"{k}='{v}'" for k, v in environment.items())
            command = f"export {env_str} && {command}"

        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)

        exit_code = stdout.channel.recv_exit_status()
        stdout_str = stdout.read().decode('utf-8', errors='replace')
        stderr_str = stderr.read().decode('utf-8', errors='replace')

        return exit_code, stdout_str, stderr_str

    def execute_streaming(
        self,
        client: paramiko.SSHClient,
        command: str,
        callback: Callable[[str], None],
        timeout: Optional[int] = None
    ) -> Tuple[int, str, str]:
        """
        Execute command with real-time output streaming via callback.

        Args:
            client: SSH client
            command: Command to execute
            callback: Function called with each line of output
            timeout: Command timeout

        Returns:
            (exit_code, full_stdout, full_stderr)
        """
        timeout = timeout or self._timeout

        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)

        full_output = []
        full_error = []

        # Read stdout in real-time
        while True:
            line = stdout.readline()
            if not line:
                break
            full_output.append(line)
            if callback:
                callback(line.rstrip())

        # Get exit code
        exit_code = stdout.channel.recv_exit_status()

        # Read any remaining stderr
        stderr_content = stderr.read().decode('utf-8', errors='replace')
        full_error.append(stderr_content)

        return exit_code, ''.join(full_output), ''.join(full_error)

    @contextmanager
    def sftp(self, client: paramiko.SSHClient, window_size: int = None, packet_size: int = None):
        """Context manager for SFTP operations with enhanced reliability."""
        sftp = client.open_sftp()
        try:
            # Set larger window/packet sizes for better transfer performance
            if window_size:
                sftp._set_window_size(window_size)
            if packet_size:
                sftp._set_packet_size(packet_size)
            yield sftp
        finally:
            try:
                sftp.close()
            except:
                pass  # Ignore close errors

    def check_and_enable_sftp(self, client: paramiko.SSHClient) -> Tuple[bool, str]:
        """
        Check if SFTP is enabled, and enable it if disabled.

        Returns:
            (success, message)
        """
        # Check if SFTP subsystem is already working
        try:
            sftp = client.open_sftp()
            sftp.close()
            return True, "SFTP已启用"
        except Exception as e:
            if "Channel closed" not in str(e) and "channel" not in str(e).lower():
                return False, f"SFTP错误: {e}"

        # SFTP is disabled, try to enable it
        try:
            # Check current config
            exit_code, stdout, stderr = self.execute_command(
                client, "grep -E '^#?Subsystem\\s+sftp' /etc/ssh/sshd_config"
            )

            if exit_code == 0 and stdout.strip():
                # SFTP line exists but is commented out
                line = stdout.strip()
                if line.startswith('#'):
                    # Uncomment the line
                    self.execute_command(
                        client,
                        "sed -i 's/^#Subsystem sftp/Subsystem sftp/' /etc/ssh/sshd_config"
                    )
                else:
                    # Already enabled but not working? Check if service needs restart
                    pass
            else:
                # No SFTP line, add it
                # Find the sftp-server path
                exit_code, stdout, stderr = self.execute_command(
                    client, "ls /usr/libexec/openssh/sftp-server /usr/lib/openssh/sftp-server /usr/lib64/ssh/sftp-server 2>/dev/null | head -1"
                )
                sftp_path = stdout.strip()
                if not sftp_path:
                    # Try to find it
                    exit_code, stdout, stderr = self.execute_command(
                        client, "find /usr -name 'sftp-server' 2>/dev/null | head -1"
                    )
                    sftp_path = stdout.strip()

                if not sftp_path:
                    return False, "找不到 sftp-server，无法启用 SFTP"

                # Add to config
                self.execute_command(
                    client,
                    f"echo 'Subsystem sftp {sftp_path}' >> /etc/ssh/sshd_config"
                )

            # Restart sshd
            exit_code, stdout, stderr = self.execute_command(
                client, "systemctl restart sshd 2>/dev/null || service sshd restart 2>/dev/null || /etc/init.d/sshd restart 2>/dev/null"
            )

            if exit_code != 0:
                return False, f"重启sshd失败: {stderr}"

            # Wait a moment for sshd to restart
            import time
            time.sleep(1)

            # Verify SFTP now works
            try:
                sftp = client.open_sftp()
                sftp.close()
                return True, "SFTP已启用并重启sshd"
            except:
                # Need to reconnect
                return True, "SFTP已启用，需要重新连接"

        except Exception as e:
            return False, f"启用SFTP失败: {e}"

    def transfer_file_sftp(
        self,
        client: paramiko.SSHClient,
        local_path: str,
        remote_path: str
    ) -> Tuple[bool, str]:
        """
        Transfer file using SFTP. Auto-enables SFTP if disabled.
        """
        import os

        local_size = os.path.getsize(local_path)

        # First try SFTP directly
        try:
            sftp = client.open_sftp()
            sftp.put(local_path, remote_path)
            sftp.close()

            # Verify
            sftp = client.open_sftp()
            remote_stat = sftp.stat(remote_path)
            sftp.close()

            if remote_stat.st_size == local_size:
                return True, "SFTP传输成功"
        except Exception as e:
            error_msg = str(e)
            if "Channel closed" in error_msg or "channel" in error_msg.lower():
                # SFTP disabled, try to enable it
                success, msg = self.check_and_enable_sftp(client)
                if not success:
                    return False, f"SFTP不可用: {msg}"

                # Try SFTP again after enabling
                try:
                    sftp = client.open_sftp()
                    sftp.put(local_path, remote_path)
                    sftp.close()

                    # Verify
                    sftp = client.open_sftp()
                    remote_stat = sftp.stat(remote_path)
                    sftp.close()

                    if remote_stat.st_size == local_size:
                        return True, "SFTP传输成功"
                except Exception as e2:
                    return False, f"SFTP传输失败: {e2}"
            else:
                return False, f"SFTP错误: {e}"

        return True, "SFTP传输成功"


class SSHExecutor:
    """High-level SSH operations."""

    def __init__(self, ssh_pool: SSHConnectionPool):
        self.pool = ssh_pool

    def check_path_exists(
        self,
        client: paramiko.SSHClient,
        path: str
    ) -> bool:
        """Check if path exists on remote server."""
        exit_code, _, _ = self.pool.execute_command(
            client, f"test -e {path}"
        )
        return exit_code == 0

    def check_file_executable(
        self,
        client: paramiko.SSHClient,
        path: str
    ) -> bool:
        """Check if file is executable."""
        exit_code, _, _ = self.pool.execute_command(
            client, f"test -x {path}"
        )
        return exit_code == 0

    def get_disk_space(
        self,
        client: paramiko.SSHClient,
        path: str
    ) -> Optional[int]:
        """Get available disk space in MB for path."""
        exit_code, stdout, _ = self.pool.execute_command(
            client, f"df -m {path} | tail -1 | awk '{{print $4}}'"
        )
        if exit_code == 0:
            try:
                return int(stdout.strip())
            except ValueError:
                pass
        return None

    def make_executable(
        self,
        client: paramiko.SSHClient,
        path: str
    ) -> bool:
        """Make file executable."""
        exit_code, _, _ = self.pool.execute_command(
            client, f"chmod +x {path}"
        )
        return exit_code == 0

    def create_directory(
        self,
        client: paramiko.SSHClient,
        path: str
    ) -> bool:
        """Create directory recursively."""
        exit_code, _, _ = self.pool.execute_command(
            client, f"mkdir -p {path}"
        )
        return exit_code == 0

    def transfer_file(
        self,
        client: paramiko.SSHClient,
        local_path: str,
        remote_path: str
    ) -> bool:
        """Transfer file via SFTP."""
        try:
            with self.pool.sftp(client) as sftp:
                sftp.put(local_path, remote_path)
            return True
        except Exception:
            return False

    def transfer_directory(
        self,
        client: paramiko.SSHClient,
        local_dir: str,
        remote_dir: str,
        progress_callback: Optional[Callable[[int, int], None]] = None
    ) -> bool:
        """Transfer directory recursively via SFTP."""
        import os

        try:
            with self.pool.sftp(client) as sftp:
                # Create remote directory
                try:
                    sftp.mkdir(remote_dir)
                except IOError:
                    pass  # Directory might exist

                # Count total files for progress
                total_files = sum(len(files) for _, _, files in os.walk(local_dir))
                transferred = 0

                for root, dirs, files in os.walk(local_dir):
                    # Create subdirectories
                    for dirname in dirs:
                        remote_subdir = os.path.join(
                            remote_dir,
                            os.path.relpath(os.path.join(root, dirname), local_dir)
                        ).replace('\\', '/')
                        try:
                            sftp.mkdir(remote_subdir)
                        except IOError:
                            pass

                    # Transfer files
                    for filename in files:
                        local_file = os.path.join(root, filename)
                        remote_file = os.path.join(
                            remote_dir,
                            os.path.relpath(local_file, local_dir)
                        ).replace('\\', '/')

                        sftp.put(local_file, remote_file)
                        transferred += 1

                        if progress_callback:
                            progress_callback(transferred, total_files)

            return True
        except Exception as e:
            print(f"Transfer error: {e}")
            return False
