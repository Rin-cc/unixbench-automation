"""
源码模式全面测试
测试 x86_64 和 ARM64 两台机器的完整流程
"""

import pytest
import paramiko
import sys
import os
import asyncio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.ssh_manager import SSHConnectionPool
from app.core.deployer import UnixBenchDeployer
from app.core.executor import BenchmarkExecutor
from app.core.parser import UnixBenchParser
from app.core.state_machine import InstanceStatus


# 测试机器配置
TEST_MACHINES = [
    {
        'name': 'x86_64',
        'host': '172.70.26.200',
        'port': 22,
        'username': 'root',
        'password': 'HCSpoc@123!',
        'target_path': '/tmp/unixbench_test'
    },
    {
        'name': 'ARM64',
        'host': '172.70.27.103',
        'port': 22,
        'username': 'root',
        'password': 'HCSpoc@123!',
        'target_path': '/tmp/unixbench_test'
    }
]


class TestSourceModeFull:
    """源码模式完整测试"""

    @pytest.fixture(scope='class')
    def ssh_pool(self):
        pool = SSHConnectionPool(max_connections=10, timeout=60)
        yield pool

    @pytest.mark.parametrize('machine', TEST_MACHINES, ids=[m['name'] for m in TEST_MACHINES])
    def test_01_ssh_connection(self, ssh_pool, machine):
        """测试 SSH 连接"""
        client = ssh_pool.get_connection(
            host=machine['host'],
            username=machine['username'],
            password=machine['password'],
            port=machine['port']
        )

        assert client is not None
        transport = client.get_transport()
        assert transport is not None and transport.is_active()

        # 执行简单命令
        exit_code, stdout, stderr = ssh_pool.execute_command(client, 'echo hello')
        assert exit_code == 0
        assert 'hello' in stdout

    @pytest.mark.parametrize('machine', TEST_MACHINES, ids=[m['name'] for m in TEST_MACHINES])
    def test_02_environment_check(self, ssh_pool, machine):
        """测试环境检查"""
        client = ssh_pool.get_connection(
            host=machine['host'],
            username=machine['username'],
            password=machine['password'],
            port=machine['port']
        )

        deployer = UnixBenchDeployer(ssh_pool)

        # 检查 gcc
        has_deps, missing = deployer.check_dependencies(client)
        assert has_deps, f"缺少依赖: {missing}"

        # 检查 perl
        has_perl, missing_perl = deployer.check_system_perl(client)
        assert has_perl, f"Perl 缺失: {missing_perl}"

        # 检查架构
        arch = deployer.detect_arch(client)
        print(f"{machine['name']} 架构: {arch}")

        # 检查 OS
        os_type = deployer.detect_os(client)
        print(f"{machine['name']} OS: {os_type}")

    @pytest.mark.parametrize('machine', TEST_MACHINES, ids=[m['name'] for m in TEST_MACHINES])
    def test_03_deploy(self, ssh_pool, machine):
        """测试部署"""
        client = ssh_pool.get_connection(
            host=machine['host'],
            username=machine['username'],
            password=machine['password'],
            port=machine['port']
        )

        deployer = UnixBenchDeployer(ssh_pool)

        # 清理旧安装
        ssh_pool.execute_command(client, f"rm -rf {machine['target_path']}/byte-unixbench-master")

        # 部署
        logs = []
        result = deployer.deploy(
            client,
            machine['target_path'],
            force=True,
            progress_callback=lambda msg: logs.append(msg)
        )

        print(f"部署日志: {logs}")
        print(f"部署结果: {result}")

        assert result['success'], f"部署失败: {result['message']}"
        assert result['status'] == InstanceStatus.INSTALLED
        assert result['deploy_mode'] == 'source'

    @pytest.mark.parametrize('machine', TEST_MACHINES, ids=[m['name'] for m in TEST_MACHINES])
    def test_04_verify_installation(self, ssh_pool, machine):
        """验证安装文件"""
        client = ssh_pool.get_connection(
            host=machine['host'],
            username=machine['username'],
            password=machine['password'],
            port=machine['port']
        )

        unixbench_dir = f"{machine['target_path']}/byte-unixbench-master/UnixBench"

        # 检查 Run 脚本
        exit_code, _, _ = ssh_pool.execute_command(client, f"test -x {unixbench_dir}/Run")
        assert exit_code == 0, "Run 脚本不存在或不可执行"

        # 检查源码目录
        exit_code, _, _ = ssh_pool.execute_command(client, f"test -d {unixbench_dir}/src")
        assert exit_code == 0, "src 目录不存在"

        # 检查 pgms 目录
        exit_code, _, _ = ssh_pool.execute_command(client, f"test -d {unixbench_dir}/pgms")
        assert exit_code == 0, "pgms 目录不存在"

    @pytest.mark.parametrize('machine', TEST_MACHINES, ids=[m['name'] for m in TEST_MACHINES])
    def test_05_run_single_test(self, ssh_pool, machine):
        """运行单个测试"""
        client = ssh_pool.get_connection(
            host=machine['host'],
            username=machine['username'],
            password=machine['password'],
            port=machine['port']
        )

        unixbench_dir = f"{machine['target_path']}/byte-unixbench-master/UnixBench"

        # 运行 dhry2reg 单个测试
        cmd = f"cd {unixbench_dir} && ./Run -c 1 -i 1 dhry2reg 2>&1"

        exit_code, stdout, stderr = ssh_pool.execute_command(client, cmd, timeout=300)

        print(f"测试输出 (最后 500 字符):")
        print(stdout[-500:])

        assert exit_code == 0, f"测试执行失败: {stderr}"
        assert 'Dhrystone' in stdout, "缺少 Dhrystone 结果"
        assert 'Index' in stdout, "缺少 Index 分数"

    @pytest.mark.parametrize('machine', TEST_MACHINES, ids=[m['name'] for m in TEST_MACHINES])
    def test_06_parse_results(self, ssh_pool, machine):
        """测试结果解析"""
        client = ssh_pool.get_connection(
            host=machine['host'],
            username=machine['username'],
            password=machine['password'],
            port=machine['port']
        )

        # 获取最新结果文件
        unixbench_dir = f"{machine['target_path']}/byte-unixbench-master/UnixBench"
        exit_code, stdout, _ = ssh_pool.execute_command(
            client, f"ls -t {unixbench_dir}/result-*.log 2>/dev/null | head -1"
        )

        if exit_code != 0 or not stdout.strip():
            pytest.skip("没有找到结果文件")

        log_file = stdout.strip()

        # 读取结果
        exit_code, stdout, _ = ssh_pool.execute_command(client, f"cat {log_file}")
        content = stdout

        # 解析
        parser = UnixBenchParser()
        result = parser.parse_log_file(content)

        print(f"解析结果:")
        print(f"  并发级别数: {len(result.concurrency_results)}")

        for cr in result.concurrency_results:
            print(f"  并发 {cr.concurrency}: 分数 {cr.summary_score}, 测试数 {len(cr.tests)}")

        assert len(result.concurrency_results) > 0, "没有解析到并发结果"
        assert result.summary_score > 0, "总分应该大于 0"

    @pytest.mark.asyncio
    @pytest.mark.parametrize('machine', TEST_MACHINES, ids=[m['name'] for m in TEST_MACHINES])
    async def test_07_full_execution(self, ssh_pool, machine):
        """完整执行测试"""
        client = ssh_pool.get_connection(
            host=machine['host'],
            username=machine['username'],
            password=machine['password'],
            port=machine['port']
        )

        executor = BenchmarkExecutor(ssh_pool)

        task_id = f"test-{machine['name']}-full"

        logs = []
        def log_callback(line, level):
            logs.append((level, line[:80]))

        result = await executor.execute(
            client,
            machine['host'],
            machine['target_path'],
            task_id,
            {
                'concurrency': [1, 2],
                'iterations': 1,
                'tests': ['dhry2reg', 'whetstone-double', 'pipe', 'syscall']
            },
            log_callback=log_callback
        )

        print(f"执行结果: status={result['status']}")

        if result.get('result'):
            print(f"总分: {result['result'].summary_score}")
            for cr in result['result'].concurrency_results:
                print(f"  并发 {cr.concurrency}: {cr.summary_score}")

        assert result['status'] == 'completed', f"执行失败: {result.get('error_message')}"
        assert result['result'] is not None, "没有结果"
        assert result['result'].summary_score > 0, "总分应该大于 0"


if __name__ == '__main__':
    pytest.main([__file__, '-v', '-s'])
