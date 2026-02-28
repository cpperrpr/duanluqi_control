async function fetchJSON(path, opts) {
    const res = await fetch(path, opts);
    if (!res.ok) throw new Error(`HTTP ${res.status} ${res.statusText}`);
    return res.json();
}

function getParams() {
    const urlQ = new URLSearchParams(window.location.search);
    const qAddress = urlQ.get('address');
    const qPort = urlQ.get('port');
    const qBaud = urlQ.get('baudrate');

    const address = document.getElementById('e-address').value || qAddress || undefined;
    const port = document.getElementById('e-port').value || qPort || undefined;
    const baudrate = document.getElementById('e-baud').value || qBaud || undefined;
    const q = new URLSearchParams();
    if (address) q.set('address', address);
    if (port) q.set('port', port);
    if (baudrate) q.set('baudrate', baudrate);
    return q.toString() ? `?${q.toString()}` : '';
}

function initParamsFromQuery() {
    const q = new URLSearchParams(window.location.search);
    const address = q.get('address');
    const port = q.get('port');
    const baudrate = q.get('baudrate');
    if (address) document.getElementById('e-address').value = address;
    if (port) document.getElementById('e-port').value = port;
    if (baudrate) document.getElementById('e-baud').value = baudrate;
}

function cacheKey() {
    const address = document.getElementById('e-address').value || 'default';
    return `cw_cache_${address}`;
}

function loadCache() {
    try {
        const k = cacheKey();
        const raw = localStorage.getItem(k);
        if (!raw) return null;
        return JSON.parse(raw);
    } catch (e) {
        console.warn('loadCache error', e);
        return null;
    }
}

function saveCache(obj) {
    try {
        const k = cacheKey();
        localStorage.setItem(k, JSON.stringify(obj));
    } catch (e) { console.warn('saveCache error', e); }
}

function makeControlBox(i, info) {
    const container = document.createElement('div');
    container.setAttribute('data-index', i);
    container.className = 'cw-box';
    const title = document.createElement('h3');
    title.textContent = `控制字 ${i}`;
    container.appendChild(title);

    const valueRow = document.createElement('div');
    valueRow.className = 'cw-row';
    valueRow.innerHTML = `当前值: <input class="cw-value" data-index="${i}" style="width:80px">`;
    container.appendChild(valueRow);

    const bitsDiv = document.createElement('div');
    bitsDiv.className = 'bits';
    // info.bits may be object mapping B6..B1 or for control4 custom fields
    if (info && info.bits) {
        // control4 handled specially by server
        if (i === 4 && info.bits.rated_step) {
            // create selects
            const s1 = document.createElement('div');
            s1.innerHTML = `<label>额定档位: <select class="cw4-rated"></select></label>`;
            const select = s1.querySelector('select');
            const opts = { 0: '档位1(50)', 1: '档位2(100)', 2: '档位3(200)', 3: '档位4(300)', 4: '档位5(400)', 5: '档位6(500)', 6: '档位7(600)', 7: '档位8(800)', 15: '连续可调' };
            Object.entries(opts).forEach(([k, v]) => { const o = document.createElement('option'); o.value = k; o.textContent = v; select.appendChild(o) });
            const s2 = document.createElement('div');
            s2.innerHTML = `额定极限不驱动时间: <select class="cw4-limit"><option value="0">档位1</option><option value="1">档位2</option><option value="2">档位3</option><option value="3">连续可调</option></select>`;
            const s3 = document.createElement('div');
            s3.innerHTML = `剩余电流报警时间: <select class="cw4-alarm"><option value="0">关闭</option><option value="1">24h</option><option value="2">长期</option></select>`;
            container.appendChild(s1); container.appendChild(s2); container.appendChild(s3);
        } else {
            Object.keys(info.bits).sort().reverse().forEach(k => {
                const bit = info.bits[k];
                const lbl = document.createElement('label');
                lbl.innerHTML = `<input type="checkbox" data-bit="${bit.bit}" data-index="${i}"> ${bit.label || k}`;
                bitsDiv.appendChild(lbl);
            });
            container.appendChild(bitsDiv);
        }
    }

    const btnRead = document.createElement('button'); btnRead.textContent = '读取';
    const btnWrite = document.createElement('button'); btnWrite.textContent = '写入';
    btnRead.addEventListener('click', () => readControl(i, container));
    btnWrite.addEventListener('click', () => writeControl(i, container));
    const actionRow = document.createElement('div'); actionRow.className = 'cw-row'; actionRow.appendChild(btnRead); actionRow.appendChild(btnWrite);
    container.appendChild(actionRow);
    return container;
}

async function loadControlWords() {
    const area = document.getElementById('controls-area');
    area.textContent = '加载中...';
    try {
        const params = getParams();
        // First try to populate from cache immediately (if exists)
        const cached = loadCache();
        if (cached) {
            // ensure DOM boxes exist and populate from cached without waiting for network
            for (let i = 1; i <= 4; i++) {
                const info = cached[`control${i}`] || {};
                let box = area.querySelector(`.cw-box[data-index='${i}']`);
                if (!box) {
                    box = makeControlBox(i, info);
                    area.appendChild(box);
                }
                const valInput = box.querySelector('.cw-value');
                if (valInput) {
                    if (info && typeof info.value === 'number') valInput.value = info.value; else valInput.value = info.value || '';
                }
                if (info && info.bits && i !== 4) {
                    Object.values(info.bits).forEach(b => {
                        const cb = box.querySelector(`input[type=checkbox][data-bit='${b.bit}']`);
                        if (cb) cb.checked = !!b.value;
                    });
                }
                if (i === 4 && info.bits) {
                    const rated = box.querySelector('.cw4-rated'); if (rated) rated.value = info.bits.rated_step.value;
                    const limit = box.querySelector('.cw4-limit'); if (limit) limit.value = info.bits.limit_time.value;
                    const alarm = box.querySelector('.cw4-alarm'); if (alarm) alarm.value = info.bits.alarm_time.value;
                }
            }
        }

        // Then fetch fresh data and update UI + cache
        const res = await fetchJSON(`/api/controlwords${params}`);
        // for each control word, update existing box if present, otherwise create
        for (let i = 1; i <= 4; i++) {
            const info = res[`control${i}`] || {};
            let box = area.querySelector(`.cw-box[data-index='${i}']`);
            if (!box) {
                box = makeControlBox(i, info);
                area.appendChild(box);
            }

            // save latest to cache (persist across reloads)
            try { saveCache(res); } catch (e) { console.warn(e); }
            // update current value input
            const valInput = box.querySelector('.cw-value');
            if (valInput) {
                if (info && typeof info.value === 'number') valInput.value = info.value; else valInput.value = info.value || '';
            }

            // update bits / checkboxes
            if (info && info.bits && i !== 4) {
                Object.values(info.bits).forEach(b => {
                    const cb = box.querySelector(`input[type=checkbox][data-bit='${b.bit}']`);
                    if (cb) cb.checked = !!b.value;
                });
            }

            // update control4 selects
            if (i === 4 && info.bits) {
                const rated = box.querySelector('.cw4-rated'); if (rated) rated.value = info.bits.rated_step.value;
                const limit = box.querySelector('.cw4-limit'); if (limit) limit.value = info.bits.limit_time.value;
                const alarm = box.querySelector('.cw4-alarm'); if (alarm) alarm.value = info.bits.alarm_time.value;
            }
        }
        // remove any boxes beyond 4 (defensive)
        Array.from(area.querySelectorAll('.cw-box')).forEach(b => { const idx = parseInt(b.getAttribute('data-index')); if (!idx || idx > 4) b.remove(); });
    } catch (e) { area.textContent = '加载失败: ' + e; }
}

async function readControl(i, container) {
    const params = getParams();
    try {
        const res = await fetchJSON(`/api/controlword/${i}${params}`);
        const val = res.value;
        const input = container.querySelector('.cw-value'); if (input) input.value = val;
        // reload bits by reloading all or update checkboxes
        await loadControlWords();
        document.getElementById('cw-result').textContent = `读取控制字 ${i} 成功: ${val}`;
    } catch (e) { document.getElementById('cw-result').textContent = `读取异常: ${e}` }
}

function collectBitsToValue(container, i) {
    if (i === 4) {
        const rated = parseInt(container.querySelector('.cw4-rated').value) || 0;
        const limit = parseInt(container.querySelector('.cw4-limit').value) || 0;
        const alarm = parseInt(container.querySelector('.cw4-alarm').value) || 0;
        return ((rated & 0x0F) << 4) | ((limit & 0x03) << 2) | (alarm & 0x03);
    }
    let v = 0;
    container.querySelectorAll('input[type=checkbox][data-bit]').forEach(cb => {
        const bit = parseInt(cb.getAttribute('data-bit'));
        if (cb.checked) v |= (1 << bit);
    });
    return v & 0xFF;
}

async function writeControl(i, container) {
    const params = getParams();
    const val = collectBitsToValue(container, i);
    try {
        const res = await fetchJSON(`/api/controlword/${i}${params}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ value: val }) });
        document.getElementById('cw-result').textContent = JSON.stringify(res);
        // update display
        await loadControlWords();
    } catch (e) { document.getElementById('cw-result').textContent = `写入异常: ${e}` }
}

document.getElementById('read-all').addEventListener('click', loadControlWords);
document.getElementById('refresh-cw').addEventListener('click', loadControlWords);
document.getElementById('write-all').addEventListener('click', async () => {
    // write each control box
    const boxes = document.querySelectorAll('.cw-box');
    for (const box of boxes) {
        const idx = parseInt(box.querySelector('.cw-value').getAttribute('data-index'));
        await writeControl(idx, box);
    }
});

// initial load
initParamsFromQuery();
loadControlWords();
