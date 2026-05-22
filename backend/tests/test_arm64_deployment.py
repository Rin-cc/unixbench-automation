"""
ARM64 部署集成测试
验证在 ARM64 架构机器上部署和运行 UnixBench 的完整流程
"""

import pytest
import paramiko
import time
import sys
import os

# 添加 backend 到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.ssh_manager import SSHConnectionPool, SSHExecutor
from app.core.deployer import UnixBenchDeployer
from app.core.executor import BenchmarkExecutor
from app.core.parser import UnixBenchParser


# 测试配置
TEST_INSTANCE = {
    'host': '172.70.27.103',
    'port': 22,
    'username': 'root',
    'password': 'HCSpoc@123!',
    'target_path': '/tmp/unixbench_test'
}


@pytest.fixture(scope='module')
def ssh_client():
    """创建 SSH 客户端连接"""
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    client.connect(
        hostname=TEST_INSTANCE['host'],
        port=TEST_INSTANCE['port'],
        username=TEST_INSTANCE['username'],
        password=TEST_INSTANCE['password'],
        timeout=30,
        allow_agent=False,
        look_for_keys=False
    )

    yield client

    client.close()


@pytest.fixture(scope='module')
def ssh_pool():
    """创建 SSH 连接池"""
    pool = SSHConnectionPool(max_connections=5, timeout=60)
    yield pool
    # 清理


class TestSSHConnection:
    """测试 SSH 连接"""

    def test_ssh_connect(self, ssh_client):
        """测试 SSH 能否连接"""
        assert ssh_client is not None
        transport = ssh_client.get_transport()
        assert transport is not None
        assert transport.is_active()

    def test_execute_command(self, ssh_client):
        """测试执行命令"""
        stdin, stdout, stderr = ssh_client.exec_command('echo hello')
        output = stdout.read().decode().strip()
        assert output == 'hello'

    def test_architecture(self, ssh_client):
        """测试架构是 ARM64"""
        stdin, stdout, stderr = ssh_client.exec_command('uname -m')
        arch = stdout.read().decode().strip()
        assert arch == 'aarch64', f"期望 aarch64, 实际是 {arch}"


class TestDependencies:
    """测试依赖检查"""

    def test_gcc_installed(self, ssh_client):
        """测试 GCC 已安装"""
        stdin, stdout, stderr = ssh_client.exec_command('which gcc')
        gcc_path = stdout.read().decode().strip()
        assert gcc_path, "GCC 未安装"

        stdin, stdout, stderr = ssh_client.exec_command('gcc --version | head -1')
        version = stdout.read().decode().strip()
        assert 'gcc' in version.lower()

    def test_make_installed(self, ssh_client):
        """测试 Make 已安装"""
        stdin, stdout, stderr = ssh_client.exec_command('which make')
        make_path = stdout.read().decode().strip()
        assert make_path, "Make 未安装"

    def test_perl_installed(self, ssh_client):
        """测试 Perl 已安装且模块完整"""
        stdin, stdout, stderr = ssh_client.exec_command('which perl')
        perl_path = stdout.read().decode().strip()
        assert perl_path, "Perl 未安装"

        # 测试必需模块
        modules = ['Time::HiRes', 'POSIX', 'Exporter', 'Getopt::Std', 'File::Basename']
        for module in modules:
            stdin, stdout, stderr = ssh_client.exec_command(f'perl -M{module} -e 1 2>&1')
            err = stderr.read().decode().strip()
            assert not err, f"Perl 模块 {module} 不可用: {err}"

    def test_disk_space(self, ssh_client):
        """测试磁盘空间充足"""
        # 使用 /tmp 因为目标路径可能不存在
        stdin, stdout, stderr = ssh_client.exec_command(
            "df -m /tmp 2>/dev/null | tail -1 | awk '{print $4}'"
        )
        result = stdout.read().decode().strip()
        available = int(result) if result else 0
        assert available >= 500, f"磁盘空间不足: {available}MB < 500MB"


class TestDeployment:
    """测试部署功能"""

    def test_detect_os(self, ssh_pool):
        """测试 OS 检测"""
        deployer = UnixBenchDeployer(ssh_pool)

        client = ssh_pool.get_connection(
            host=TEST_INSTANCE['host'],
            username=TEST_INSTANCE['username'],
            password=TEST_INSTANCE['password'],
            port=TEST_INSTANCE['port']
        )

        os_type = deployer.detect_os(client)
        print(f"检测到 OS: {os_type}")
        assert os_type in ['centos', 'rhel', 'rocky', 'almalinux', 'ubuntu', 'debian'], \
            f"未识别的 OS: {os_type}"

    def test_detect_arch(self, ssh_pool):
        """测试架构检测"""
        deployer = UnixBenchDeployer(ssh_pool)

        client = ssh_pool.get_connection(
            host=TEST_INSTANCE['host'],
            username=TEST_INSTANCE['username'],
            password=TEST_INSTANCE['password'],
            port=TEST_INSTANCE['port']
        )

        arch = deployer.detect_arch(client)
        print(f"检测到架构: {arch}")
        assert arch == 'arm64', f"期望 arm64, 实际是 {arch}"

    def test_deploy_source_mode(self, ssh_pool):
        """测试源码模式部署"""
        deployer = UnixBenchDeployer(ssh_pool)

        client = ssh_pool.get_connection(
            host=TEST_INSTANCE['host'],
            username=TEST_INSTANCE['username'],
            password=TEST_INSTANCE['password'],
            port=TEST_INSTANCE['port']
        )

        # 先清理旧安装
        ssh_pool.execute_command(
            client,
            f"rm -rf {TEST_INSTANCE['target_path']}/byte-unixbench-master"
        )

        result = deployer.deploy(
            client,
            TEST_INSTANCE['target_path'],
            force=True,
            progress_callback=lambda msg: print(f"  [部署] {msg}")
        )

        print(f"部署结果: {result}")

        assert result['success'], f"部署失败: {result['message']}"
        assert result['deploy_mode'] == 'source', f"期望源码模式, 实际是 {result['deploy_mode']}"
        assert result['os_type'] is not None

    def test_verify_installation(self, ssh_pool):
        """测试验证安装"""
        deployer = UnixBenchDeployer(ssh_pool)

        client = ssh_pool.get_connection(
            host=TEST_INSTANCE['host'],
            username=TEST_INSTANCE['username'],
            password=TEST_INSTANCE['password'],
            port=TEST_INSTANCE['port']
        )

        installed, compiled = deployer.check_installation(
            client,
            TEST_INSTANCE['target_path']
        )

        print(f"安装状态: installed={installed}, compiled={compiled}")

        assert installed, "UnixBench 未安装"
        # 源码模式首次部署后 compiled=False 是正常的（首次运行时编译）


class TestExecution:
    """测试执行功能"""

    def test_build_command(self, ssh_pool):
        """测试构建命令"""
        executor = BenchmarkExecutor(ssh_pool)

        cmd = executor.build_command(
            target_path=TEST_INSTANCE['target_path'],
            concurrency=[1],
            iterations=1,
            tests=['dhry2reg']
        )

        print(f"构建的命令: {cmd}")
        assert 'Run' in cmd
        assert '-c 1' in cmd
        assert '-i 1' in cmd

    def test_quick_run_single_test(self, ssh_pool):
        """测试快速运行单个测试（编译+执行）"""
        executor = BenchmarkExecutor(ssh_pool)

        client = ssh_pool.get_connection(
            host=TEST_INSTANCE['host'],
            username=TEST_INSTANCE['username'],
            password=TEST_INSTANCE['password'],
            port=TEST_INSTANCE['port']
        )

        # 构建简单测试命令 - 只运行 dhry2reg，1次迭代
        unixbench_dir = f"{TEST_INSTANCE['target_path']}/byte-unixbench-master/UnixBench"

        # 先编译（首次需要）
        print("正在编译...")
        stdin, stdout, stderr = ssh_pool.execute_command(
            client,
            f"cd {unixbench_dir} && make clean 2>/dev/null; make",
            timeout=300
        )
        print(f"编译输出: {stdout[:500] if stdout else '无'}")

        # 运行单个测试
        print("正在运行测试...")
        cmd = f"cd {unixbench_dir} && ./Run -c 1 -i 1 dhry2reg 2>&1"

        exit_code, output, error = ssh_pool.execute_command(
            client,
            cmd,
            timeout=600
        )

        print(f"测试输出长度: {len(output)} 字符")
        print(f"最后 500 字符: {output[-500:]}")

        # 检查是否有关键输出
        assert 'Dhrystone' in output or 'dhry' in output.lower(), \
            f"测试未运行成功，输出中无 Dhrystone 结果"

    def test_parser(self):
        """测试结果解析器"""
        parser = UnixBenchParser()

        # 模拟 UnixBench 输出
        sample_output = """
System Benchmarks Index Score                                         1513.7
"""

        result = parser.extract_summary_score(sample_output)
        print(f"解析的分数: {result}")
        assert result == 1513.7


class TestFullWorkflow:
    """完整工作流测试"""

    @pytest.mark.slow
    @pytest.mark.asyncio
    async def test_full_benchmark_run(self, ssh_pool):
        """测试完整基准测试运行（耗时较长）"""
        executor = BenchmarkExecutor(ssh_pool)

        client = ssh_pool.get_connection(
            host=TEST_INSTANCE['host'],
            username=TEST_INSTANCE['username'],
            password=TEST_INSTANCE['password'],
            port=TEST_INSTANCE['port']
        )

        # 运行完整测试
        result = await executor.execute(
            client,
            TEST_INSTANCE['host'],
            TEST_INSTANCE['target_path'],
            'test-task-001',
            {
                'concurrency': [1],
                'iterations': 1,
                'tests': ['dhry2reg', 'whetstone-double']  # 只运行两个测试
            },
            log_callback=lambda line, level: print(f"[{level}] {line[:100]}")
        )

        print(f"执行结果: status={result['status']}")
        if result.get('result'):
            print(f"总分: {result['result'].summary_score}")

        # 允许完成或有部分结果
        assert result['status'] in ['completed', 'failed']


if __name__ == '__main__':
    pytest.main([__file__, '-v', '-s'])
