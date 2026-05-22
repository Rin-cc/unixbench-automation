# UnixBench 自动化压测系统

[English](README.md) | [中文](README_CN.md)

English version is available at [README.md](README.md)

---

简体中文版本的说明文档请查看 [README_CN.md](README_CN.md)

## 项目简介

UnixBench 自动化压测系统是一个基于 Web 的性能测试工具，通过 SSH 在远程服务器上自动化部署、执行和分析 UnixBench 性能测试。

UnixBench 是 Linux/Unix 系统下最常用的综合性能测试工具之一，它会测试系统的各个方面性能，包括：

- 整数运算性能
- 浮点运算性能
- 内存读写性能
- 文件系统性能
- 进程创建与调度性能
- 图形处理性能（2D）

## 功能特性

- **智能环境检测**: 自动检测远程服务器的操作系统、CPU核心数、内存、磁盘空间
- **自动化部署**: 自动检测并传输源码、编译 UnixBench（依赖需用户自行安装）
- **实时日志流**: 通过 WebSocket 实时推送测试进度
- **多并发测试**: 支持单核、多核并发测试，自动计算加速比
- **结果解析**: 将测试结果解析为结构化 JSON，按测试类别分类
- **可视化界面**: 提供友好的 Web 界面进行操作
- **SSH 密钥支持**: 支持密码和密钥两种认证方式
- **状态管理**: 实例状态机管理，支持部署、运行中、已完成等状态

## 技术架构

### 后端技术栈

- **FastAPI**: 高性能异步 Web 框架
- **SQLAlchemy + aiosqlite**: 异步数据库操作
- **Paramiko**: Python SSH 客户端库
- **WebSocket**: 实时日志推送
- **Pydantic**: 数据验证和序列化

### 前端技术栈

- **原生 HTML/CSS/JavaScript**: 无需构建工具
- **WebSocket API**: 实时通信
- **Nginx**: 前端服务

### 系统架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                        用户浏览器                                │
└────────────────────────────┬────────────────────────────────────┘
                             │ HTTP / WebSocket
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                      Nginx (端口 80)                            │
│                    ┌─────────────────┐                          │
│   ───────────────▶│   前端静态文件    │                          │
│                    └─────────────────┘                          │
└────────────────────────────┬────────────────────────────────────┘
                             │ Proxy
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                  FastAPI 后端 (端口 8000)                        │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │
│  │ 实例管理  │  │ 任务管理  │  │ 结果查询  │  │ WebSocket │        │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘        │
│       │             │             │             │               │
│       └─────────────┴─────────────┴─────────────┘               │
│                         │                                       │
│       ┌─────────────────┴─────────────────┐                    │
│       ▼                                   ▼                     │
│  ┌──────────────┐               ┌──────────────┐               │
│  │ SSH 连接池   │──────────────▶│ 远程服务器    │               │
│  │ (Paramiko)  │               │ (UnixBench)  │               │
│  └──────────────┘               └──────────────┘               │
└─────────────────────────────────────────────────────────────────┘
```

## 快速开始

### 前置要求

- Docker 和 Docker Compose (推荐)
- 或 Python 3.9+ 和 pip

### 方式一：使用 Docker Compose（推荐）

```bash
# 1. 克隆或下载项目
# 如果你是从 GitHub 克隆，使用:
# git clone https://github.com/your-username/unixbench-automation.git
# cd unixbench-automation

# 2. 启动服务
docker-compose up -d

# 3. 访问 Web 界面
# 打开浏览器访问: http://localhost
```

### 方式二：直接运行

```bash
# 1. 进入后端目录
cd demo/backend

# 2. 创建虚拟环境（推荐）
python -m venv venv
source venv/bin/activate  # Linux/Mac
# 或
venv\Scripts\activate  # Windows

# 3. 安装依赖
pip install -r requirements.txt

# 4. 启动服务
# 从 backend 目录启动
uvicorn app.main:app --host 0.0.0.0 --port 8000

# 5. 访问 Web 界面
http://localhost:8000

# 6. 访问 API 文档 (Swagger UI)
http://localhost:8000/docs
```

**重要提示**: 必须从 `backend/` 目录启动，否则会因为数据库路径问题导致错误。

## 目标机器环境要求

远程服务器（被测服务器）需要满足以下条件：

### 必需依赖

| 组件 | 说明 | 安装命令 (CentOS/RHEL) | 安装命令 (Ubuntu/Debian) |
|------|------|------------------------|--------------------------|
| gcc | C 编译器 | `yum install gcc` | `apt-get install gcc` |
| make | 构建工具 | `yum install make` | `apt-get install make` |
| perl | 运行时解释器 | `yum install perl-core` | `apt-get install perl` |

### 系统要求

- **CPU 架构**: x86_64 / arm64
- **磁盘空间**: ≥ 500MB 可用空间
- **操作系统**: CentOS/RHEL/Rocky/AlmaLinux、Ubuntu、Debian、openEuler
- **网络**: SSH 端口可访问（默认 22）
- **权限**: 需要 sudo 权限用于安装依赖

### 自动检测功能

系统会在部署前自动检测目标机器是否满足环境要求，包括：
- 操作系统类型和版本
- CPU 核心数
- 内存大小
- 磁盘空间
- 必需依赖是否已安装

## 项目结构

```
unixbench-automation/
├── backend/                      # FastAPI 后端服务
│   ├── app/
│   │   ├── api/                 # API 路由
│   │   │   ├── instances.py    # 实例管理 API
│   │   │   ├── tasks.py        # 任务管理 API
│   │   │   └── results.py      # 结果查询 API
│   │   ├── core/                # 核心业务逻辑
│   │   │   ├── ssh_manager.py  # SSH 连接池管理
│   │   │   ├── deployer.py     # UnixBench 部署
│   │   │   ├── executor.py     # 测试执行引擎
│   │   │   ├── parser.py       # 结果解析
│   │   │   └── state_machine.py # 状态机
│   │   ├── models/              # 数据库模型
│   │   │   ├── database.py     # 数据库配置
│   │   │   ├── task.py         # 任务模型
│   │   │   └── instance.py     # 实例模型
│   │   ├── schemas/             # Pydantic 模型
│   │   ├── websocket/           # WebSocket 管理
│   │   │   └── manager.py      # 连接管理器
│   │   ├── config.py           # 配置管理
│   │   ├── dependencies.py     # 依赖注入
│   │   └── main.py             # 应用入口
│   ├── tests/                   # 测试文件
│   ├── Dockerfile              # Docker 构建文件
│   └── requirements.txt        # Python 依赖
│
├── frontend/                    # 前端界面
│   ├── index.html              # 主页面
│   ├── css/
│   │   └── style.css           # 样式文件
│   └── js/
│       └── app.js              # 交互逻辑
│
├── byte-unixbench-master/       # UnixBench 源码 (只读)
├── data/                        # 数据目录 (SQLite)
├── prebuilt/                    # 预编译程序
│   ├── x86_64/                 # x86_64 架构
│   └── arm64/                  # arm64 架构
│
├── docker-compose.yml          # Docker Compose 配置
├── .dockerignore               # Docker 忽略文件
├── .gitignore                  # Git 忽略文件
└── README.md                   # 本说明文档
```

## 使用流程

### 步骤 1: 注册实例

在 Web 界面填写远程服务器的信息：

| 字段 | 说明 |
|------|------|
| EIP/IP Address | 服务器的公网 IP 或弹性 IP |
| SSH Port | SSH 端口（默认 22） |
| Username | SSH 用户名 |
| Password | SSH 密码（或私钥内容） |
| 认证方式 | 密码或密钥 |

### 步骤 2: 检查状态

点击实例卡片上的"检查"按钮，系统将自动检测：

- 目标机器的操作系统类型和版本
- CPU 核心数
- 内存大小
- 磁盘空间
- gcc、make、perl 是否已安装

### 步骤 3: 部署 UnixBench

点击"部署"按钮，系统将自动：

1. 通过 SSH 连接到目标服务器
2. 安装必需的系统依赖（gcc、make、perl）
3. 通过 SFTP 传输 UnixBench 源码
4. 编译 UnixBench
5. 首次运行自动优化编译

### 步骤 4: 创建任务

选择已部署的实例，设置测试参数：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| 并发级别 | 单核/多核测试 | 1（单核） |
| 迭代次数 | 测试重复次数 | 1 |
| 超时时间 | 任务超时时间（秒） | 7200 |

### 步骤 5: 查看结果

测试完成后，可查看：

- 综合得分（INDEX）
- 各项子测试得分
- 单核 vs 多核对比
- 加速比计算

## API 端点

### 实例管理

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/instances` | 注册新实例 |
| GET | `/api/v1/instances` | 获取实例列表 |
| GET | `/api/v1/instances/{eip}` | 获取实例详情 |
| POST | `/api/v1/instances/{eip}/check` | 检查实例状态 |
| POST | `/api/v1/instances/{eip}/deploy` | 部署 UnixBench |
| POST | `/api/v1/instances/{eip}/deploy?force=true` | 强制重新部署 |
| DELETE | `/api/v1/instances/{eip}` | 删除实例 |

### 任务管理

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/v1/tasks` | 创建测试任务 |
| GET | `/api/v1/tasks` | 获取任务列表 |
| GET | `/api/v1/tasks/{task_id}` | 获取任务详情 |
| GET | `/api/v1/tasks/{task_id}/logs/live` | 实时日志流 (SSE) |
| DELETE | `/api/v1/tasks/{task_id}` | 取消任务 |

### 结果查询

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/results/{task_id}` | 获取结构化结果 |
| GET | `/api/v1/results/instance/{eip}/tasks` | 获取实例任务列表 |
| GET | `/api/v1/results/instance/{eip}` | 获取实例最新结果 |

### 健康检查

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/health` | 服务健康检查 |

## 配置说明

### 环境变量

可在 `docker-compose.yml` 中配置：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `LOG_LEVEL` | INFO | 日志级别 (DEBUG/INFO/WARNING/ERROR) |
| `MAX_CONNECTIONS` | 20 | SSH 连接池大小 |
| `CONNECTION_TIMEOUT` | 60 | SSH 连接超时时间（秒） |
| `EXECUTION_TIMEOUT` | 7200 | 测试执行超时时间（秒） |

### 示例配置

```yaml
services:
  backend:
    environment:
      - LOG_LEVEL=DEBUG
      - MAX_CONNECTIONS=30
      - CONNECTION_TIMEOUT=120
      - EXECUTION_TIMEOUT=3600
```

## 状态说明

### 实例状态

| 状态 | 说明 |
|------|------|
| NOT_REGISTERED | 未注册 |
| REGISTERED | 已注册 |
| CHECKING | 检查中 |
| DEPLOYING | 部署中 |
| INSTALLED | 已部署 |
| RUNNING | 测试运行中 |
| ERROR | 错误状态 |

### 任务状态

| 状态 | 说明 |
|------|------|
| PENDING | 等待执行 |
| RUNNING | 执行中 |
| COMPLETED | 已完成 |
| FAILED | 执行失败 |
| CANCELLED | 已取消 |

## 常见问题

### Q: 连接远程服务器失败

A: 请检查：
1. SSH 端口是否正确
2. 用户名和密码/密钥是否正确
3. 防火墙是否放行了 SSH 端口
4. 目标机器是否开启了 SSH 服务

### Q: 部署失败

A: 请检查：
1. 目标机器是否满足环境要求
2. 网络连接是否正常
3. 磁盘空间是否充足
4. 依赖安装是否需要手动确认

### Q: 测试执行超时

A: 可通过以下方式解决：
1. 增加 `EXECUTION_TIMEOUT` 配置值
2. 减少并发级别
3. 检查目标机器性能

### Q: 如何查看实时日志

A: 在任务详情页面，系统会通过 WebSocket 实时推送日志，也可通过 API `/api/v1/tasks/{task_id}/logs/live` 获取。

## 开发指南

### 本地开发

```bash
# 安装后端依赖
cd backend
pip install -r requirements.txt

# 启动开发服务器（从项目根目录）
uvicorn backend.app.main:app --reload --port 8000

# 运行测试
cd backend
pytest -v
```

### 运行特定测试

```bash
# 测试 arm64 部署
pytest tests/test_arm64_deployment.py -v

# 测试源码部署完整流程
pytest tests/test_source_mode_full.py -v
```

### 代码规范

- 使用 Python 3.9+ 类型注解
- 使用 Pydantic 进行数据验证
- 使用 async/await 异步编程
- 遵循 Black 代码格式化

## 贡献指南

欢迎提交 Pull Request！请确保：

1. 代码通过所有测试
2. 遵循现有代码风格
3. 更新相关文档
4. 添加必要的测试用例

## 许可证

本项目基于 MIT 许可证开源，详见 [LICENSE](LICENSE) 文件。

## 致谢

- [UnixBench](https://github.com/kdlucas/byte-unixbench) - 性能测试工具
- [Paramiko](https://www.paramiko.org/) - SSH 库
- [FastAPI](https://fastapi.tiangolo.com/) - Web 框架

## 联系方式

如有问题，请提交 Issue 或联系维护者。
