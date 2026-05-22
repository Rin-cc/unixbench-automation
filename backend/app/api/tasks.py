"""Task execution API endpoints."""

from fastapi import APIRouter, HTTPException, Depends, WebSocket
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
import asyncio
from datetime import datetime
import uuid

from app.models.database import get_session_maker
from app.models.instance import Instance
from app.models.task import Task, TaskStatus, Result
from app.schemas.task import (
    TaskCreate,
    TaskResponse,
    TaskProgress,
    TaskListResponse
)
from app.core.state_machine import InstanceStatus
from app.core.ssh_manager import SSHConnectionPool
from app.core.executor import BenchmarkExecutor
from app import dependencies
from app.websocket.manager import websocket_endpoint


router = APIRouter(prefix="/tasks")


def task_to_response(task: Task, summary_score: float = None) -> TaskResponse:
    """Convert Task model to response schema."""
    # Helper to format datetime with Z suffix for UTC
    def format_utc(dt):
        if dt is None:
            return None
        return dt.isoformat() + "Z"

    return TaskResponse(
        task_id=task.task_id,
        instance_eip=task.instance_eip,
        status=task.status.value if task.status else TaskStatus.PENDING.value,
        params={
            "concurrency": task.concurrency,
            "iterations": task.iterations,
            "tests": task.tests,
        },
        progress=TaskProgress(
            current_test=task.current_test,
            tests_completed=task.tests_completed,
            tests_total=task.tests_total,
        ),
        created_at=format_utc(task.created_at),
        started_at=format_utc(task.started_at),
        completed_at=format_utc(task.completed_at),
        error_message=task.error_message,
        summary_score=summary_score
    )


@router.post("", response_model=TaskResponse)
async def create_task(data: TaskCreate):
    """Create a new benchmark task."""
    ssh_pool = dependencies.get_ssh_pool()
    state_manager = dependencies.get_state_manager()
    ws_manager = dependencies.get_ws_manager()

    if not ssh_pool:
        raise HTTPException(status_code=503, detail="服务未就绪")

    session_maker = await get_session_maker()

    async with session_maker() as session:
        # Check instance exists
        result = await session.execute(
            select(Instance).where(Instance.eip == data.instance_eip)
        )
        instance = result.scalar_one_or_none()

        if not instance:
            raise HTTPException(status_code=404, detail="实例不存在")

        if instance.status != InstanceStatus.INSTALLED:
            raise HTTPException(
                status_code=400,
                detail=f"实例未就绪 (状态: {instance.status.value})"
            )

        # Create task
        task_id = str(uuid.uuid4())
        # Default concurrency to [1, 2] if not specified (single + dual core)
        concurrency = data.concurrency if data.concurrency else [1, 2]
        # Default tests: skip Shell Scripts (requires 3dinfo) to avoid abort
        default_tests = ["dhry2reg", "whetstone-double", "execl", "fstime",
                        "fsbuffer", "fsdisk", "pipe", "context1", "spawn", "syscall"]
        task = Task(
            task_id=task_id,
            instance_eip=data.instance_eip,
            status=TaskStatus.PENDING,
            concurrency=concurrency,
            iterations=data.iterations,
            tests=data.tests if data.tests else default_tests,
            tests_total=12
        )

        session.add(task)
        await session.commit()
        await session.refresh(task)

        # Store instance info
        instance_info = {
            'eip': instance.eip,
            'username': instance.username,
            'password': instance.password,
            'key_file': instance.key_file,
            'port': int(instance.port),
            'target_path': instance.target_path,
            'concurrency': concurrency,  # Use the processed concurrency value
            'iterations': data.iterations,
            'tests': data.tests if data.tests else default_tests
        }

    # Get SSH connection
    try:
        client = ssh_pool.get_connection(
            host=instance_info['eip'],
            username=instance_info['username'],
            password=instance_info['password'],
            key_filename=instance_info['key_file'],
            port=instance_info['port']
        )
    except Exception as e:
        async with session_maker() as session:
            result = await session.execute(
                select(Task).where(Task.task_id == task_id)
            )
            task_obj = result.scalar_one_or_none()
            if task_obj:
                task_obj.status = TaskStatus.FAILED
                task_obj.error_message = f"SSH connection failed: {str(e)}"
                await session.commit()
        raise HTTPException(status_code=503, detail=str(e))

    # Update status to RUNNING before background task starts
    async with session_maker() as session:
        result = await session.execute(
            select(Task).where(Task.task_id == task_id)
        )
        task_obj = result.scalar_one_or_none()
        if task_obj:
            task_obj.status = TaskStatus.RUNNING
            task_obj.started_at = datetime.utcnow()
            await session.commit()

    # Background execution
    async def run_benchmark():
        try:
            # Update state if available (ignore errors)
            if state_manager:
                try:
                    state_manager.set_running(instance_info['eip'])
                except:
                    pass  # Ignore state transition errors

            # Execute
            executor = BenchmarkExecutor(ssh_pool, ws_manager)
            exec_result = await executor.execute(
                client, instance_info['eip'], instance_info['target_path'], task_id,
                {
                    'concurrency': instance_info['concurrency'],
                    'iterations': instance_info['iterations'],
                    'tests': instance_info['tests']
                }
            )

            async with session_maker() as session:
                result = await session.execute(
                    select(Task).where(Task.task_id == task_id)
                )
                task_obj = result.scalar_one_or_none()
                if task_obj:
                    # Map status string to TaskStatus enum
                    status_str = exec_result.get('status', 'failed')
                    status_map = {
                        'completed': TaskStatus.COMPLETED,
                        'failed': TaskStatus.FAILED,
                        'cancelled': TaskStatus.CANCELLED,
                        'running': TaskStatus.RUNNING,
                        'pending': TaskStatus.PENDING
                    }
                    task_obj.status = status_map.get(status_str, TaskStatus.FAILED)
                    task_obj.completed_at = exec_result.get('end_time')
                    task_obj.log_file = exec_result.get('log_file')
                    if exec_result.get('error_message'):
                        task_obj.error_message = exec_result['error_message']

                    if exec_result.get('result'):
                        br = exec_result['result']
                        # Build dimensions with concurrency_results for new format
                        dimensions_data = {
                            "concurrency_results": [],
                            "by_category": {}
                        }

                        # Add concurrency results
                        for cr in br.concurrency_results:
                            cr_data = {
                                "concurrency": cr.concurrency,
                                "summary_score": cr.summary_score,
                                "tests": {},
                                "benchmark_start": cr.benchmark_start,
                                "benchmark_end": cr.benchmark_end
                            }
                            for name, test in cr.tests.items():
                                cr_data["tests"][name] = {
                                    "display_name": test.display_name,
                                    "score": test.score,
                                    "index": test.index,
                                    "baseline": test.baseline,  # Add baseline
                                    "unit": test.unit,
                                    "description": test.description,
                                    "category": test.category.value if hasattr(test.category, 'value') else test.category
                                }
                            dimensions_data["concurrency_results"].append(cr_data)

                        # Add by_category for backward compatibility
                        dimensions_data["by_category"] = br.dimensions

                        # Get concurrency list
                        concurrency_list = [cr.concurrency for cr in br.concurrency_results] if br.concurrency_results else []

                        result_obj = Result(
                            task_id=task_id,
                            summary_score=br.summary_score,
                            concurrency=concurrency_list,
                            dimensions=dimensions_data,
                            raw_scores={},
                            system_info=br.system_info
                        )
                        session.add(result_obj)
                    await session.commit()

                # Update state (ignore errors)
                if state_manager:
                    try:
                        state_manager.set_completed(instance_info['eip'])
                    except:
                        pass

        except Exception as e:
            print(f"Background error: {e}")
            async with session_maker() as session:
                result = await session.execute(
                    select(Task).where(Task.task_id == task_id)
                )
                task_obj = result.scalar_one_or_none()
                if task_obj:
                    task_obj.status = TaskStatus.FAILED
                    task_obj.error_message = str(e)
                    await session.commit()

    asyncio.create_task(run_benchmark())

    async with session_maker() as session:
        result = await session.execute(
            select(Task).where(Task.task_id == task_id)
        )
        task = result.scalar_one_or_none()
        return task_to_response(task)


@router.get("", response_model=TaskListResponse)
async def list_tasks(
    instance_eip: str = None,
    status: str = None,
    start_time: str = None,
    end_time: str = None,
    limit: int = 50,
    offset: int = 0
):
    """List all tasks with optional filtering and pagination."""
    from datetime import datetime
    session_maker = await get_session_maker()

    async with session_maker() as session:
        query = select(Task)
        if instance_eip:
            query = query.where(Task.instance_eip == instance_eip)
        if status:
            query = query.where(Task.status == TaskStatus(status))
        if start_time:
            query = query.where(Task.created_at >= datetime.fromisoformat(start_time))
        if end_time:
            # Add one day to include the entire end date
            end_datetime = datetime.fromisoformat(end_time)
            end_datetime = end_datetime.replace(hour=23, minute=59, second=59)
            query = query.where(Task.created_at <= end_datetime)
        query = query.order_by(Task.created_at.desc()).offset(offset).limit(limit)

        result = await session.execute(query)
        tasks = result.scalars().all()

        from sqlalchemy import func
        count_query = select(func.count(Task.task_id))
        if instance_eip:
            count_query = count_query.where(Task.instance_eip == instance_eip)
        if status:
            count_query = count_query.where(Task.status == TaskStatus(status))
        if start_time:
            count_query = count_query.where(Task.created_at >= datetime.fromisoformat(start_time))
        if end_time:
            end_datetime = datetime.fromisoformat(end_time)
            end_datetime = end_datetime.replace(hour=23, minute=59, second=59)
            count_query = count_query.where(Task.created_at <= end_datetime)

        total = (await session.execute(count_query)).scalar()

        # Get summary scores for completed tasks
        task_ids = [t.task_id for t in tasks]
        if task_ids:
            result_query = select(Result.task_id, Result.summary_score).where(Result.task_id.in_(task_ids))
            results_data = await session.execute(result_query)
            scores_map = {r.task_id: r.summary_score for r in results_data}
        else:
            scores_map = {}

        return TaskListResponse(
            tasks=[task_to_response(t, scores_map.get(t.task_id)) for t in tasks],
            total=total
        )


@router.get("/{task_id}", response_model=TaskResponse)
async def get_task(task_id: str):
    """Get task details."""
    session_maker = await get_session_maker()

    async with session_maker() as session:
        result = await session.execute(select(Task).where(Task.task_id == task_id))
        task = result.scalar_one_or_none()
        if not task:
            raise HTTPException(status_code=404, detail="任务不存在")

        # Get summary score if available
        score_result = await session.execute(
            select(Result.summary_score).where(Result.task_id == task_id)
        )
        score_row = score_result.scalar_one_or_none()
        summary_score = score_row if score_row else None

        return task_to_response(task, summary_score)


@router.delete("/{task_id}")
async def cancel_task(task_id: str):
    """Cancel a running task."""
    ssh_pool = dependencies.get_ssh_pool()
    session_maker = await get_session_maker()

    async with session_maker() as session:
        result = await session.execute(select(Task).where(Task.task_id == task_id))
        task = result.scalar_one_or_none()

        if not task:
            raise HTTPException(status_code=404, detail="任务不存在")

        # Handle both enum and string status comparison
        status_val = task.status.value if hasattr(task.status, 'value') else task.status
        if status_val not in ["pending", "running"]:
            raise HTTPException(status_code=400, detail=f"任务无法取消 (状态: {status_val})")

        # Kill remote process if running
        if ssh_pool and status_val == "running":
            # Get instance info
            instance_result = await session.execute(
                select(Instance).where(Instance.eip == task.instance_eip)
            )
            instance = instance_result.scalar_one_or_none()
            if instance:
                try:
                    client = ssh_pool.get_connection(
                        host=instance.eip,
                        username=instance.username,
                        password=instance.password,
                        key_filename=instance.key_file,
                        port=int(instance.port)
                    )
                    # Kill all UnixBench related processes
                    ssh_pool.execute_command(
                        client,
                        "pkill -9 -f 'UnixBench|Run|whetstone|dhrystone|pgms/'"
                    )
                except Exception as e:
                    print(f"Failed to kill remote process: {e}")

        # Update status to cancelled
        task.status = TaskStatus.CANCELLED
        task.completed_at = datetime.utcnow()
        await session.commit()
        return {"message": "Task cancelled"}


@router.get("/{task_id}/progress", response_model=TaskProgress)
async def get_task_progress(task_id: str):
    """Get task execution progress."""
    session_maker = await get_session_maker()

    async with session_maker() as session:
        result = await session.execute(select(Task).where(Task.task_id == task_id))
        task = result.scalar_one_or_none()

        if not task:
            raise HTTPException(status_code=404, detail="任务不存在")

        elapsed = None
        if task.started_at:
            elapsed = (datetime.utcnow() - task.started_at).total_seconds()

        percent = (task.tests_completed / task.tests_total * 100) if task.tests_total > 0 else 0

        return TaskProgress(
            current_test=task.current_test,
            tests_completed=task.tests_completed,
            tests_total=task.tests_total,
            elapsed_seconds=elapsed,
            percent_complete=percent
        )


@router.websocket("/ws/{task_id}")
async def task_websocket(websocket: WebSocket, task_id: str):
    """WebSocket endpoint for real-time task updates."""
    ws_manager = dependencies.get_ws_manager()
    if ws_manager:
        await websocket_endpoint(websocket, task_id, ws_manager)


@router.get("/{task_id}/logs/live")
async def get_live_logs(task_id: str):
    """Get live logs from remote server."""
    import asyncio
    session_maker = await get_session_maker()
    ssh_pool = dependencies.get_ssh_pool()

    if not ssh_pool:
        raise HTTPException(status_code=503, detail="服务未就绪")

    async with session_maker() as session:
        result = await session.execute(select(Task).where(Task.task_id == task_id))
        task = result.scalar_one_or_none()

        if not task:
            raise HTTPException(status_code=404, detail="任务不存在")

        # Get instance info for SSH
        instance_result = await session.execute(
            select(Instance).where(Instance.eip == task.instance_eip)
        )
        instance = instance_result.scalar_one_or_none()

        if not instance:
            raise HTTPException(status_code=404, detail="实例不存在")

    try:
        client = ssh_pool.get_connection(
            host=instance.eip,
            username=instance.username,
            password=instance.password,
            key_filename=instance.key_file,
            port=int(instance.port)
        )

        # Use task.log_file if available, otherwise construct path
        log_file = task.log_file or f"{instance.target_path}/byte-unixbench-master/UnixBench/result-{task_id}.log"

        # Get last 200 lines, check if file exists first
        exit_code, stdout, stderr = await asyncio.to_thread(
            ssh_pool.execute_command,
            client,
            f"if [ -f {log_file} ]; then tail -200 {log_file}; else echo 'Log file not found. Task may be starting...'; fi"
        )

        return {"log_content": stdout, "log_file": log_file}

    except Exception as e:
        return {"log_content": f"Error fetching logs: {str(e)}", "log_file": None}
