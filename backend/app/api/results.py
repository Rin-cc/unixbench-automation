"""Results API endpoints."""

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional
import json
from datetime import datetime

from app.models.database import get_session
from app.models.instance import Instance
from app.models.task import Task, Result, TaskStatus
from app.schemas.result import (
    ResultResponse,
    InstanceResultResponse,
    RawLogResponse
)
from app.core.state_machine import InstanceStatus


router = APIRouter(prefix="/results")


# IMPORTANT: Static routes must come BEFORE dynamic routes (with path parameters)
# Otherwise /results/{task_id} will match everything including /results/instance/xxx/tasks


@router.get("/instance/{eip}/tasks")
async def get_instance_completed_tasks(
    eip: str,
    session: AsyncSession = Depends(get_session)
):
    """Get all completed tasks for an instance."""
    # Get instance
    result = await session.execute(
        select(Instance).where(Instance.eip == eip)
    )
    instance = result.scalar_one_or_none()

    if not instance:
        raise HTTPException(status_code=404, detail="Instance not found")

    # Get all completed tasks
    tasks_result = await session.execute(
        select(Task)
        .where(Task.instance_eip == eip)
        .where(Task.status == TaskStatus.COMPLETED)
        .order_by(Task.completed_at.desc())
    )
    tasks = tasks_result.scalars().all()

    # Build task list with summary info
    task_list = []
    for task in tasks:
        # Get result for this task
        result_data = await session.execute(
            select(Result).where(Result.task_id == task.task_id)
        )
        test_result = result_data.scalar_one_or_none()

        task_info = {
            "task_id": task.task_id,
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            "duration_seconds": (task.completed_at - task.started_at).total_seconds() if task.completed_at and task.started_at else None,
            "concurrency": task.concurrency,
            "iterations": task.iterations,
            "summary_score": test_result.summary_score if test_result else None
        }
        task_list.append(task_info)

    return {
        "instance_eip": eip,
        "tasks": task_list
    }


@router.get("/{task_id}")
async def get_result(
    task_id: str,
    session: AsyncSession = Depends(get_session)
):
    """Get structured test result for a specific task."""
    # Get task
    result = await session.execute(
        select(Task).where(Task.task_id == task_id)
    )
    task = result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # Get instance info
    instance_result = await session.execute(
        select(Instance).where(Instance.eip == task.instance_eip)
    )
    instance = instance_result.scalar_one_or_none()

    instance_info = {
        "eip": instance.eip if instance else task.instance_eip,
        "status": instance.status.value if instance else "UNKNOWN",
        "os_type": instance.os_type if instance else "Unknown"
    }

    # Get result
    result_data = await session.execute(
        select(Result).where(Result.task_id == task_id)
    )
    test_result = result_data.scalar_one_or_none()

    # Build response
    last_test_result = None

    if test_result and test_result.dimensions:
        # Parse the stored result
        last_test_result = {
            "summary": test_result.summary_score or 0,
            "system_info": test_result.system_info or {},
            "concurrency_results": test_result.dimensions.get("concurrency_results", []),
            "dimensions": test_result.dimensions or {},
            "timestamp": test_result.completed_at.isoformat() if test_result.completed_at else None
        }
    else:
        # Try to parse from raw log
        last_test_result = {
            "summary": 0,
            "system_info": {},
            "concurrency_results": [],
            "dimensions": {},
            "timestamp": None
        }

    return {
        "instance_info": instance_info,
        "last_test_result": last_test_result
    }


@router.get("/{task_id}/raw", response_model=RawLogResponse)
async def get_raw_result(
    task_id: str,
    session: AsyncSession = Depends(get_session)
):
    """Get raw log files."""
    result = await session.execute(
        select(Task).where(Task.task_id == task_id)
    )
    task = result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # For now, return placeholder
    log_content = task.error_message or "Log file not available locally"

    return RawLogResponse(
        task_id=task_id,
        log_content=log_content,
        report_content=None
    )


@router.get("/{task_id}/download")
async def download_result(
    task_id: str,
    format: str = "json",
    session: AsyncSession = Depends(get_session)
):
    """Download result file in specified format."""
    from fastapi.responses import Response

    # Get task and result
    result = await session.execute(
        select(Task).where(Task.task_id == task_id)
    )
    task = result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    result_data = await session.execute(
        select(Result).where(Result.task_id == task_id)
    )
    test_result = result_data.scalar_one_or_none()

    if not test_result:
        raise HTTPException(status_code=404, detail="Result not found")

    # Get instance info
    instance_result = await session.execute(
        select(Instance).where(Instance.eip == task.instance_eip)
    )
    instance = instance_result.scalar_one_or_none()

    instance_info = {
        "eip": instance.eip if instance else task.instance_eip,
        "status": instance.status.value if instance else "UNKNOWN"
    }

    output_data = {
        "instance_info": instance_info,
        "last_test_result": {
            "summary": test_result.summary_score,
            "concurrency_results": test_result.dimensions.get("concurrency_results", []) if test_result.dimensions else [],
            "dimensions": test_result.dimensions or {},
            "timestamp": test_result.completed_at.isoformat() if test_result.completed_at else None
        }
    }

    if format == "json":
        return Response(
            content=json.dumps(output_data, indent=2),
            media_type="application/json",
            headers={
                "Content-Disposition": f"attachment; filename=result-{task_id}.json"
            }
        )
    else:
        raise HTTPException(status_code=400, detail="Unsupported format")


@router.get("/{task_id}/download/log")
async def download_task_log(
    task_id: str,
    session: AsyncSession = Depends(get_session),
    ssh_pool = Depends(lambda: None)  # Will use dependency injection
):
    """Download raw log file in text format."""
    import asyncio
    from fastapi.responses import Response
    from app.dependencies import get_ssh_pool

    # Get SSH pool from app state
    ssh_pool = get_ssh_pool()

    # Get task
    task_result = await session.execute(
        select(Task).where(Task.task_id == task_id)
    )
    task = task_result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # Only allow download for completed tasks
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="只有测试完成的任务才能下载日志")

    # Get instance for SSH connection
    instance_result = await session.execute(
        select(Instance).where(Instance.eip == task.instance_eip)
    )
    instance = instance_result.scalar_one_or_none()

    if not instance:
        raise HTTPException(status_code=404, detail="Instance not found")

    # Get log file path from task or construct default
    log_file = task.log_file or f"{instance.target_path}/byte-unixbench-master/UnixBench/result-{task_id}.log"

    try:
        # Get connection
        client = await asyncio.to_thread(
            ssh_pool.get_connection,
            host=instance.eip,
            port=int(instance.port),
            username=instance.username,
            password=instance.password if instance.auth_type == "password" else None,
            key_filename=instance.key_file if instance.auth_type == "key" else None
        )

        # Execute command to fetch log
        exit_code, stdout, stderr = await asyncio.to_thread(
            ssh_pool.execute_command,
            client,
            f"cat {log_file} 2>/dev/null"
        )

        log_content = stdout if exit_code == 0 else f"Log file not found or inaccessible: {stderr}"

        # Release connection
        await asyncio.to_thread(ssh_pool.release_connection, instance.eip, client)

        return Response(
            content=log_content,
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f"attachment; filename=unixbench-{task_id}.log"
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching log: {str(e)}")


@router.get("/{task_id}/download/report")
async def download_task_report(
    task_id: str,
    session: AsyncSession = Depends(get_session)
):
    """Download test report as Word document."""
    from fastapi.responses import Response
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from app.core.ssh_manager import SSHConnectionPool

    # Get task
    task_result = await session.execute(
        select(Task).where(Task.task_id == task_id)
    )
    task = task_result.scalar_one_or_none()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    # Only allow download for completed tasks
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="只有测试完成的任务才能导出报告")

    # Get result
    result_data = await session.execute(
        select(Result).where(Result.task_id == task_id)
    )
    test_result = result_data.scalar_one_or_none()

    if not test_result:
        raise HTTPException(status_code=404, detail="Result not found")

    # Get instance
    instance_result = await session.execute(
        select(Instance).where(Instance.eip == task.instance_eip)
    )
    instance = instance_result.scalar_one_or_none()

    # Get system info from result (stored in system_info field) or use instance data
    result_system_info = test_result.system_info or {}

    # Create Word document
    doc = Document()

    # Title
    title = doc.add_heading('UnixBench 性能测试报告', 0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # Test Info Section
    doc.add_heading('测试信息', level=1)
    info_table = doc.add_table(rows=5, cols=2)
    info_table.style = 'Light Grid Accent 1'

    info_data = [
        ('任务ID', task.task_id),
        ('实例IP', task.instance_eip),
        ('创建时间', task.created_at.strftime('%Y-%m-%d %H:%M:%S') if task.created_at else '-'),
        ('完成时间', task.completed_at.strftime('%Y-%m-%d %H:%M:%S') if task.completed_at else '-'),
        ('耗时', f"{(task.completed_at - task.started_at).total_seconds():.0f}秒" if task.completed_at and task.started_at else '-')
    ]

    for i, (label, value) in enumerate(info_data):
        info_table.rows[i].cells[0].text = label
        info_table.rows[i].cells[1].text = value

    # System Info Section - use result data with instance fallback
    doc.add_heading('系统环境', level=1)
    sys_table = doc.add_table(rows=5, cols=2)
    sys_table.style = 'Light Grid Accent 1'

    # Get CPU info from instance first (more reliable), fallback to result system_info
    cpu_count = instance.cpu_cores if instance and instance.cpu_cores else (result_system_info.get('cpus') if result_system_info.get('cpus') else None)
    cpu_model = instance.cpu_model if instance else None
    memory = instance.memory_total if instance else None
    os_type = result_system_info.get('os') or (instance.os_type if instance else 'Unknown')
    machine = result_system_info.get('machine', '-')

    sys_data = [
        ('操作系统', os_type),
        ('机器类型', machine),
        ('CPU核心数', str(cpu_count) if cpu_count else '-'),
        ('CPU型号', cpu_model if cpu_model else '-'),
        ('内存', memory if memory else '-')
    ]

    for i, (label, value) in enumerate(sys_data):
        sys_table.rows[i].cells[0].text = label
        sys_table.rows[i].cells[1].text = str(value)

    # Score Section
    doc.add_heading('性能得分', level=1)

    # Get concurrency results
    concurrency_results = test_result.dimensions.get("concurrency_results", []) if test_result.dimensions else []

    if concurrency_results:
        # Sort by concurrency
        sorted_results = sorted(concurrency_results, key=lambda x: x.get('concurrency', 1))

        for cr in sorted_results:
            concurrency = cr.get('concurrency', 1)
            score = cr.get('summary_score', 0)

            if score > 0:
                p = doc.add_paragraph()
                p.add_run(f"{concurrency}核得分: ").bold = True
                run = p.add_run(f"{score:.1f}")
                run.font.size = Pt(14)
                run.font.color.rgb = RGBColor(0, 128, 0)

        # Speedup if multiple
        if len(sorted_results) >= 2:
            single = next((r for r in sorted_results if r.get('concurrency') == 1), None)
            multi = next((r for r in sorted_results if r.get('concurrency') > 1), None)
            if single and multi and single.get('summary_score', 0) > 0:
                speedup = multi.get('summary_score', 0) / single.get('summary_score', 0)
                p = doc.add_paragraph()
                p.add_run(f"多核加速比: ").bold = True
                p.add_run(f"{speedup:.2f}x")
    else:
        # Fallback to summary score
        p = doc.add_paragraph()
        p.add_run(f"综合得分: ").bold = True
        run = p.add_run(f"{test_result.summary_score:.1f}" if test_result.summary_score else "N/A")

    # Detailed Results Section
    doc.add_heading('详细测试结果', level=1)

    # Group by category
    categories = {
        'computing': '计算性能',
        'io_throughput': 'IO吞吐量',
        'system_scheduling': '系统调度'
    }

    for cat_key, cat_name in categories.items():
        # Find tests for this category across all concurrency levels
        has_data = False
        for cr in concurrency_results:
            tests = cr.get('tests', {})
            if any(t.get('category') == cat_key for t in tests.values()):
                has_data = True
                break

        if not has_data:
            continue

        doc.add_heading(cat_name, level=2)

        # Build table with test names and scores for each concurrency
        if concurrency_results:
            # Get test names from first result
            first_tests = concurrency_results[0].get('tests', {})
            test_names = list(first_tests.keys())

            # Create table
            table = doc.add_table(rows=len(test_names) + 1, cols=len(concurrency_results) + 1)
            table.style = 'Light Grid Accent 1'

            # Header row
            table.rows[0].cells[0].text = '测试项目'
            for i, cr in enumerate(concurrency_results):
                table.rows[0].cells[i + 1].text = f"{cr.get('concurrency', 1)}核"

            # Data rows
            for j, test_name in enumerate(test_names):
                test = first_tests[test_name]
                table.rows[j + 1].cells[0].text = test.get('display_name', test_name)

                for i, cr in enumerate(concurrency_results):
                    tests = cr.get('tests', {})
                    t = tests.get(test_name, {})
                    score = t.get('index', '-')
                    table.rows[j + 1].cells[i + 1].text = f"{score:.1f}" if isinstance(score, (int, float)) else str(score)

    # Footer
    doc.add_paragraph()
    doc.add_paragraph(f"报告生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}").italic = True

    # Save to bytes
    import io
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)

    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f"attachment; filename=unixbench-report-{task_id}.docx"
        }
    )
