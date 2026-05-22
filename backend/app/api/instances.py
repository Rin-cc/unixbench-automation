"""Instance management API endpoints."""

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
import asyncio

from app.models.database import get_session
from app.models.instance import Instance
from app.models.task import Task, Result
from app.schemas.instance import (
    InstanceCreate,
    InstanceResponse,
    InstanceStatusResponse,
    DeployRequest,
    DeployResponse
)
from app.core.state_machine import InstanceStatus, InstanceStateManager
from app.core.ssh_manager import SSHConnectionPool, SSHExecutor
from app.core.deployer import UnixBenchDeployer
from app import dependencies


router = APIRouter(prefix="/instances")


def instance_to_response(instance: Instance) -> InstanceResponse:
    """Convert Instance model to response schema."""
    return InstanceResponse(
        eip=instance.eip,
        username=instance.username,
        port=int(instance.port),
        target_path=instance.target_path,
        status=instance.status.value if instance.status else InstanceStatus.NOT_INSTALLED.value,
        version=instance.version,
        os_type=instance.os_type,
        error_message=instance.error_message,
        created_at=instance.created_at,
        updated_at=instance.updated_at,
        last_check=instance.last_check,
        cpu_cores=instance.cpu_cores,
        cpu_model=instance.cpu_model,
        memory_total=instance.memory_total,
        system_info=instance.system_info
    )


@router.post("", response_model=InstanceResponse)
async def create_instance(
    data: InstanceCreate,
    session: AsyncSession = Depends(get_session)
):
    """Register a new instance and auto-check status."""
    from app.core.deployer import UnixBenchDeployer
    from datetime import datetime

    ssh_pool = dependencies.get_ssh_pool()

    # Check if already exists
    result = await session.execute(
        select(Instance).where(Instance.eip == data.eip)
    )
    existing = result.scalar_one_or_none()

    if existing:
        raise HTTPException(status_code=409, detail="实例已存在")

    # Create instance
    instance = Instance(
        eip=data.eip,
        username=data.username,
        auth_type=data.auth_type.value,
        password=data.password,
        key_file=data.key_file,
        port=str(data.port),
        target_path=data.target_path,
        status=InstanceStatus.NOT_INSTALLED
    )

    session.add(instance)
    await session.commit()
    await session.refresh(instance)

    # Auto-check status after creation
    if ssh_pool:
        try:
            client = ssh_pool.get_connection(
                host=instance.eip,
                username=instance.username,
                password=instance.password,
                key_filename=instance.key_file,
                port=int(instance.port)
            )

            deployer = UnixBenchDeployer(ssh_pool)
            installed, compiled = deployer.check_installation(client, instance.target_path)
            version = deployer.get_installed_version(client, instance.target_path) if installed else None
            os_type = deployer.detect_os(client)

            # Update status
            if installed and compiled:
                instance.status = InstanceStatus.INSTALLED
                instance.version = version
                instance.os_type = os_type
            elif installed:
                instance.status = InstanceStatus.INSTALL_FAILED
                instance.error_message = "UnixBench installed but not compiled"
            else:
                instance.status = InstanceStatus.NOT_INSTALLED
                instance.os_type = os_type

            # Gather hardware info
            try:
                # Get CPU cores
                exit_code, stdout, _ = ssh_pool.execute_command(client, "nproc 2>/dev/null || grep -c ^processor /proc/cpuinfo 2>/dev/null || echo '1'")
                instance.cpu_cores = int(stdout.strip()) if exit_code == 0 and stdout.strip().isdigit() else None

                # Get CPU model using lscpu (works on both x86 and ARM, supports Chinese and English)
                # Try both English "Model name" and Chinese "型号名称"
                exit_code, stdout, _ = ssh_pool.execute_command(client, "lscpu | grep -E 'Model name|型号名称' | cut -d: -f2 | xargs 2>/dev/null || echo ''")
                if exit_code == 0 and stdout.strip():
                    instance.cpu_model = stdout.strip()
                else:
                    # Fallback for ARM: try CPU part field
                    exit_code, stdout, _ = ssh_pool.execute_command(client, "cat /proc/cpuinfo | grep 'CPU part' | head -1 | cut -d: -f2 | xargs 2>/dev/null || echo ''")
                    if exit_code == 0 and stdout.strip():
                        # CPU part is like 0xd01, extract the part number
                        part_num = stdout.strip().replace('0x', '').replace('0X', '')
                        instance.cpu_model = f"ARM (part: {part_num})"
                    else:
                        # Try reading directly from cpuinfo model name
                        exit_code, stdout, _ = ssh_pool.execute_command(client, "cat /proc/cpuinfo | grep 'model name' | head -1 | cut -d: -f2 | xargs 2>/dev/null || echo ''")
                        instance.cpu_model = stdout.strip() if exit_code == 0 and stdout.strip() else None

                # Get memory total
                exit_code, stdout, _ = ssh_pool.execute_command(client, "free -b 2>/dev/null | grep Mem | awk '{print $2}' || echo ''")
                if exit_code == 0 and stdout.strip().isdigit():
                    mem_bytes = int(stdout.strip())
                    if mem_bytes >= 1073741824:  # >= 1GB
                        instance.memory_total = f"{mem_bytes // 1073741824}GB"
                    elif mem_bytes >= 1048576:  # >= 1MB
                        instance.memory_total = f"{mem_bytes // 1048576}MB"
                    else:
                        instance.memory_total = f"{mem_bytes}KB"

                # Get system info
                exit_code, stdout, _ = ssh_pool.execute_command(client, "uname -a 2>/dev/null || echo ''")
                instance.system_info = stdout.strip() if exit_code == 0 else None
            except Exception:
                pass  # Hardware info is optional

            instance.last_check = datetime.utcnow()
            await session.commit()
            await session.refresh(instance)
        except Exception as e:
            # If auto-check fails, just leave as NOT_INSTALLED
            instance.error_message = f"Auto-check failed: {str(e)}"
            await session.commit()

    return instance_to_response(instance)


@router.get("", response_model=List[InstanceResponse])
async def list_instances(
    session: AsyncSession = Depends(get_session)
):
    """List all registered instances."""
    result = await session.execute(select(Instance))
    instances = result.scalars().all()
    return [instance_to_response(i) for i in instances]


@router.get("/{eip}", response_model=InstanceResponse)
async def get_instance(
    eip: str,
    session: AsyncSession = Depends(get_session)
):
    """Get instance details."""
    result = await session.execute(
        select(Instance).where(Instance.eip == eip)
    )
    instance = result.scalar_one_or_none()

    if not instance:
        raise HTTPException(status_code=404, detail="实例不存在")

    return instance_to_response(instance)


@router.delete("/{eip}")
async def delete_instance(
    eip: str,
    session: AsyncSession = Depends(get_session)
):
    """Remove an instance and all related tasks/results."""
    from app.models.task import Task, Result

    result = await session.execute(
        select(Instance).where(Instance.eip == eip)
    )
    instance = result.scalar_one_or_none()

    if not instance:
        raise HTTPException(status_code=404, detail="实例不存在")

    # Delete related results first
    task_result = await session.execute(
        select(Task.task_id).where(Task.instance_eip == eip)
    )
    task_ids = [row[0] for row in task_result.fetchall()]

    if task_ids:
        # Delete results
        await session.execute(
            Result.__table__.delete().where(Result.task_id.in_(task_ids))
        )
        # Delete tasks
        await session.execute(
            Task.__table__.delete().where(Task.instance_eip == eip)
        )

    # Delete instance
    await session.delete(instance)
    await session.commit()

    # Remove from state manager
    state_manager = dependencies.get_state_manager()
    if state_manager:
        state_manager.remove_state(eip)

    return {"message": "Instance deleted"}


@router.post("/{eip}/check", response_model=InstanceStatusResponse)
async def check_instance_status(
    eip: str,
    session: AsyncSession = Depends(get_session)
):
    """Check instance installation status."""
    ssh_pool = dependencies.get_ssh_pool()
    if not ssh_pool:
        raise HTTPException(status_code=503, detail="服务未就绪")

    result = await session.execute(
        select(Instance).where(Instance.eip == eip)
    )
    instance = result.scalar_one_or_none()

    if not instance:
        raise HTTPException(status_code=404, detail="实例不存在")

    # Get SSH connection
    try:
        client = ssh_pool.get_connection(
            host=instance.eip,
            username=instance.username,
            password=instance.password,
            key_filename=instance.key_file,
            port=int(instance.port)
        )
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"SSH连接失败: {str(e)}")

    # Check status
    deployer = UnixBenchDeployer(ssh_pool)

    installed, compiled = deployer.check_installation(client, instance.target_path)
    version = deployer.get_installed_version(client, instance.target_path) if installed else None
    os_type = deployer.detect_os(client)
    has_space, disk_space = deployer.check_disk_space(client, instance.target_path)
    deps_ok, missing = deployer.check_dependencies(client)

    # Gather hardware info
    try:
        # Get CPU cores
        exit_code, stdout, _ = ssh_pool.execute_command(client, "nproc 2>/dev/null || grep -c ^processor /proc/cpuinfo 2>/dev/null || echo '1'")
        instance.cpu_cores = int(stdout.strip()) if exit_code == 0 and stdout.strip().isdigit() else None

        # Get CPU model using lscpu (works on both x86 and ARM, supports Chinese and English)
        exit_code, stdout, _ = ssh_pool.execute_command(client, "lscpu | grep -E 'Model name|型号名称' | cut -d: -f2 | xargs 2>/dev/null || echo ''")
        if exit_code == 0 and stdout.strip():
            instance.cpu_model = stdout.strip()
        else:
            # Fallback for ARM: try CPU part field
            exit_code, stdout, _ = ssh_pool.execute_command(client, "cat /proc/cpuinfo | grep 'CPU part' | head -1 | cut -d: -f2 | xargs 2>/dev/null || echo ''")
            if exit_code == 0 and stdout.strip():
                part_num = stdout.strip().replace('0x', '').replace('0X', '')
                instance.cpu_model = f"ARM (part: {part_num})"
            else:
                # Try reading directly from cpuinfo model name
                exit_code, stdout, _ = ssh_pool.execute_command(client, "cat /proc/cpuinfo | grep 'model name' | head -1 | cut -d: -f2 | xargs 2>/dev/null || echo ''")
                instance.cpu_model = stdout.strip() if exit_code == 0 and stdout.strip() else None

        # Get memory total
        exit_code, stdout, _ = ssh_pool.execute_command(client, "free -b 2>/dev/null | grep Mem | awk '{print $2}' || echo ''")
        if exit_code == 0 and stdout.strip().isdigit():
            mem_bytes = int(stdout.strip())
            if mem_bytes >= 1073741824:  # >= 1GB
                instance.memory_total = f"{mem_bytes // 1073741824}GB"
            elif mem_bytes >= 1048576:  # >= 1MB
                instance.memory_total = f"{mem_bytes // 1048576}MB"
            else:
                instance.memory_total = f"{mem_bytes}KB"

        # Get system info (full OS info)
        exit_code, stdout, _ = ssh_pool.execute_command(client, "uname -a 2>/dev/null || echo ''")
        instance.system_info = stdout.strip() if exit_code == 0 else None
    except Exception as e:
        # Hardware info采集失败不影响主流程
        pass

    # Update instance status in database
    # Source mode: installed=True is sufficient (Run script auto-compiles on first run)
    # Prebuilt mode: need compiled=True
    if installed:
        # Check if we have build tools (source mode) or already compiled
        has_build_tools = deps_ok  # gcc and make available
        if compiled or has_build_tools:
            # Either already compiled, or source mode with build tools (will compile on first run)
            instance.status = InstanceStatus.INSTALLED
            instance.version = version
            instance.os_type = os_type
            instance.error_message = None
        else:
            # Prebuilt mode but not compiled - something went wrong
            instance.status = InstanceStatus.INSTALL_FAILED
            instance.error_message = "UnixBench installed but not compiled (no build tools available)"
    else:
        instance.status = InstanceStatus.NOT_INSTALLED

    from datetime import datetime
    instance.last_check = datetime.utcnow()

    # Sync state manager with database
    state_manager = dependencies.get_state_manager()
    if state_manager:
        state = state_manager.get_state(eip)
        state.status = instance.status
        state.os_type = instance.os_type
        state.version = instance.version
        state.last_check = instance.last_check

    await session.commit()

    return InstanceStatusResponse(
        eip=eip,
        status=instance.status.value,
        version=version,
        os_type=os_type,
        target_path=instance.target_path,
        error_message=instance.error_message,
        disk_space_mb=disk_space,
        dependencies_installed=deps_ok
    )


@router.post("/{eip}/deploy", response_model=DeployResponse)
async def deploy_unixbench(
    eip: str,
    data: DeployRequest = DeployRequest(),
    session: AsyncSession = Depends(get_session)
):
    """Deploy UnixBench to instance."""
    ssh_pool = dependencies.get_ssh_pool()
    state_manager = dependencies.get_state_manager()

    if not ssh_pool:
        raise HTTPException(status_code=503, detail="服务未就绪")

    result = await session.execute(
        select(Instance).where(Instance.eip == eip)
    )
    instance = result.scalar_one_or_none()

    if not instance:
        raise HTTPException(status_code=404, detail="实例不存在")

    # Get SSH connection
    try:
        client = ssh_pool.get_connection(
            host=instance.eip,
            username=instance.username,
            password=instance.password,
            key_filename=instance.key_file,
            port=int(instance.port)
        )
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"SSH连接失败: {str(e)}")

    # Update state
    if state_manager:
        state_manager.set_installing(eip, force=data.force)
    instance.status = InstanceStatus.INSTALLING
    await session.commit()

    # Run deployment
    deployer = UnixBenchDeployer(ssh_pool)

    def progress_callback(msg: str):
        print(f"[{eip}] {msg}")

    deploy_result = await asyncio.to_thread(
        deployer.deploy,
        client,
        instance.target_path,
        force=data.force,
        progress_callback=progress_callback
    )

    # Update instance
    instance.status = deploy_result['status']
    instance.version = deploy_result.get('version')
    instance.os_type = deploy_result.get('os_type')

    if not deploy_result['success']:
        instance.error_message = deploy_result['message']
    else:
        instance.error_message = None

    await session.commit()

    return DeployResponse(
        eip=eip,
        status=deploy_result['status'].value,
        os_type=deploy_result.get('os_type'),
        version=deploy_result.get('version'),
        message=deploy_result['message'],
        success=deploy_result['success']
    )


@router.get("/{eip}/status", response_model=InstanceStatusResponse)
async def get_instance_status(
    eip: str,
    session: AsyncSession = Depends(get_session)
):
    """Get current instance status from database."""
    result = await session.execute(
        select(Instance).where(Instance.eip == eip)
    )
    instance = result.scalar_one_or_none()

    if not instance:
        raise HTTPException(status_code=404, detail="实例不存在")

    return InstanceStatusResponse(
        eip=eip,
        status=instance.status.value if instance.status else InstanceStatus.NOT_INSTALLED.value,
        version=instance.version,
        os_type=instance.os_type,
        target_path=instance.target_path,
        error_message=instance.error_message,
        disk_space_mb=None,
        dependencies_installed=False
    )
