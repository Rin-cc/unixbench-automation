"""UnixBench result parser."""

import re
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from enum import Enum
from datetime import datetime


class TestCategory(str, Enum):
    """Test category enumeration."""
    COMPUTING = "computing"
    IO_THROUGHPUT = "io_throughput"
    SYSTEM_SCHEDULING = "system_scheduling"
    GRAPHICS = "graphics"
    OTHER = "other"


# 指标说明 - 用于前端展示
TEST_DESCRIPTIONS = {
    "dhrystone": {
        "name": "Dhrystone 2",
        "description": "整数运算性能测试，测量处理器的整数处理能力",
        "unit": "lps (每秒循环次数)",
        "category": "computing"
    },
    "whetstone": {
        "name": "Whetstone",
        "description": "浮点运算性能测试，测量处理器的浮点计算能力",
        "unit": "MWIPS (每秒百万指令)",
        "category": "computing"
    },
    "execl": {
        "name": "Execl Throughput",
        "description": "进程创建性能测试，测量系统创建新进程的能力",
        "unit": "lps",
        "category": "system_scheduling"
    },
    "file_copy_1024": {
        "name": "File Copy 1024",
        "description": "文件拷贝性能（1024字节缓冲区），测量中等块IO吞吐量",
        "unit": "KBps",
        "category": "io_throughput"
    },
    "file_copy_256": {
        "name": "File Copy 256",
        "description": "文件拷贝性能（256字节缓冲区），测量小块IO吞吐量",
        "unit": "KBps",
        "category": "io_throughput"
    },
    "file_copy_4096": {
        "name": "File Copy 4096",
        "description": "文件拷贝性能（4096字节缓冲区），测量大块IO吞吐量",
        "unit": "KBps",
        "category": "io_throughput"
    },
    "pipe": {
        "name": "Pipe Throughput",
        "description": "管道吞吐量测试，测量进程间通信效率",
        "unit": "lps",
        "category": "system_scheduling"
    },
    "context_switch": {
        "name": "Context Switching",
        "description": "上下文切换测试，测量进程切换的开销",
        "unit": "lps",
        "category": "system_scheduling"
    },
    "process_creation": {
        "name": "Process Creation",
        "description": "进程创建测试，测量系统派生新进程的能力",
        "unit": "lps",
        "category": "system_scheduling"
    },
    "syscall": {
        "name": "System Call",
        "description": "系统调用开销测试，测量系统调用的效率",
        "unit": "lps",
        "category": "system_scheduling"
    }
}


# Test categorization mapping
TEST_CATEGORIES = {
    # Computing tests
    "dhry2reg": TestCategory.COMPUTING,
    "whetstone-double": TestCategory.COMPUTING,
    "dhrystone": TestCategory.COMPUTING,
    "whetstone": TestCategory.COMPUTING,

    # IO throughput tests
    "fstime": TestCategory.IO_THROUGHPUT,
    "fsbuffer": TestCategory.IO_THROUGHPUT,
    "fsdisk": TestCategory.IO_THROUGHPUT,
    "fstime-w": TestCategory.IO_THROUGHPUT,
    "fstime-r": TestCategory.IO_THROUGHPUT,
    "fsbuffer-w": TestCategory.IO_THROUGHPUT,
    "fsbuffer-r": TestCategory.IO_THROUGHPUT,
    "fsdisk-w": TestCategory.IO_THROUGHPUT,
    "fsdisk-r": TestCategory.IO_THROUGHPUT,
    "file copy 1024 bufsize 2000 maxblocks": TestCategory.IO_THROUGHPUT,
    "file copy 256 bufsize 500 maxblocks": TestCategory.IO_THROUGHPUT,
    "file copy 4096 bufsize 8000 maxblocks": TestCategory.IO_THROUGHPUT,

    # System scheduling tests
    "pipe": TestCategory.SYSTEM_SCHEDULING,
    "context1": TestCategory.SYSTEM_SCHEDULING,
    "spawn": TestCategory.SYSTEM_SCHEDULING,
    "execl": TestCategory.SYSTEM_SCHEDULING,
    "syscall": TestCategory.SYSTEM_SCHEDULING,
    "shell1": TestCategory.SYSTEM_SCHEDULING,
    "shell8": TestCategory.SYSTEM_SCHEDULING,
    "shell16": TestCategory.SYSTEM_SCHEDULING,
    "pipe-based context switching": TestCategory.SYSTEM_SCHEDULING,
    "process creation": TestCategory.SYSTEM_SCHEDULING,
    "execl Throughput": TestCategory.SYSTEM_SCHEDULING,
    "pipe throughput": TestCategory.SYSTEM_SCHEDULING,
    "system call overhead": TestCategory.SYSTEM_SCHEDULING,
    "shell scripts (1 concurrent)": TestCategory.SYSTEM_SCHEDULING,
    "shell scripts (8 concurrent)": TestCategory.SYSTEM_SCHEDULING,
    "shell scripts (16 concurrent)": TestCategory.SYSTEM_SCHEDULING,
}


@dataclass
class TestResult:
    """Single test result with full details."""
    name: str
    display_name: str
    score: float  # Raw result value
    unit: str
    time: float = 0  # Test duration in seconds
    iterations: int = 0  # Number of samples
    index: Optional[float] = None  # Index score (normalized)
    baseline: Optional[float] = None  # Baseline value
    category: TestCategory = TestCategory.OTHER
    description: str = ""  # 指标说明
    raw_line: str = ""  # Original log line for display


@dataclass
class ConcurrencyResult:
    """Results for a single concurrency level."""
    concurrency: int
    summary_score: float = 0.0
    tests: Dict[str, TestResult] = None
    benchmark_start: str = ""
    benchmark_end: str = ""

    def __post_init__(self):
        if self.tests is None:
            self.tests = {}


@dataclass
class BenchmarkResult:
    """Complete benchmark result with multiple concurrency levels."""
    system_info: Dict[str, Any] = None
    concurrency_results: List[ConcurrencyResult] = None
    timestamp: str = None

    def __post_init__(self):
        if self.system_info is None:
            self.system_info = {}
        if self.concurrency_results is None:
            self.concurrency_results = []
        if self.timestamp is None:
            self.timestamp = datetime.utcnow().isoformat()

    @property
    def summary_score(self) -> float:
        """Return the highest summary score (multi-core)."""
        if not self.concurrency_results:
            return 0.0
        return max(r.summary_score for r in self.concurrency_results)

    @property
    def dimensions(self) -> Dict[str, Dict[str, float]]:
        """Categorize results from all concurrency levels."""
        result = {}
        for cr in self.concurrency_results:
            for test_name, test in cr.tests.items():
                cat = test.category.value if hasattr(test.category, 'value') else test.category
                if cat not in result:
                    result[cat] = {}
                if test_name not in result[cat]:
                    result[cat][test_name] = {}
                result[cat][test_name][f"{cr.concurrency}c"] = test.index or test.score
        return result


class UnixBenchParser:
    """
    Parser for UnixBench output files.

    Supports:
    - Text report (.log files)
    - HTML report
    - CSV output
    """

    # Regex patterns
    INDEX_SCORE_PATTERN = re.compile(
        r'System Benchmarks Index Score\s+(\d+\.?\d*)',
        re.MULTILINE
    )

    # Pattern for test results in text format
    # Example: Dhrystone 2 using register variables  33526940.9 lps   (10.0 s, 10 samples)
    TEST_RESULT_PATTERN = re.compile(
        r'^\s*(.+?)\s{2,}(\d+\.?\d*)\s+(\w+)\s+\((\d+\.?\d*)\s*s,\s*(\d+)\s*samples?\)',
        re.MULTILINE
    )

    # Pattern for index table
    # Example: Dhrystone 2 using register variables  116700.0  33526940.9   2873.6
    INDEX_TABLE_PATTERN = re.compile(
        r'^\s*(.+?)\s{2,}(\d+\.?\d*|-+)\s+(\d+\.?\d*)\s+(\d+\.?\d*)',
        re.MULTILINE
    )

    # System info patterns
    SYSTEM_INFO_PATTERNS = {
        'hostname': re.compile(r'run on\s+(\S+)', re.IGNORECASE),
        'cpus': re.compile(r'Number of CPUs:\s*(\d+)', re.IGNORECASE),
        'os': re.compile(r'OS:\s+(.+)', re.IGNORECASE),
        'machine': re.compile(r'Machine:\s+(\S+)', re.IGNORECASE),
    }

    # Test name normalization map
    TEST_NAME_MAP = {
        "dhry2reg": "dhrystone",
        "dhrystone 2 using register variables": "dhrystone",
        "whetstone-double": "whetstone",
        "double-precision whetstone": "whetstone",
        "context1": "context_switch",
        "pipe-based context switching": "context_switch",
        "fsdisk": "file_copy_4096",
        "file copy 4096 bufsize 8000 maxblocks": "file_copy_4096",
        "fsbuffer": "file_copy_256",
        "file copy 256 bufsize 500 maxblocks": "file_copy_256",
        "fstime": "file_copy_1024",
        "file copy 1024 bufsize 2000 maxblocks": "file_copy_1024",
        "spawn": "process_creation",
        "process creation": "process_creation",
        "execl": "execl",
        "execl throughput": "execl",
        "shell1": "shell_scripts_1",
        "shell scripts (1 concurrent)": "shell_scripts_1",
        "shell8": "shell_scripts_8",
        "shell scripts (8 concurrent)": "shell_scripts_8",
        "shell16": "shell_scripts_16",
        "shell scripts (16 concurrent)": "shell_scripts_16",
        "syscall": "syscall",
        "system call overhead": "syscall",
        "pipe": "pipe",
        "pipe throughput": "pipe",
    }

    def parse_log_file(self, content: str) -> BenchmarkResult:
        """Parse UnixBench log file content with multiple concurrency levels."""
        result = BenchmarkResult()

        # Extract system info
        result.system_info = self.extract_system_info(content)

        # Parse each benchmark run (different concurrency levels)
        result.concurrency_results = self._parse_all_runs(content)

        return result

    def _parse_all_runs(self, content: str) -> List[ConcurrencyResult]:
        """Parse all benchmark runs from the log."""
        results = []

        # Find all benchmark run sections
        # Pattern: "Benchmark Run: Tue Mar 24 2026 09:27:38 - 09:33:32"
        run_pattern = re.compile(
            r'Benchmark Run:\s*(.+?)\s*-\s*(.+?)\n'
            r'(\d+)\s+CPU.*?running\s+(\d+)\s+parallel\s+cop',
            re.IGNORECASE
        )

        runs = list(run_pattern.finditer(content))

        for i, match in enumerate(runs):
            start_time = match.group(1).strip()
            end_time = match.group(2).strip()
            cpu_count = int(match.group(3))
            concurrency = int(match.group(4))

            # Extract the content for this run
            start_pos = match.end()
            if i + 1 < len(runs):
                end_pos = runs[i + 1].start()
            else:
                end_pos = len(content)

            run_content = content[start_pos:end_pos]

            # Parse this run
            run_result = self._parse_single_run(run_content, concurrency)
            run_result.benchmark_start = start_time
            run_result.benchmark_end = end_time

            results.append(run_result)

        return results

    def _parse_single_run(self, content: str, concurrency: int) -> ConcurrencyResult:
        """Parse a single benchmark run."""
        result = ConcurrencyResult(concurrency=concurrency)

        # Extract summary score - handle both formats:
        # "System Benchmarks Index Score (Partial Only)                         1187.6"
        # "System Benchmarks Index Score                                         1513.7"
        match = re.search(r'System Benchmarks Index Score[^0-9]*(\d+\.?\d*)', content)
        if match:
            result.summary_score = float(match.group(1))

        # Parse test results from index table
        result.tests = self.parse_test_results(content)

        return result

    def extract_summary_score(self, content: str) -> Optional[float]:
        """Extract the System Benchmarks Index Score."""
        match = self.INDEX_SCORE_PATTERN.search(content)
        if match:
            return float(match.group(1))
        return None

    def extract_concurrency(self, content: str) -> int:
        """Extract concurrency level from content."""
        # Look for patterns like "running 1 parallel copy" or "running 4 parallel copies"
        match = re.search(r'running\s+(\d+)\s+parallel\s+cop', content, re.IGNORECASE)
        if match:
            return int(match.group(1))
        return 1

    def extract_system_info(self, content: str) -> Dict[str, Any]:
        """Extract system information from content."""
        import re as re2
        info = {}

        for key, pattern in self.SYSTEM_INFO_PATTERNS.items():
            match = pattern.search(content)
            if match:
                info[key] = match.group(1).strip()

        # Simplify OS display
        if 'os' in info:
            os_raw = info['os']
            # Extract just the OS name and version
            # "GNU/Linux -- 3.10.0-957.el7.x86_64 -- #1 SMP..." -> "CentOS 7 (3.10.0-957)"
            if 'el7' in os_raw:
                # Extract kernel version for RHEL/CentOS 7
                ver_match = re2.search(r'(\d+\.\d+\.\d+-\d+\.el\d+)', os_raw)
                if ver_match:
                    info['os'] = f"CentOS 7 ({ver_match.group(1)})"
                else:
                    info['os'] = "CentOS 7"
            elif 'el8' in os_raw:
                ver_match = re2.search(r'(\d+\.\d+\.\d+-\d+\.el\d+)', os_raw)
                if ver_match:
                    info['os'] = f"RHEL/CentOS 8 ({ver_match.group(1)})"
                else:
                    info['os'] = "RHEL/CentOS 8"
            elif 'ubuntu' in os_raw.lower() or 'debian' in os_raw.lower():
                info['os'] = "Ubuntu/Debian Linux"
            else:
                # Just show "Linux" for other cases
                info['os'] = "Linux"

        return info

    def parse_test_results(self, content: str) -> Dict[str, TestResult]:
        """Parse individual test results."""
        tests = {}

        # Find the index table section
        # Look for lines with BASELINE, RESULT, INDEX header
        lines = content.split('\n')
        in_index_section = False

        for i, line in enumerate(lines):
            # Detect start of index table
            if 'BASELINE' in line and 'RESULT' in line and 'INDEX' in line:
                in_index_section = True
                continue

            if in_index_section:
                # Check for end of table (empty line or next section)
                if not line.strip() or '----' in line:
                    continue

                # Try to parse as index table row
                match = self.INDEX_TABLE_PATTERN.match(line)
                if match:
                    test_name = match.group(1).strip()
                    baseline_str = match.group(2)
                    result_str = match.group(3)
                    index_str = match.group(4)

                    # Skip if not a valid test (e.g., separator lines)
                    if baseline_str == '-':
                        continue

                    try:
                        normalized_name = self._normalize_test_name(test_name)
                        # Get description info
                        desc = TEST_DESCRIPTIONS.get(normalized_name, {})
                        tests[normalized_name] = TestResult(
                            name=normalized_name,
                            display_name=test_name,
                            score=float(result_str),
                            unit=desc.get('unit', ''),
                            index=float(index_str),
                            baseline=float(baseline_str) if baseline_str != '-' else None,
                            category=self._get_category(test_name),
                            description=desc.get('description', '')
                        )
                    except ValueError:
                        continue

                # Check for summary score line (end of table)
                if 'System Benchmarks Index Score' in line:
                    break

        return tests

    def _normalize_test_name(self, name: str) -> str:
        """Convert test names to snake_case for JSON keys."""
        name_lower = name.lower().strip()

        # Check direct mapping
        for key, value in self.TEST_NAME_MAP.items():
            if key.lower() in name_lower or name_lower in key.lower():
                return value

        # Fallback: convert to snake_case
        result = re.sub(r'[^a-zA-Z0-9]+', '_', name_lower)
        result = result.strip('_')
        return result

    def _get_category(self, test_name: str) -> TestCategory:
        """Get category for a test name."""
        name_lower = test_name.lower().strip()

        for key, category in TEST_CATEGORIES.items():
            if key.lower() in name_lower or name_lower in key.lower():
                return category

        return TestCategory.OTHER

    def categorize_results(self, tests: Dict[str, TestResult]) -> Dict[str, Dict[str, float]]:
        """
        Categorize test results into dimensions.

        Returns:
            {
                "computing": {"dhrystone": 9240.8, "whetstone": 800.4},
                "io_throughput": {"file_copy_4096": 3764.3, ...},
                "system_scheduling": {"pipe": 1079.3, "context_switch": 425.1, ...}
            }
        """
        dimensions = {
            TestCategory.COMPUTING.value: {},
            TestCategory.IO_THROUGHPUT.value: {},
            TestCategory.SYSTEM_SCHEDULING.value: {},
        }

        for test_name, result in tests.items():
            if result.category in dimensions:
                dimensions[result.category.value][test_name] = result.index or result.score

        # Remove empty dimensions
        return {k: v for k, v in dimensions.items() if v}

    def to_output_json(
        self,
        result: BenchmarkResult,
        instance_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Generate final JSON output with multi-concurrency results.
        """
        # Build concurrency results for output
        concurrency_data = []
        for cr in result.concurrency_results:
            tests_data = {}
            for name, test in cr.tests.items():
                tests_data[name] = {
                    "display_name": test.display_name,
                    "score": test.score,
                    "index": test.index,
                    "baseline": test.baseline,  # Add baseline for calculation display
                    "unit": test.unit,
                    "description": test.description,
                    "category": test.category.value if hasattr(test.category, 'value') else test.category
                }

            concurrency_data.append({
                "concurrency": cr.concurrency,
                "summary_score": cr.summary_score,
                "tests": tests_data,
                "benchmark_start": cr.benchmark_start,
                "benchmark_end": cr.benchmark_end
            })

        return {
            "instance_info": instance_info,
            "last_test_result": {
                "summary": result.summary_score,
                "system_info": result.system_info,
                "concurrency_results": concurrency_data,
                "dimensions": result.dimensions,
                "timestamp": result.timestamp
            }
        }

    def parse_progress(self, content: str) -> Dict[str, Any]:
        """
        Parse log content to determine execution progress.

        Returns:
            {
                'current_test': str,
                'tests_completed': int,
                'tests_total': int,
                'elapsed_time': float
            }
        """
        progress = {
            'current_test': None,
            'tests_completed': 0,
            'tests_total': 0,
            'elapsed_time': 0
        }

        # Known tests in default order
        known_tests = [
            'dhry2reg', 'whetstone-double', 'syscall', 'pipe', 'context1',
            'spawn', 'execl', 'fstime', 'fsbuffer', 'fsdisk', 'shell1', 'shell8'
        ]
        progress['tests_total'] = len(known_tests)

        # Find completed tests
        completed = 0
        current_test = None

        for i, test in enumerate(known_tests):
            # Check if test output exists in log
            test_pattern = re.compile(
                rf'{test}|{test.replace("-", " ")}',
                re.IGNORECASE
            )
            if test_pattern.search(content):
                # Check if test completed (has score)
                score_pattern = re.compile(
                    rf'{test_pattern.pattern}\s+\d+\.?\d*\s+\w+',
                    re.IGNORECASE
                )
                if score_pattern.search(content):
                    completed = i + 1
                else:
                    current_test = test
                    break

        progress['tests_completed'] = completed
        progress['current_test'] = current_test

        return progress
