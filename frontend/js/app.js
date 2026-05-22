/**
 * UnixBench Automation Frontend Application
 * Enhanced with loading states, better feedback, and auto-refresh
 */

// API Base URL
const API_BASE = '/api/v1';

// State
let instances = [];
let tasks = [];
let wsConnection = null;
let currentTaskId = null;
let loadingStates = {
    instances: false,
    tasks: false,
    deploy: {},
    check: {},
    delete: {},
    taskCreate: false,
    cancel: {}
};

// Pagination state
let paginationState = {
    currentPage: 1,
    pageSize: 10,
    totalCount: 0,
    totalPages: 0
};

// Filter state
let filterState = {
    status: '',
    instance: '',
    timeStart: '',
    timeEnd: ''
};

// Drawer state
let drawerTaskId = null;
let drawerLogPollInterval = null;

// DOM Elements
document.addEventListener('DOMContentLoaded', () => {
    initNavigation();
    initForms();
    loadData();
    addButtonClickFeedback();
});

// Navigation
function switchToTaskList() {
    // 1. 关闭模态框
    closeTaskCreatedModal();

    // 2. 切换到任务列表页签
    document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
    document.querySelector('[data-tab="task-list"]').classList.add('active');
    document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
    document.getElementById('task-list-tab').classList.add('active');

    // 3. 刷新任务列表
    paginationState.currentPage = 1;
    loadTasks();
}

function openTaskCreatedModal(taskId) {
    const modal = document.getElementById('task-created-modal');
    document.getElementById('modal-task-id').textContent = taskId;
    modal.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
}

function closeTaskCreatedModal() {
    const modal = document.getElementById('task-created-modal');
    modal.classList.add('hidden');
    document.body.style.overflow = '';
}

function confirmJumpToTaskList() {
    switchToTaskList();
}

function initNavigation() {
    const navBtns = document.querySelectorAll('.nav-btn');
    navBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            navBtns.forEach(b => b.classList.remove('active'));
            btn.classList.add('active');

            const tabId = btn.dataset.tab;
            document.querySelectorAll('.tab-content').forEach(tab => {
                tab.classList.remove('active');
            });
            document.getElementById(`${tabId}-tab`).classList.add('active');
        });
    });
}

// Forms
function initForms() {
    // Auth type toggle
    const authType = document.getElementById('auth_type');
    authType.addEventListener('change', () => {
        const passwordGroup = document.getElementById('password-group');
        const keyfileGroup = document.getElementById('keyfile-group');

        if (authType.value === 'password') {
            passwordGroup.classList.remove('hidden');
            keyfileGroup.classList.add('hidden');
        } else {
            passwordGroup.classList.add('hidden');
            keyfileGroup.classList.remove('hidden');
        }
    });

    // Instance form
    document.getElementById('instance-form').addEventListener('submit', handleCreateInstance);

    // Task form
    document.getElementById('task-form').addEventListener('submit', handleCreateTask);

    // Task instance selection - show hardware info
    document.getElementById('task_instance').addEventListener('change', handleInstanceSelectChange);

    // Refresh buttons
    document.getElementById('refresh-instances').addEventListener('click', () => {
        showNotification('正在刷新实例列表...', 'info');
        loadInstances();
    });
    document.getElementById('refresh-tasks').addEventListener('click', () => {
        showNotification('正在刷新任务列表...', 'info');
        paginationState.currentPage = 1;
        loadTasks();
    });

    // Initialize pagination controls
    initPaginationControls();

    // Initialize filters
    initFilters();

    // Results flow
    document.getElementById('load-tasks').addEventListener('click', handleLoadTasks);
    document.getElementById('back-to-tasks').addEventListener('click', handleBackToTasks);
    document.getElementById('export-report').addEventListener('click', exportReport);

    // Password visibility toggle
    document.getElementById('toggle-password').addEventListener('click', () => {
        const passwordInput = document.getElementById('password');
        const toggleBtn = document.getElementById('toggle-password');
        if (passwordInput.type === 'password') {
            passwordInput.type = 'text';
            toggleBtn.textContent = '🙈';
        } else {
            passwordInput.type = 'password';
            toggleBtn.textContent = '👁';
        }
    });
}

// API Functions
async function apiCall(endpoint, method = 'GET', data = null, options = {}) {
    const { silent = false } = options;

    const fetchOptions = {
        method,
        headers: {
            'Content-Type': 'application/json'
        }
    };

    if (data) {
        fetchOptions.body = JSON.stringify(data);
    }

    const response = await fetch(`${API_BASE}${endpoint}`, fetchOptions);

    if (!response.ok) {
        const error = await response.json().catch(() => ({ detail: 'Unknown error' }));
        throw new Error(error.detail || 'Request failed');
    }

    if (response.status === 204) {
        return null;
    }

    return response.json();
}

// Button loading state management
function setButtonLoading(key, isLoading) {
    // Use loadingStates as the source of truth, not dataset
    const btn = document.querySelector(`[data-loading-key="${key}"]`);
    if (!btn) return;

    if (isLoading) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner"></span> 处理中...';
        btn.classList.add('btn-loading');
    } else {
        btn.disabled = false;
        btn.classList.remove('btn-loading');
        // Re-render the table to ensure consistent state
        // The button text will be set correctly by renderInstancesTable/renderTasksTable
    }
}

// Add visual feedback for button clicks
function addButtonClickFeedback() {
    document.querySelectorAll('.btn').forEach(btn => {
        btn.addEventListener('mousedown', () => {
            if (!btn.disabled) {
                btn.classList.add('btn-pressed');
            }
        });
        btn.addEventListener('mouseup', () => {
            btn.classList.remove('btn-pressed');
        });
        btn.addEventListener('mouseleave', () => {
            btn.classList.remove('btn-pressed');
        });
    });
}

// Load Data
async function loadData() {
    await Promise.all([loadInstances(), loadTasks()]);
}

async function loadInstances() {
    const tbody = document.getElementById('instances-table');

    if (loadingStates.instances) return;
    loadingStates.instances = true;

    try {
        instances = await apiCall('/instances', 'GET', null, { silent: true });
        renderInstancesTable();
        updateInstanceSelects();
    } catch (error) {
        tbody.innerHTML = `<tr><td colspan="6" class="text-center" style="color:red">加载失败: ${error.message}</td></tr>`;
        showNotification('加载实例失败: ' + error.message, 'error');
    } finally {
        loadingStates.instances = false;
    }
}

async function loadTasks() {
    const tbody = document.getElementById('tasks-table');

    if (loadingStates.tasks) return;
    loadingStates.tasks = true;

    try {
        // Build pagination params
        const offset = (paginationState.currentPage - 1) * paginationState.pageSize;
        const limit = paginationState.pageSize;

        // Build filter params
        const params = new URLSearchParams({
            limit: limit.toString(),
            offset: offset.toString()
        });

        if (filterState.status) {
            params.append('status', filterState.status);
        }
        if (filterState.instance) {
            params.append('instance_eip', filterState.instance);
        }
        if (filterState.timeStart) {
            params.append('start_time', filterState.timeStart);
        }
        if (filterState.timeEnd) {
            params.append('end_time', filterState.timeEnd);
        }

        const result = await apiCall(`/tasks?${params.toString()}`, 'GET', null, { silent: true });
        tasks = result.tasks || [];

        // Update pagination state
        paginationState.totalCount = result.total || 0;
        paginationState.totalPages = Math.ceil(paginationState.totalCount / paginationState.pageSize);

        renderTasksTable();
        renderPagination();
        updateFilterInstances();
    } catch (error) {
        tbody.innerHTML = `<tr><td colspan="7" class="text-center" style="color:red">加载失败: ${error.message}</td></tr>`;
        showNotification('加载任务失败: ' + error.message, 'error');
    } finally {
        loadingStates.tasks = false;
    }
}

// Render Tables
function renderInstancesTable() {
    const tbody = document.getElementById('instances-table');

    if (instances.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center">暂无实例</td></tr>';
        return;
    }

    tbody.innerHTML = instances.map(instance => {
        const isChecking = loadingStates.check[instance.eip];
        const isDeploying = loadingStates.deploy[instance.eip];
        const isDeleting = loadingStates.delete[instance.eip];
        const isInstalling = instance.status === 'INSTALLING';
        const isLoading = isChecking || isDeploying || isDeleting;

        return `
        <tr>
            <td>${instance.eip}</td>
            <td><span class="status-badge status-${instance.status.toLowerCase().replace('_', '-')}">${formatStatus(instance.status)}</span></td>
            <td>${instance.os_type || '--'}</td>
            <td>${instance.version || '--'}</td>
            <td>${formatDateTime(instance.last_check)}</td>
            <td>
                <button class="btn btn-sm btn-primary"
                    data-loading-key="check-${instance.eip}"
                    onclick="checkInstance('${instance.eip}')"
                    ${isLoading || isInstalling ? 'disabled' : ''}>
                    ${isChecking ? '检查中...' : '检查'}
                </button>
                <button class="btn btn-sm btn-success"
                    data-loading-key="deploy-${instance.eip}"
                    onclick="deployInstance('${instance.eip}')"
                    ${isLoading || isInstalling ? 'disabled' : ''}>
                    ${isDeploying ? '部署中...' : '部署'}
                </button>
                <button class="btn btn-sm btn-danger"
                    data-loading-key="delete-${instance.eip}"
                    onclick="deleteInstance('${instance.eip}')"
                    ${isLoading || isInstalling ? 'disabled' : ''}>
                    ${isDeleting ? '删除中...' : '删除'}
                </button>
            </td>
        </tr>
    `}).join('');
}

function renderTasksTable() {
    const tbody = document.getElementById('tasks-table');

    if (tasks.length === 0) {
        tbody.innerHTML = '<tr><td colspan="7" class="text-center">暂无任务</td></tr>';
        return;
    }

    tbody.innerHTML = tasks.map(task => {
        // Calculate duration - UTC timestamps from backend
        let duration = '--';
        const status = task.status.toLowerCase();

        if (task.started_at) {
            // Parse UTC timestamp - add 'Z' if not present
            let startStr = task.started_at;
            if (!startStr.endsWith('Z') && !startStr.includes('+')) {
                startStr += 'Z';
            }
            const startTime = new Date(startStr);
            let endTime = null;

            if (task.completed_at) {
                let endStr = task.completed_at;
                if (!endStr.endsWith('Z') && !endStr.includes('+')) {
                    endStr += 'Z';
                }
                endTime = new Date(endStr);
            } else if (status === 'running') {
                endTime = new Date();
            }

            if (endTime) {
                const seconds = (endTime - startTime) / 1000;
                if (seconds >= 0) {
                    duration = formatDuration(seconds);
                    if (status === 'running') {
                        duration += ' (运行中)';
                    }
                } else {
                    // If negative, show "刚刚开始"
                    duration = status === 'running' ? '刚刚开始' : '--';
                }
            }
        }

        // Button logic based on status
        const canViewLog = ['running', 'completed', 'failed', 'cancelled'].includes(status);
        const isRunning = status === 'running';
        const isCompleted = status === 'completed';
        const isFailed = status === 'failed';
        const isCancelling = loadingStates.cancel[task.task_id];

        // Score display
        let scoreDisplay = '--';
        if (isCompleted && task.summary_score) {
            scoreDisplay = `<span class="score-preview">${task.summary_score.toFixed(1)}</span>`;
        }

        return `
        <tr>
            <td><code>${task.task_id.substring(0, 8)}...</code></td>
            <td>${task.instance_eip}</td>
            <td><span class="status-badge status-${status}">${formatStatus(task.status)}</span></td>
            <td>${duration}</td>
            <td>${scoreDisplay}</td>
            <td>${formatDateTime(task.created_at)}</td>
            <td class="action-buttons">
                <button class="btn btn-sm btn-primary"
                    onclick="openLogDrawer('${task.task_id}', '${status}')"
                    ${canViewLog ? '' : 'disabled'}>
                    日志
                </button>
                ${(isCompleted || isFailed) ? `
                    <button class="btn btn-sm btn-success"
                        onclick="viewTaskResultDirect('${task.task_id}')">
                        结果
                    </button>
                ` : ''}
                ${isRunning ? `
                    <button class="btn btn-sm btn-danger"
                        data-loading-key="cancel-${task.task_id}"
                        onclick="cancelTask('${task.task_id}')"
                        ${isCancelling ? 'disabled' : ''}>
                        ${isCancelling ? '取消中...' : '取消'}
                    </button>
                ` : ''}
            </td>
        </tr>
        `;
    }).join('');
}

// Instance Actions
async function handleCreateInstance(e) {
    e.preventDefault();

    const formData = new FormData(e.target);
    const data = {
        eip: formData.get('eip'),
        username: formData.get('username'),
        auth_type: formData.get('auth_type'),
        port: parseInt(formData.get('port')),
        target_path: formData.get('target_path')
    };

    if (data.auth_type === 'password') {
        data.password = formData.get('password');
    } else {
        data.key_file = formData.get('key_file');
    }

    const submitBtn = e.target.querySelector('button[type="submit"]');
    const originalText = submitBtn.innerHTML;

    try {
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="spinner"></span> 注册中...';

        await apiCall('/instances', 'POST', data, { silent: true });
        showNotification('实例注册成功', 'success');
        e.target.reset();

        // Auto refresh after success
        await loadInstances();
    } catch (error) {
        showNotification('注册失败: ' + error.message, 'error');
    } finally {
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalText;
    }
}

async function checkInstance(eip) {
    const key = `check-${eip}`;

    if (loadingStates.check[eip]) return;
    loadingStates.check[eip] = true;

    // Re-render to show loading state immediately
    renderInstancesTable();

    try {
        showNotification('正在检查实例状态...', 'info');

        const result = await apiCall(`/instances/${eip}/check`, 'POST', null, { silent: true });
        showNotification(`状态: ${formatStatus(result.status)}`, 'success');
    } catch (error) {
        showNotification('检查失败: ' + error.message, 'error');
    } finally {
        loadingStates.check[eip] = false;
        // Re-render to show final state
        await loadInstances();
    }
}

async function deployInstance(eip) {
    // 检查实例状态，如果已安装则询问是否强制重新部署
    const instance = instances.find(i => i.eip === eip);
    let force = false;

    if (instance && instance.status === 'INSTALLED') {
        if (!confirm('该实例已部署 UnixBench。\n\n点击"确定"强制重新部署（会删除旧文件）\n点击"取消"跳过')) {
            return;
        }
        force = true;
    }

    const key = `deploy-${eip}`;

    if (loadingStates.deploy[eip]) return;
    loadingStates.deploy[eip] = true;

    // Re-render to show loading state immediately
    renderInstancesTable();

    try {
        showNotification('正在部署 UnixBench...', 'info');

        const result = await apiCall(`/instances/${eip}/deploy`, 'POST', { force: force }, { silent: true });

        if (result.success) {
            showNotification(result.message || '部署成功', 'success');
        } else {
            showNotification(result.message || '部署失败', 'error');
        }
    } catch (error) {
        showNotification('部署失败: ' + error.message, 'error');
    } finally {
        loadingStates.deploy[eip] = false;
        // Re-render to show final state
        await loadInstances();
    }
}

async function deleteInstance(eip) {
    if (!confirm('确定要删除此实例吗？')) return;

    const key = `delete-${eip}`;

    if (loadingStates.delete[eip]) return;
    loadingStates.delete[eip] = true;

    // Re-render to show loading state immediately
    renderInstancesTable();

    try {
        showNotification('正在删除实例...', 'info');

        await apiCall(`/instances/${eip}`, 'DELETE', null, { silent: true });
        showNotification('实例已删除', 'success');
    } catch (error) {
        showNotification('删除失败: ' + error.message, 'error');
    } finally {
        loadingStates.delete[eip] = false;
        // Re-render to show final state
        await loadInstances();
    }
}

// Task Actions
async function handleCreateTask(e) {
    e.preventDefault();

    const formData = new FormData(e.target);
    const concurrencyStr = formData.get('concurrency');
    const concurrency = concurrencyStr ? concurrencyStr.split(',').map(s => parseInt(s.trim())) : null;

    const data = {
        instance_eip: formData.get('instance_eip'),
        iterations: parseInt(formData.get('iterations')),
        concurrency: concurrency
    };

    const submitBtn = e.target.querySelector('button[type="submit"]');
    const originalText = submitBtn.innerHTML;

    try {
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="spinner"></span> 创建中...';

        const result = await apiCall('/tasks', 'POST', data, { silent: true });
        const taskId = result.task_id;
        showNotification('任务已创建！', 'success');
        e.target.reset();

        // Hide hardware info after form reset
        document.getElementById('instance-hardware-info').style.display = 'none';

        // Show modal dialog
        openTaskCreatedModal(taskId);
    } catch (error) {
        showNotification('创建失败: ' + error.message, 'error');
    } finally {
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalText;
    }
}

// Instance selection in task form - show hardware info
function handleInstanceSelectChange(e) {
    const selectedEip = e.target.value;
    const hardwareInfoDiv = document.getElementById('instance-hardware-info');

    if (!selectedEip) {
        hardwareInfoDiv.style.display = 'none';
        return;
    }

    const instance = instances.find(i => i.eip === selectedEip);
    if (instance) {
        // Update hardware info display
        document.getElementById('hw-cpu-cores').textContent = instance.cpu_cores || '-';
        document.getElementById('hw-cpu-model').textContent = instance.cpu_model || '-';
        document.getElementById('hw-memory').textContent = instance.memory_total || '-';
        document.getElementById('hw-os').textContent = instance.os_type || '-';
        hardwareInfoDiv.style.display = 'block';
    } else {
        hardwareInfoDiv.style.display = 'none';
    }
}

async function cancelTask(taskId) {
    if (!confirm('确定要取消此任务吗？')) return;

    const key = `cancel-${taskId}`;

    if (loadingStates.cancel[taskId]) return;
    loadingStates.cancel[taskId] = true;

    // Re-render to show loading state immediately
    renderTasksTable();

    try {
        showNotification('正在取消任务...', 'info');

        await apiCall(`/tasks/${taskId}`, 'DELETE', null, { silent: true });
        showNotification('任务已取消', 'success');
    } catch (error) {
        showNotification('取消失败: ' + error.message, 'error');
    } finally {
        loadingStates.cancel[taskId] = false;
        // Re-render to show final state
        await loadTasks();
    }
}

// Results
let currentResultInstance = null;

async function handleLoadTasks() {
    const instanceEip = document.getElementById('result-instance').value;
    if (!instanceEip) {
        showNotification('请选择实例', 'error');
        return;
    }

    currentResultInstance = instanceEip;

    const btn = document.getElementById('load-tasks');
    const originalText = btn.innerHTML;

    try {
        btn.disabled = true;
        btn.innerHTML = '加载中...';

        const result = await apiCall(`/results/instance/${instanceEip}/tasks`, 'GET', null, { silent: true });

        // Show task list section
        document.getElementById('task-list-section').style.display = 'block';
        document.getElementById('result-section').style.display = 'none';

        // Render task list
        renderTaskList(result.tasks);
    } catch (error) {
        showNotification('加载任务列表失败: ' + error.message, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = originalText;
    }
}

function renderTaskList(tasks) {
    const tbody = document.getElementById('completed-tasks-table');

    if (!tasks || tasks.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center">该实例暂无已完成的测试任务</td></tr>';
        return;
    }

    tbody.innerHTML = tasks.map(task => `
        <tr>
            <td><code>${task.task_id.substring(0, 8)}...</code></td>
            <td>${task.completed_at ? new Date(task.completed_at).toLocaleString() : '-'}</td>
            <td>${task.duration_seconds ? formatDuration(task.duration_seconds) : '-'}</td>
            <td>${Array.isArray(task.concurrency) ? task.concurrency.join(', ') : (task.concurrency || '-')}</td>
            <td class="score-value">${task.summary_score ? task.summary_score.toFixed(1) : '-'}</td>
            <td>
                <button class="btn btn-sm btn-primary" onclick="viewTaskResult('${task.task_id}')">查看结果</button>
            </td>
        </tr>
    `).join('');
}

function formatDuration(seconds) {
    if (seconds < 60) {
        return `${Math.round(seconds)}秒`;
    } else if (seconds < 3600) {
        const mins = Math.floor(seconds / 60);
        const secs = Math.round(seconds % 60);
        return `${mins}分${secs}秒`;
    } else {
        const hours = Math.floor(seconds / 3600);
        const mins = Math.floor((seconds % 3600) / 60);
        return `${hours}小时${mins}分`;
    }
}

async function viewTaskResult(taskId) {
    currentResultTaskId = taskId;
    try {
        const result = await apiCall(`/results/${taskId}`);

        if (!result.last_test_result || !result.last_test_result.concurrency_results) {
            showNotification('该任务暂无有效结果', 'error');
            return;
        }

        // Hide task list, show result
        document.getElementById('task-list-section').style.display = 'none';
        document.getElementById('result-section').style.display = 'block';

        displayResults(result);
    } catch (error) {
        showNotification('获取结果失败: ' + error.message, 'error');
    }
}

// View task result directly from tasks table (navigate to results tab)
async function viewTaskResultDirect(taskId) {
    currentResultTaskId = taskId;
    // Switch to results tab
    document.querySelectorAll('.nav-btn').forEach(btn => {
        btn.classList.remove('active');
        if (btn.dataset.tab === 'results') {
            btn.classList.add('active');
        }
    });
    document.querySelectorAll('.tab-content').forEach(tab => {
        tab.classList.remove('active');
    });
    document.getElementById('results-tab').classList.add('active');

    // Show loading
    document.getElementById('task-list-section').style.display = 'none';
    document.getElementById('result-section').style.display = 'block';
    document.getElementById('system-info').innerHTML = '<p class="text-center">加载中...</p>';
    document.getElementById('score-overview').innerHTML = '<p class="text-center">加载中...</p>';
    document.getElementById('test-details').innerHTML = '<p class="text-center">加载中...</p>';

    try {
        const result = await apiCall(`/results/${taskId}`);

        if (!result.last_test_result || !result.last_test_result.concurrency_results) {
            showNotification('该任务暂无有效结果', 'error');
            document.getElementById('score-overview').innerHTML = '<p class="text-center">暂无结果数据</p>';
            return;
        }

        displayResults(result);
        showNotification('结果加载成功', 'success');
    } catch (error) {
        showNotification('获取结果失败: ' + error.message, 'error');
        document.getElementById('score-overview').innerHTML = `<p class="text-center" style="color:red">加载失败: ${error.message}</p>`;
    }
}

function handleBackToTasks() {
    document.getElementById('result-section').style.display = 'none';

    // If we have a current result instance, show task list, otherwise show initial state
    if (currentResultInstance) {
        document.getElementById('task-list-section').style.display = 'block';
    } else {
        // Came from direct link, reset to initial state
        document.getElementById('task-list-section').style.display = 'none';
    }
}

function displayResults(result) {
    const testResult = result.last_test_result;

    // Render System Info
    renderSystemInfo(testResult.system_info);

    // Check if we have new format with concurrency_results
    if (testResult.concurrency_results && testResult.concurrency_results.length > 0) {
        // New format - render properly
        renderScoreOverview(testResult.concurrency_results);
        renderTestDetails(testResult.concurrency_results);
    } else if (testResult.dimensions && Object.keys(testResult.dimensions).length > 0) {
        // Old format - render with dimensions directly
        renderOldFormatResults(testResult);
    } else {
        document.getElementById('score-overview').innerHTML = '<p class="text-center">暂无测试结果</p>';
        document.getElementById('test-details').innerHTML = '<p class="text-center">暂无测试详情</p>';
    }
}

function renderOldFormatResults(testResult) {
    // Old format only has single-core results
    const dimensions = testResult.dimensions;

    // Calculate summary from the index values (geometric mean approximation)
    let allScores = [];
    for (const category of Object.values(dimensions)) {
        for (const score of Object.values(category)) {
            if (typeof score === 'number' && score > 0) {
                allScores.push(score);
            }
        }
    }

    // Calculate geometric mean for summary
    let summary = 0;
    if (allScores.length > 0) {
        const logSum = allScores.reduce((sum, s) => sum + Math.log(s), 0);
        summary = Math.exp(logSum / allScores.length);
    }

    // Render score overview (single core only)
    const scoreContainer = document.getElementById('score-overview');
    scoreContainer.innerHTML = `
        <div class="score-card">
            <div class="label">单核得分</div>
            <div class="value">${summary.toFixed(1)}</div>
            <div class="unit">Index Score</div>
        </div>
        <div class="score-card" style="background: #94a3b8;">
            <div class="label">提示</div>
            <div class="value" style="font-size: 14px;">历史数据格式</div>
            <div class="unit">重新测试可查看多核结果</div>
        </div>
    `;

    // Render test details with descriptions
    renderDimensionsWithDescriptions(dimensions);
}

function renderDimensionsWithDescriptions(dimensions) {
    const container = document.getElementById('test-details');

    // Test descriptions
    const testInfo = {
        'dhrystone': { name: 'Dhrystone 2', desc: '整数运算性能测试，测量处理器的整数处理能力', unit: '指数' },
        'whetstone': { name: 'Whetstone', desc: '浮点运算性能测试，测量处理器的浮点计算能力', unit: '指数' },
        'file_copy_1024': { name: 'File Copy 1024', desc: '文件拷贝测试（1024字节缓冲区），测量中等块IO吞吐量', unit: '指数' },
        'file_copy_256': { name: 'File Copy 256', desc: '文件拷贝测试（256字节缓冲区），测量小块IO吞吐量', unit: '指数' },
        'file_copy_4096': { name: 'File Copy 4096', desc: '文件拷贝测试（4096字节缓冲区），测量大块IO吞吐量', unit: '指数' },
        'execl': { name: 'Execl Throughput', desc: '进程创建性能测试，测量系统创建新进程的能力', unit: '指数' },
        'pipe': { name: 'Pipe Throughput', desc: '管道吞吐量测试，测量进程间通信效率', unit: '指数' },
        'context_switch': { name: 'Context Switching', desc: '上下文切换测试，测量进程切换的开销', unit: '指数' },
        'process_creation': { name: 'Process Creation', desc: '进程创建测试，测量系统派生新进程的能力', unit: '指数' },
        'syscall': { name: 'System Call', desc: '系统调用开销测试，测量系统调用的效率', unit: '指数' }
    };

    const categoryNames = {
        'computing': '计算性能',
        'io_throughput': 'IO吞吐量',
        'system_scheduling': '系统调度'
    };

    const categoryOrder = ['computing', 'io_throughput', 'system_scheduling'];

    let html = '';

    for (const category of categoryOrder) {
        if (!dimensions[category]) continue;

        const tests = dimensions[category];
        const catName = categoryNames[category] || category;

        html += `
            <div class="category-section">
                <div class="category-title ${category}">${catName}</div>
                <table class="test-table">
                    <thead>
                        <tr>
                            <th style="width: 30%">测试项</th>
                            <th style="width: 45%">说明</th>
                            <th style="width: 25%; text-align: right">得分</th>
                        </tr>
                    </thead>
                    <tbody>
        `;

        for (const [testName, score] of Object.entries(tests)) {
            const info = testInfo[testName] || { name: testName, desc: '', unit: '' };
            html += `
                <tr>
                    <td><strong>${info.name}</strong></td>
                    <td style="font-size: 13px; color: #666;">${info.desc}</td>
                    <td class="score-value" style="text-align: right; font-size: 18px;">${typeof score === 'number' ? score.toFixed(1) : score}</td>
                </tr>
            `;
        }

        html += `
                    </tbody>
                </table>
            </div>
        `;
    }

    container.innerHTML = html;
}

// ============================================
// Pagination Functions
// ============================================
function renderPagination() {
    const { currentPage, totalPages, totalCount } = paginationState;

    // Update info display
    document.getElementById('total-count').textContent = totalCount;
    document.getElementById('current-page').textContent = currentPage;
    document.getElementById('total-pages').textContent = totalPages || 1;
    document.getElementById('page-input').value = currentPage;
    document.getElementById('page-input').max = totalPages || 1;

    // Update task count badge
    document.getElementById('task-count-badge').textContent = `(${totalCount})`;

    // Update button states
    const isFirstPage = currentPage <= 1;
    const isLastPage = currentPage >= totalPages || totalPages === 0;

    document.getElementById('page-first').disabled = isFirstPage;
    document.getElementById('page-prev').disabled = isFirstPage;
    document.getElementById('page-next').disabled = isLastPage;
    document.getElementById('page-last').disabled = isLastPage;
}

function goToPage(page) {
    const { totalPages } = paginationState;
    const targetPage = Math.max(1, Math.min(page, totalPages || 1));

    if (targetPage !== paginationState.currentPage) {
        paginationState.currentPage = targetPage;
        loadTasks();
    }
}

function initPaginationControls() {
    document.getElementById('page-first').addEventListener('click', () => goToPage(1));
    document.getElementById('page-prev').addEventListener('click', () => goToPage(paginationState.currentPage - 1));
    document.getElementById('page-next').addEventListener('click', () => goToPage(paginationState.currentPage + 1));
    document.getElementById('page-last').addEventListener('click', () => goToPage(paginationState.totalPages));

    document.getElementById('page-input').addEventListener('change', (e) => {
        const page = parseInt(e.target.value);
        if (!isNaN(page)) {
            goToPage(page);
        }
    });
}

// ============================================
// Filter Functions
// ============================================
function initFilters() {
    document.getElementById('apply-filters').addEventListener('click', applyFilters);
    document.getElementById('reset-filters').addEventListener('click', resetFilters);
}

function applyFilters() {
    filterState.status = document.getElementById('filter-status').value;
    filterState.instance = document.getElementById('filter-instance').value;
    filterState.timeStart = document.getElementById('filter-time-start').value;
    filterState.timeEnd = document.getElementById('filter-time-end').value;

    paginationState.currentPage = 1;
    loadTasks();
}

function resetFilters() {
    document.getElementById('filter-status').value = '';
    document.getElementById('filter-instance').value = '';
    document.getElementById('filter-time-start').value = '';
    document.getElementById('filter-time-end').value = '';

    filterState = { status: '', instance: '', timeStart: '', timeEnd: '' };
    paginationState.currentPage = 1;
    loadTasks();
}

function updateFilterInstances() {
    const select = document.getElementById('filter-instance');
    const currentValue = select.value;

    select.innerHTML = '<option value="">全部实例</option>';

    const instanceSet = new Set(instances.map(i => i.eip));
    instanceSet.forEach(eip => {
        const option = document.createElement('option');
        option.value = eip;
        option.textContent = eip;
        select.appendChild(option);
    });

    select.value = currentValue;
}

// ============================================
// Drawer Functions
// ============================================
function openLogDrawer(taskId, status = '') {
    drawerTaskId = taskId;

    const drawer = document.getElementById('log-drawer');
    drawer.classList.remove('hidden');
    document.body.style.overflow = 'hidden';

    document.getElementById('drawer-task-id').textContent = taskId.substring(0, 8) + '...';
    document.getElementById('drawer-log-output').textContent = '正在加载日志...';

    // Only show download button for completed tasks
    const downloadBtn = document.getElementById('download-log-btn');
    if (downloadBtn) {
        downloadBtn.style.display = (status === 'completed') ? '' : 'none';
    }

    if (drawerLogPollInterval) {
        clearInterval(drawerLogPollInterval);
    }

    fetchDrawerLogs(taskId);
    drawerLogPollInterval = setInterval(() => fetchDrawerLogs(taskId), 2000);
}

function closeLogDrawer() {
    const drawer = document.getElementById('log-drawer');
    drawer.classList.add('hidden');
    document.body.style.overflow = '';

    if (drawerLogPollInterval) {
        clearInterval(drawerLogPollInterval);
        drawerLogPollInterval = null;
    }

    drawerTaskId = null;
    loadTasks();
}

function downloadLog() {
    if (!drawerTaskId) return;
    window.open(`${API_BASE}/results/${drawerTaskId}/download/log`, '_blank');
}

let currentResultTaskId = null;

function exportReport() {
    if (!currentResultTaskId) return;
    window.open(`${API_BASE}/results/${currentResultTaskId}/download/report`, '_blank');
}

async function fetchDrawerLogs(taskId) {
    try {
        const logResponse = await fetch(`${API_BASE}/tasks/${taskId}/logs/live`);
        const logData = await logResponse.json();

        const logOutput = document.getElementById('drawer-log-output');
        logOutput.textContent = logData.log_content || '暂无日志';
        logOutput.scrollTop = logOutput.scrollHeight;

        const taskResponse = await fetch(`${API_BASE}/tasks/${taskId}`);
        const taskData = await taskResponse.json();

        if (['completed', 'failed', 'cancelled'].includes(taskData.status.toLowerCase())) {
            if (drawerLogPollInterval) {
                clearInterval(drawerLogPollInterval);
                drawerLogPollInterval = null;
            }
            const statusMsg = taskData.status === 'completed' ? '测试完成' :
                              taskData.status === 'failed' ? '测试失败' : '任务已取消';
            showNotification(statusMsg, taskData.status === 'completed' ? 'success' : 'error');
        }
    } catch (error) {
        document.getElementById('drawer-log-output').textContent = '加载日志出错: ' + error.message;
    }
}

function renderSystemInfo(systemInfo) {
    const container = document.getElementById('system-info');

    if (!systemInfo || Object.keys(systemInfo).length === 0) {
        container.innerHTML = '<p class="text-center">暂无系统信息</p>';
        return;
    }

    const labels = {
        'system': '系统名称',
        'os': '操作系统',
        'machine': '机器类型',
        'cpu_count': 'CPU核心数',
        'cpus': 'CPU核心数',
        'cpu_model': 'CPU型号',
        'bogomips': 'BogoMIPS'
    };

    let html = '';
    for (const [key, value] of Object.entries(systemInfo)) {
        const label = labels[key] || key;
        html += `
            <div class="info-item">
                <div class="label">${label}</div>
                <div class="value">${value}</div>
            </div>
        `;
    }

    container.innerHTML = html;
}

function renderScoreOverview(concurrencyResults) {
    const container = document.getElementById('score-overview');

    if (!concurrencyResults || concurrencyResults.length === 0) {
        container.innerHTML = '<p class="text-center">暂无测试结果</p>';
        return;
    }

    // Sort by concurrency (ascending)
    const sorted = [...concurrencyResults].sort((a, b) => a.concurrency - b.concurrency);

    // Calculate summary score if it's 0
    const calculateSummary = (result) => {
        if (result.summary_score && result.summary_score > 0) {
            return result.summary_score;
        }
        // Calculate from test indexes (geometric mean)
        const indexes = Object.values(result.tests || {})
            .map(t => t.index)
            .filter(i => i && i > 0);
        if (indexes.length === 0) return 0;
        const logSum = indexes.reduce((sum, i) => sum + Math.log(i), 0);
        return Math.exp(logSum / indexes.length);
    };

    let html = '';
    for (const result of sorted) {
        const score = calculateSummary(result);
        const isMulti = result.concurrency > 1;
        const label = result.concurrency === 1 ? '单核得分' : `${result.concurrency}核得分`;
        html += `
            <div class="score-card ${isMulti ? 'multi-core' : ''}">
                <div class="label">${label}</div>
                <div class="value">${score.toFixed(1)}</div>
                <div class="unit">Index Score</div>
            </div>
        `;
    }

    // Calculate speedup if we have multiple results
    if (sorted.length >= 2) {
        const singleCore = sorted.find(r => r.concurrency === 1);
        const multiCore = sorted.find(r => r.concurrency > 1);
        const singleScore = singleCore ? calculateSummary(singleCore) : 0;
        const multiScore = multiCore ? calculateSummary(multiCore) : 0;
        if (singleScore > 0 && multiScore > 0) {
            const speedup = (multiScore / singleScore).toFixed(2);
            html += `
                <div class="score-card" style="background: linear-gradient(135deg, #f59e0b, #d97706);">
                    <div class="label">多核加速比</div>
                    <div class="value">${speedup}x</div>
                    <div class="unit">${multiCore.concurrency}核 vs 单核</div>
                </div>
            `;
        }
    }

    container.innerHTML = html;
}

function renderTestDetails(concurrencyResults) {
    const container = document.getElementById('test-details');

    if (!concurrencyResults || concurrencyResults.length === 0) {
        container.innerHTML = '<p class="text-center">暂无测试详情</p>';
        return;
    }

    // Sort by concurrency (ascending)
    const sorted = [...concurrencyResults].sort((a, b) => a.concurrency - b.concurrency);

    // Get all unique test names (maintaining order from first result)
    const testNames = [];
    const firstResult = sorted[0];
    for (const name of Object.keys(firstResult.tests)) {
        testNames.push(name);
    }

    // Category names
    const categoryNames = {
        'computing': '计算性能',
        'io_throughput': 'IO吞吐量',
        'system_scheduling': '系统调度'
    };

    // Group tests by category
    const categories = {};
    for (const name of testNames) {
        const test = firstResult.tests[name];
        const cat = test.category || 'other';
        if (!categories[cat]) {
            categories[cat] = [];
        }
        categories[cat].push(name);
    }

    // Category order
    const categoryOrder = ['computing', 'io_throughput', 'system_scheduling'];

    let html = '';

    for (const category of categoryOrder) {
        if (!categories[category]) continue;

        const names = categories[category];
        const catName = categoryNames[category] || category;

        html += `
            <div class="category-section">
                <div class="category-title ${category}">${catName}</div>
                <table class="test-table">
                    <thead>
                        <tr>
                            <th style="width: 30%">测试项 <span style="font-weight:normal;color:#999;font-size:11px">(点击展开详情)</span></th>
                            <th style="width: 30%">说明</th>
                            ${sorted.map(r => `<th style="text-align: right; width: ${40/sorted.length}%">${r.concurrency}核</th>`).join('')}
                        </tr>
                    </thead>
                    <tbody>
        `;

        for (const name of names) {
            const test = firstResult.tests[name];
            const displayName = test.display_name || name;
            const description = test.description || '';
            const unit = test.unit || '';

            // Build detail data for expand panel
            const detailId = `detail-${name.replace(/_/g, '-')}`;

            html += `
                <tr class="test-row-clickable" onclick="toggleTestDetail('${detailId}', '${name}', ${JSON.stringify(sorted).replace(/"/g, '&quot;')})">
                    <td><strong>${displayName}</strong><span class="expand-icon">▶</span></td>
                    <td style="font-size: 13px; color: #666;">${description}</td>
            `;

            for (const result of sorted) {
                const t = result.tests[name];
                const indexValue = t ? t.index.toFixed(1) : '-';
                const isMulti = result.concurrency > 1;
                html += `<td class="score-value ${isMulti ? 'multi' : ''}" style="text-align: right">${indexValue}</td>`;
            }

            html += '</tr>';
            html += `<tr><td colspan="${sorted.length + 2}" style="padding:0"><div id="${detailId}" class="test-detail-panel"></div></td></tr>`;
        }

        html += `
                    </tbody>
                </table>
            </div>
        `;
    }

    container.innerHTML = html;
}

function toggleTestDetail(detailId, testName, concurrencyResults) {
    const panel = document.getElementById(detailId);
    const row = panel.closest('tr').previousElementSibling;
    const icon = row.querySelector('.expand-icon');

    if (panel.classList.contains('show')) {
        panel.classList.remove('show');
        row.classList.remove('test-row-expanded');
        icon.classList.remove('expanded');
        return;
    }

    // Show panel
    panel.classList.add('show');
    row.classList.add('test-row-expanded');
    icon.classList.add('expanded');

    // Find test data from all concurrency levels
    let html = '';
    for (let i = 0; i < concurrencyResults.length; i++) {
        const result = concurrencyResults[i];
        const test = result.tests[testName];
        if (!test) continue;

        const isFirst = i === 0;
        html += `
            <div class="${isFirst ? '' : 'multi-core-section'}">
                <div class="detail-header">${result.concurrency}核测试结果</div>
                <div class="detail-row">
                    <span class="detail-label">原始结果值</span>
                    <span class="detail-value">${test.score.toLocaleString()} ${test.unit || ''}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">基线值</span>
                    <span class="detail-value">${test.baseline ? test.baseline.toLocaleString() : '-'}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">指数得分</span>
                    <span class="detail-value">${test.index.toFixed(1)}</span>
                </div>
            </div>
        `;
    }

    panel.innerHTML = html || '<p style="color:#94a3b8">暂无详细数据</p>';
}

// Keep old functions for backwards compatibility
function renderCharts(dimensions) {
    // No longer used
}

function renderDimensionDetails(dimensions) {
    // No longer used
}

// Helpers
function updateInstanceSelects() {
    // Task form: only show INSTALLED instances
    const taskSelect = document.getElementById('task_instance');
    const currentTaskValue = taskSelect.value;
    taskSelect.innerHTML = '<option value="">选择实例...</option>';
    instances
        .filter(i => i.status === 'INSTALLED')
        .forEach(instance => {
            const option = document.createElement('option');
            option.value = instance.eip;
            option.textContent = `${instance.eip} (${instance.os_type || 'Unknown'})`;
            taskSelect.appendChild(option);
        });
    taskSelect.value = currentTaskValue;

    // Result form: show all instances (for viewing historical results)
    const resultSelect = document.getElementById('result-instance');
    const currentResultValue = resultSelect.value;
    resultSelect.innerHTML = '<option value="">选择实例...</option>';
    instances.forEach(instance => {
        const option = document.createElement('option');
        option.value = instance.eip;
        option.textContent = `${instance.eip} (${instance.os_type || 'Unknown'})`;
        resultSelect.appendChild(option);
    });
    resultSelect.value = currentResultValue;
}

function formatStatus(status) {
    const statusMap = {
        'NOT_INSTALLED': '未安装',
        'INSTALLING': '安装中',
        'INSTALLED': '已安装',
        'INSTALL_FAILED': '安装失败',
        'RUNNING': '运行中',
        'PENDING': '等待中',
        'COMPLETED': '已完成',
        'FAILED': '失败',
        'CANCELLED': '已取消',
        'ERROR': '错误'
    };
    return statusMap[status] || status;
}

function formatDateTime(isoString) {
    if (!isoString) return '--';
    const date = new Date(isoString);
    return date.toLocaleString('zh-CN');
}

function formatMetricName(name) {
    return name.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
}

function showNotification(message, type = 'info') {
    const notification = document.getElementById('notification');
    notification.textContent = message;
    notification.className = `notification ${type}`;
    notification.classList.remove('hidden');

    // Auto hide after 3 seconds
    setTimeout(() => {
        notification.classList.add('hidden');
    }, 3000);
}
