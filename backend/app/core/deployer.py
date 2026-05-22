"""UnixBench deployment module."""

import os
import tarfile
import tempfile
import shutil
from typing import Tuple, Optional, Dict, List
from pathlib import Path

from app.config import get_settings
from app.core.ssh_manager import SSHConnectionPool, SSHExecutor
from app.core.state_machine import InstanceStatus


class UnixBenchDeployer:
    """
    Automated UnixBench deployment to remote systems.

    Requirements:
    - gcc - C compiler
    - make - Build tool
    - perl - Runtime interpreter (with Time::HiRes, POSIX modules)

    The source code is transferred and compiled on first run.
    """

    # Required dependencies
    REQUIRED_DEPENDENCIES = ['gcc', 'make']

    # Check commands for each dependency
    CHECK_COMMANDS = {
        'gcc': 'which gcc && gcc --version',
        'make': 'which make',
    }

    # Architecture mapping
    ARCH_MAP = {
        'x86_64': 'x86_64',
        'amd64': 'x86_64',
        'aarch64': 'arm64',
        'arm64': 'arm64',
    }

    def __init__(self, ssh_pool: SSHConnectionPool):
        self.ssh = ssh_pool
        self.executor = SSHExecutor(ssh_pool)
        self.settings = get_settings()

    def detect_os(self, client) -> str:
        """Detect remote OS type."""
        exit_code, stdout, _ = self.ssh.execute_command(
            client, "cat /etc/os-release 2>/dev/null || cat /etc/redhat-release 2>/dev/null || cat /etc/debian_version 2>/dev/null"
        )

        if exit_code == 0:
            content = stdout.lower()
            if 'centos' in content:
                return 'centos'
            elif 'rhel' in content or 'red hat' in content:
                return 'rhel'
            elif 'rocky' in content:
                return 'rocky'
            elif 'almalinux' in content:
                return 'almalinux'
            elif 'openEuler' in content:
                return 'openeuler'
            elif 'ubuntu' in content:
                return 'ubuntu'
            elif 'debian' in content:
                return 'debian'

        # Fallback: check package manager
        exit_code, _, _ = self.ssh.execute_command(client, "which yum || which dnf")
        if exit_code == 0:
            return 'centos'

        exit_code, _, _ = self.ssh.execute_command(client, "which apt-get")
        if exit_code == 0:
            return 'debian'

        return 'unknown'

    def detect_arch(self, client) -> str:
        """Detect remote system architecture."""
        exit_code, stdout, _ = self.ssh.execute_command(client, "uname -m")
        if exit_code == 0:
            arch = stdout.strip()
            return self.ARCH_MAP.get(arch, arch)
        return 'unknown'

    def check_disk_space(self, client, path: str, required_mb: int = 500) -> Tuple[bool, int]:
        """Check if sufficient disk space is available."""
        check_path = path
        exit_code, _, _ = self.ssh.execute_command(client, f"test -d {path}")
        if exit_code != 0:
            check_path = "/tmp"

        exit_code, stdout, _ = self.ssh.execute_command(
            client, f"df -m {check_path} 2>/dev/null | tail -1 | awk '{{print $4}}'"
        )

        if exit_code == 0:
            try:
                available_mb = int(stdout.strip())
                return available_mb >= required_mb, available_mb
            except ValueError:
                pass

        return False, 0

    def check_dependencies(self, client) -> Tuple[bool, List[str]]:
        """
        Check if all required dependencies are installed.

        Returns:
            (all_installed, missing_list)
        """
        missing = []

        for dep in self.REQUIRED_DEPENDENCIES:
            check_cmd = self.CHECK_COMMANDS.get(dep, f'which {dep}')
            exit_code, _, _ = self.ssh.execute_command(client, check_cmd)
            if exit_code != 0:
                missing.append(dep)

        return len(missing) == 0, missing

    def check_system_perl(self, client) -> Tuple[bool, List[str]]:
        """
        Check if system Perl with required modules is available.

        Returns:
            (is_available, missing_modules)
        """
        required_modules = ['POSIX', 'Exporter', 'Getopt::Std', 'File::Basename', 'Time::HiRes']
        missing = []

        # First check if perl exists
        exit_code, _, _ = self.ssh.execute_command(client, "which perl")
        if exit_code != 0:
            return False, ['perl']

        # Check each required module
        for module in required_modules:
            exit_code, _, _ = self.ssh.execute_command(
                client, f"perl -M{module} -e 1 2>/dev/null"
            )
            if exit_code != 0:
                missing.append(module)

        return len(missing) == 0, missing

    def get_installed_version(self, client, target_path: str) -> Optional[str]:
        """Get installed UnixBench version."""
        run_path = f"{target_path}/byte-unixbench-master/UnixBench/Run"
        if not self.executor.check_path_exists(client, run_path):
            return None

        exit_code, stdout, _ = self.ssh.execute_command(
            client, f"grep -E '^my \\$VERSION' {run_path} 2>/dev/null | head -1"
        )

        if exit_code == 0 and stdout.strip():
            import re
            match = re.search(r'"([^"]+)"', stdout)
            if match:
                return match.group(1)

        return "unknown"

    def check_installation(self, client, target_path: str) -> Tuple[bool, bool]:
        """Check if UnixBench is installed and compiled."""
        run_path = f"{target_path}/byte-unixbench-master/UnixBench/Run"
        installed = self.executor.check_path_exists(client, run_path)

        if not installed:
            return False, False

        # Check for compiled binary
        binary_path = f"{target_path}/byte-unixbench-master/UnixBench/pgms/whetstone-double"
        exit_code, _, _ = self.ssh.execute_command(client, f"test -x {binary_path}")
        compiled = exit_code == 0

        return installed, compiled

    def create_source_archive(self) -> str:
        """Create tar.gz archive of UnixBench source."""
        source_path = self.settings.unixbench_source
        if not source_path.exists():
            raise FileNotFoundError(f"未找到 UnixBench 源码: {source_path}")

        temp_dir = tempfile.mkdtemp()
        archive_path = os.path.join(temp_dir, "unixbench-source.tar.gz")

        executables = {'Run', 'Run-c', 'multi.sh', 'tst.sh', 'gfx-x11', 'index.base'}

        def set_executable_permission(tarinfo):
            name = os.path.basename(tarinfo.name)
            if name in executables or name.endswith('.sh'):
                tarinfo.mode = 0o755
            elif tarinfo.isdir():
                tarinfo.mode = 0o755
            else:
                tarinfo.mode = 0o644
            return tarinfo

        with tarfile.open(archive_path, "w:gz") as tar:
            tar.add(source_path, arcname="byte-unixbench-master", filter=set_executable_permission)

        return archive_path

    def transfer_source(self, client, target_path: str) -> Tuple[bool, str]:
        """Create and transfer source archive to remote server."""
        try:
            archive_path = self.create_source_archive()
            archive_name = os.path.basename(archive_path)
            remote_archive = f"{target_path}/{archive_name}"

            if not self.executor.create_directory(client, target_path):
                return False, "创建目标目录失败"

            transport = client.get_transport()
            if not transport or not transport.is_active():
                return False, "SSH 连接已断开，请重新检查实例"

            success, msg = self.ssh.transfer_file_sftp(client, archive_path, remote_archive)
            if not success:
                return False, msg

            exit_code, stdout, stderr = self.ssh.execute_command(
                client, f"cd {target_path} && tar -xzf {archive_name} && rm {archive_name}",
                timeout=120
            )

            if exit_code != 0:
                return False, f"解压归档失败: {stderr[:500]}"

            temp_dir = os.path.dirname(archive_path)
            shutil.rmtree(temp_dir, ignore_errors=True)

            return True, "源码传输成功"

        except Exception as e:
            return False, f"传输失败: {type(e).__name__}: {str(e)}"

    def deploy(
        self,
        client,
        target_path: str,
        force: bool = False,
        progress_callback=None
    ) -> Dict:
        """
        Deploy UnixBench to remote system.

        Requirements:
        - gcc and make must be installed
        - perl with Time::HiRes module must be installed
        """
        result = {
            'success': False,
            'status': InstanceStatus.NOT_INSTALLED,
            'os_type': None,
            'version': None,
            'arch': None,
            'deploy_mode': 'source',
            'message': ''
        }

        try:
            # Step 1: Detect OS and architecture
            os_type = self.detect_os(client)
            arch = self.detect_arch(client)
            result['os_type'] = os_type
            result['arch'] = arch

            if os_type == 'unknown':
                result['message'] = "无法识别操作系统类型"
                return result

            if progress_callback:
                progress_callback(f"检测到: {os_type} ({arch})")

            # Step 2: Check disk space
            has_space, available_mb = self.check_disk_space(
                client, target_path, self.settings.required_disk_space_mb
            )

            if not has_space:
                result['message'] = f"磁盘空间不足: 可用 {available_mb}MB, 需要 {self.settings.required_disk_space_mb}MB"
                return result

            # Step 3: Check existing installation
            installed, compiled = self.check_installation(client, target_path)

            if installed and compiled and not force:
                version = self.get_installed_version(client, target_path)
                result['success'] = True
                result['status'] = InstanceStatus.INSTALLED
                result['version'] = version
                result['message'] = f"UnixBench 已安装 (版本 {version})"
                return result

            # Step 4: Check required dependencies (gcc, make)
            has_deps, missing_deps = self.check_dependencies(client)
            if not has_deps:
                result['message'] = f"缺少编译工具 ({', '.join(missing_deps)})，请先安装: yum install gcc make 或 apt-get install gcc make"
                result['status'] = InstanceStatus.INSTALL_FAILED
                return result

            # Step 5: Check system Perl
            has_perl, missing_perl_modules = self.check_system_perl(client)
            if not has_perl:
                if 'perl' in missing_perl_modules:
                    result['message'] = "目标机器未安装 Perl，请先安装: yum install perl-core 或 apt-get install perl"
                else:
                    result['message'] = f"Perl 核心模块缺失: {', '.join(missing_perl_modules)}，请安装: yum install perl-core 或 apt-get install perl"
                result['status'] = InstanceStatus.INSTALL_FAILED
                return result

            # Step 6: Transfer source code
            if progress_callback:
                progress_callback("正在传输 UnixBench 源码...")

            # Remove old installation if exists
            if installed:
                self.ssh.execute_command(client, f"rm -rf {target_path}/byte-unixbench-master")

            success, msg = self.transfer_source(client, target_path)
            if not success:
                result['message'] = msg
                result['status'] = InstanceStatus.INSTALL_FAILED
                return result

            # Make Run executable
            unixbench_dir = f"{target_path}/byte-unixbench-master/UnixBench"
            self.ssh.execute_command(client, f"chmod +x {unixbench_dir}/Run")

            if progress_callback:
                progress_callback("源码部署完成，首次运行时将自动编译")

            # Step 7: Verify installation
            installed, _ = self.check_installation(client, target_path)
            if not installed:
                result['message'] = "安装验证失败"
                result['status'] = InstanceStatus.INSTALL_FAILED
                return result

            version = self.get_installed_version(client, target_path)

            result['success'] = True
            result['status'] = InstanceStatus.INSTALLED
            result['version'] = version
            result['message'] = f"UnixBench {version} 部署成功"

        except Exception as e:
            result['message'] = f"部署错误: {str(e)}"
            result['status'] = InstanceStatus.INSTALL_FAILED

        return result
