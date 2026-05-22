# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

UnixBench 自动化压测系统 - 一个基于 Web 的工具，通过 SSH 在远程服务器上自动化部署、执行和分析 UnixBench 性能测试。

## 常用命令

### 开发环境

```bash
# 安装后端依赖
cd backend && pip install -r requirements.txt

# 启动开发服务器（在项目根目录运行）
uvicorn backend.app.main:app --reload --port 8000

# 访问 API: http://localhost:8000
# API 文档: http://localhost:8000/docs
```

### Docker 部署

```bash
# 使用 Docker Compose 构建并运行
docker-compose up -d

# 访问 Web 界面: http://localhost
```

### 测试

```bash
# 运行所有测试
cd backend && pytest

# 运行指定测试文件
cd backend && pytest tests/test_arm64_deployment.py -v
```

## 架构说明

### 后端 (FastAPI)

**入口文件**: [backend/app/main.py](backend/app/main.py) - FastAPI 应用，启动时初始化：
- SSH 连接池 (`SSHConnectionPool`)
- WebSocket 管理器 (`ConnectionManager`)
- 实例状态管理器 (`InstanceStateManager`)

**核心模块** ([backend/app/core/](backend/app/core/)):
- `ssh_manager.py` - 基于 paramiko 的线程安全 SSH 连接池，支持流式输出、SFTP 文件传输
- `deployer.py` - UnixBench 源码部署，首次运行时自动编译
- `executor.py` - 基准测试执行引擎，通过 WebSocket 实时推送日志
- `parser.py` - 解析 UnixBench 输出为结构化 JSON，按测试类别分类
- `state_machine.py` - 实例状态转换：`NOT_INSTALLED → INSTALLING → INSTALLED → RUNNING`

**API 路由** ([backend/app/api/](backend/app/api/)):
- `instances.py` - 实例注册、状态检查、部署、删除
- `tasks.py` - 任务创建、取消、WebSocket 日志 `/ws/{task_id}`
- `results.py` - 结构化结果查询，支持多并发级别

**数据库**: SQLite + aiosqlite（异步），位于 `data/unixbench.db`

### 前端

位于 [frontend/](frontend/) 的静态文件 - 原生 JavaScript，通过 WebSocket 实现实时日志。

### 数据流程

1. 注册实例（IP、SSH 凭证）→ 存入数据库
2. 部署 UnixBench → 传输源码到目标机器
3. 创建任务 → 后台执行，首次运行时自动编译
4. 日志通过 WebSocket 轮询推送 (`/tasks/{task_id}/logs/live`)
5. 结果解析并存储，包含多并发分数

## 目标机器环境要求

**必需依赖**：
- `gcc` - C 编译器
- `make` - 构建工具
- `perl` - 运行时解释器（需包含 Time::HiRes、POSIX 等核心模块）

**安装命令**：
```bash
# CentOS/RHEL
yum install gcc make perl-core

# Ubuntu/Debian
apt-get install gcc make perl
```

**系统要求**：
- 架构：x86_64 / arm64
- 磁盘空间：≥ 500MB
- 操作系统：CentOS/RHEL/Rocky/AlmaLinux、Ubuntu、Debian、openEuler

## 配置说明

环境变量（见 `docker-compose.yml` 或 `backend/app/config.py`）：
- `LOG_LEVEL` - 日志级别
- `MAX_CONNECTIONS` - SSH 连接池大小（默认: 20）
- `CONNECTION_TIMEOUT` - SSH 连接超时秒数（默认: 60）
- `EXECUTION_TIMEOUT` - 基准测试超时秒数（默认: 7200，即 2 小时）

## UnixBench 源码

位于 [byte-unixbench-master/](byte-unixbench-master/) - 以只读方式挂载到容器中。
