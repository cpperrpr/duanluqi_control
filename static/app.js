async function fetchJSON(path, opts) {
    const res = await fetch(path, opts);
    if (!res.ok) throw new Error(`HTTP ${res.status} ${res.statusText}`);
    return res.json();
}

async function sendLog(payload) {
    try {
        await fetch('/api/log', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
    } catch (e) {
        console.error('Failed to send log', e);
    }
}

let hasScanned = false;
let selectedDevice = null;
let modalRefreshTimer = null;

function byId(id) {
    return document.getElementById(id);
}

function getParams() {
    const address = (selectedDevice && selectedDevice.address) || undefined;
    const port = byId('port')?.value || undefined;
    const baudrate = byId('baudrate')?.value || undefined;
    const q = new URLSearchParams();
    if (address) q.set('address', address);
    if (port) q.set('port', port);
    if (baudrate) q.set('baudrate', baudrate);
    return q.toString() ? `?${q.toString()}` : '';
}

async function refresh() {
    const params = getParams();
    // Voltages
    await safeFetchAndHandle(`/api/voltages${params}`, 'voltages', ['vA', 'vB', 'vC'], 'V');

    // Currents
    await safeFetchAndHandle(`/api/currents${params}`, 'currents', ['iA', 'iB', 'iC'], 'A');

    // Status
    try {
        const s = await fetchJSON(`/api/status${params}`);
        if (byId('status')) byId('status').textContent = JSON.stringify(s, null, 2);
    } catch (e) {
        if (byId('status')) byId('status').textContent = '--';
        await sendLog({ timestamp: new Date().toISOString(), endpoint: `/api/status${params}`, context: 'status', error: String(e) });
    }

    // Residual current (mA)
    try {
        const r = await fetchJSON(`/api/residual${params}`);
        // Expecting { residual: number } or an error object
        const val = r && (r.residual ?? r.value ?? null);
        setPhaseValue('residual', val, 'mA');
    } catch (err) {
        setPhaseValue('residual', null, 'mA');
        await sendLog({ timestamp: new Date().toISOString(), endpoint: `/api/residual${params}`, context: 'residual', error: String(err) });
    }
}

async function refreshDeviceModal(device) {
    const d = device || selectedDevice;
    if (!d || !d.address) return;
    const params = `?address=${encodeURIComponent(d.address)}`;

    await safeFetchAndHandle(`/api/voltages${params}`, 'modal-voltages', ['mvA', 'mvB', 'mvC'], 'V');
    await safeFetchAndHandle(`/api/currents${params}`, 'modal-currents', ['miA', 'miB', 'miC'], 'A');

    try {
        const r = await fetchJSON(`/api/residual${params}`);
        const val = r && (r.residual ?? r.value ?? null);
        const el = byId('mresidual');
        if (el) el.textContent = Number.isFinite(Number(val)) ? Number(val).toFixed(0) : '--';
    } catch {
        if (byId('mresidual')) byId('mresidual').textContent = '--';
    }

    try {
        const s = await fetchJSON(`/api/status${params}`);
        if (byId('mstatus')) byId('mstatus').textContent = JSON.stringify(s, null, 2);
        if (byId('s-alarm')) byId('s-alarm').textContent = s.alarm_status || '--';
        if (byId('s-gate')) byId('s-gate').textContent = s.gate_status || '--';
        if (byId('s-fault')) byId('s-fault').textContent = s.fault_reason || '--';
    } catch {
        if (byId('mstatus')) byId('mstatus').textContent = '--';
        if (byId('s-alarm')) byId('s-alarm').textContent = '--';
        if (byId('s-gate')) byId('s-gate').textContent = '--';
        if (byId('s-fault')) byId('s-fault').textContent = '--';
    }
}

if (byId('refresh')) byId('refresh').addEventListener('click', refresh);

function setPhaseValue(id, val, unit) {
    const el = document.getElementById(id);
    if (!el) return;
    const parent = el.closest('.value');
    if (val === null || val === undefined || !Number.isFinite(Number(val))) {
        el.textContent = '--';
        if (parent) parent.classList.add('value--missing');
        return;
    }
    const num = Number(val);
    el.textContent = (Math.abs(num) >= 100 ? num.toFixed(0) : num.toFixed(2));
    if (parent) parent.classList.remove('value--missing');
}

// Enhanced error handling: when a fetch fails, clear affected fields and post a log
async function safeFetchAndHandle(path, handlerName, ids, unit) {
    try {
        const data = await fetchJSON(path);
        ids.forEach((id, idx) => {
            const key = Object.keys(data)[idx] || null;
            // Prefer explicit keys A,B,C mapping
            const map = { 0: 'A', 1: 'B', 2: 'C' };
            const value = data[map[idx]] ?? null;
            setPhaseValue(id, value, unit);
        });
    } catch (err) {
        ids.forEach(id => setPhaseValue(id, null, unit));
        await sendLog({
            timestamp: new Date().toISOString(),
            endpoint: path,
            context: handlerName,
            error: String(err)
        });
    }
}

if (byId('trip')) byId('trip').addEventListener('click', async () => {
    const minutes = Number(document.getElementById('minutes').value || 0);
    const body = { minutes };
    const res = await fetchJSON('/api/control/trip', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    document.getElementById('control-result').textContent = JSON.stringify(res, null, 2);
    setTimeout(refresh, 1000);
});

if (byId('close')) byId('close').addEventListener('click', async () => {
    const minutes = Number(document.getElementById('minutes').value || 0);
    const body = { minutes };
    const res = await fetchJSON('/api/control/close', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    document.getElementById('control-result').textContent = JSON.stringify(res, null, 2);
    setTimeout(refresh, 1000);
});

// Polling control (start only after a device is selected)
let pollingId = null;
function startPolling() {
    // 主页面不轮询；实时刷新在详情弹窗中进行
}

function stopPolling() {
    if (pollingId) {
        clearInterval(pollingId);
        pollingId = null;
    }
}

// Devices list and modal handling
async function loadDevices() {
    const listEl = document.getElementById('devices-list');
    listEl.textContent = '扫描中...';
    try {
        const res = await fetchJSON('/api/devices');
        const devices = (res.devices || []).filter(d => {
            const vals = [d.communication_address, d.device_no, d.asset_code];
            return vals.some(v => v !== null && v !== undefined && String(v).trim() !== '' && String(v) !== '-1');
        });
        renderDevices(devices);
        hasScanned = true;
        // 扫描后直接在左侧列表操作，不再强制弹出扫描结果弹窗
        if (devices.length > 0) {
            selectedDevice = devices[0];
        }
    } catch (e) {
        listEl.textContent = '扫描失败';
        console.error(e);
        await sendLog({ timestamp: new Date().toISOString(), endpoint: '/api/devices', context: 'devices', error: String(e) });
    }
}

function renderDevices(devices) {
    const listEl = document.getElementById('devices-list');
    listEl.innerHTML = '';
    if (!devices || devices.length === 0) {
        listEl.textContent = '未发现设备';
        return;
    }
    devices.forEach(d => {
        const asset = d.asset_code || '--';
        const assetShort = String(asset).length > 24 ? `${String(asset).slice(0, 24)}...` : String(asset);
        const card = document.createElement('div');
        card.className = 'device-card';
        const meta = document.createElement('div');
        meta.className = 'device-meta';
        const addrRow = document.createElement('div');
        addrRow.textContent = `地址: ${d.address ?? '--'}`;
        const noRow = document.createElement('div');
        noRow.textContent = `设备号: ${d.device_no ?? '--'}`;
        const assetRow = document.createElement('div');
        assetRow.className = 'asset-row';
        assetRow.title = String(asset);
        const assetLabel = document.createElement('strong');
        assetLabel.textContent = '资产码: ';
        const assetSpan = document.createElement('span');
        assetSpan.className = 'asset-code';
        assetSpan.textContent = assetShort;
        assetRow.appendChild(assetLabel);
        assetRow.appendChild(assetSpan);
        meta.appendChild(addrRow);
        meta.appendChild(noRow);
        meta.appendChild(assetRow);
        const actions = document.createElement('div');
        actions.className = 'device-actions';
        const eye = document.createElement('button');
        eye.textContent = '👁️';
        eye.title = '查看设备详情';
        eye.addEventListener('click', () => {
            if (!hasScanned) {
                alert('请先扫描设备，再查看详情。');
                return;
            }
            // open detail modal
            selectedDevice = d;
            showDeviceModal(d);
        });
        const select = document.createElement('button');
        select.textContent = '编辑';
        select.addEventListener('click', () => {
            const q = new URLSearchParams();
            q.set('address', d.address);
            window.location = `/edit?${q.toString()}`;
        });
        actions.appendChild(eye);
        actions.appendChild(select);
        card.appendChild(meta);
        card.appendChild(actions);
        listEl.appendChild(card);
    });
}

document.getElementById('scan-devices').addEventListener('click', loadDevices);

// Scan modal helpers
function showScanModal(devices) {
    const modal = document.getElementById('scan-modal');
    const container = document.getElementById('scan-results');
    container.innerHTML = '';
    if (!devices || devices.length === 0) {
        container.textContent = '未发现可通讯设备';
    } else {
        const form = document.createElement('div');
        devices.forEach((d, idx) => {
            const id = `scan-choice-${idx}`;
            const wrap = document.createElement('div');
            wrap.className = 'scan-choice';
            wrap.innerHTML = `<label><input type="radio" name="scan-choice" id="${id}" value="${d.address}" ${idx === 0 ? 'checked' : ''}> 地址: ${d.address}  设备号: ${d.device_no || '--'} 通信地址: ${d.communication_address || '--'}</label>`;
            form.appendChild(wrap);
        });
        container.appendChild(form);
    }
    modal.classList.remove('hidden');

    // wire buttons
    const startBtn = document.getElementById('start-polling');
    const cancelBtn = document.getElementById('cancel-scan');
    const closeBtn = document.getElementById('scan-modal-close');

    function hide() {
        modal.classList.add('hidden');
        startBtn.removeEventListener('click', onStart);
        cancelBtn.removeEventListener('click', onCancel);
        closeBtn.removeEventListener('click', onCancel);
    }

    function onStart() {
        const sel = document.querySelector('input[name="scan-choice"]:checked');
        if (sel) {
            selectedDevice = devices.find(x => x.address === sel.value) || { address: sel.value };
            hide();
            startPolling();
        } else {
            // no selection, just hide
            hide();
        }
    }
    function onCancel() { hide(); }

    startBtn.addEventListener('click', onStart);
    cancelBtn.addEventListener('click', onCancel);
    closeBtn.addEventListener('click', onCancel);
}

async function showDeviceModal(d) {
    const modal = document.getElementById('device-modal');
    document.getElementById('modal-title').textContent = `设备 ${d.address} 详情`;
    modal.classList.remove('hidden');

    await refreshDeviceModal(d);
    if (modalRefreshTimer) clearInterval(modalRefreshTimer);
    modalRefreshTimer = setInterval(() => refreshDeviceModal(d), 5000);
}

function closeDeviceModal() {
    document.getElementById('device-modal').classList.add('hidden');
    if (modalRefreshTimer) {
        clearInterval(modalRefreshTimer);
        modalRefreshTimer = null;
    }
}

document.getElementById('modal-close').addEventListener('click', closeDeviceModal);
document.getElementById('modal-close-btn').addEventListener('click', closeDeviceModal);
document.getElementById('modal-edit').addEventListener('click', () => {
    const address = (selectedDevice && selectedDevice.address) || '01';
    const port = byId('port')?.value || '';
    const baudrate = byId('baudrate')?.value || '';
    const q = new URLSearchParams();
    if (address) q.set('address', address);
    if (port) q.set('port', port);
    if (baudrate) q.set('baudrate', baudrate);
    window.location = `/edit?${q.toString()}`;
});

if (byId('modal-refresh')) {
    byId('modal-refresh').addEventListener('click', () => refreshDeviceModal(selectedDevice));
}

if (byId('modal-trip')) {
    byId('modal-trip').addEventListener('click', async () => {
        if (!selectedDevice || !selectedDevice.address) return;
        const minutes = Number(byId('modal-minutes')?.value || 0);
        try {
            const res = await fetchJSON('/api/control/trip', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ minutes, address: selectedDevice.address })
            });
            if (byId('modal-control-result')) byId('modal-control-result').textContent = JSON.stringify(res);
            await refreshDeviceModal(selectedDevice);
        } catch (e) {
            if (byId('modal-control-result')) byId('modal-control-result').textContent = `分闸失败: ${e}`;
        }
    });
}

if (byId('modal-close-control')) {
    byId('modal-close-control').addEventListener('click', async () => {
        if (!selectedDevice || !selectedDevice.address) return;
        const minutes = Number(byId('modal-minutes')?.value || 0);
        try {
            const res = await fetchJSON('/api/control/close', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ minutes, address: selectedDevice.address })
            });
            if (byId('modal-control-result')) byId('modal-control-result').textContent = JSON.stringify(res);
            await refreshDeviceModal(selectedDevice);
        } catch (e) {
            if (byId('modal-control-result')) byId('modal-control-result').textContent = `合闸失败: ${e}`;
        }
    });
}

// do not auto-scan on startup; require user to click '扫描设备' first
