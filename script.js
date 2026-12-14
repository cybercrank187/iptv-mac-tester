// ===== KONSTANTEN =====
const ADMIN_CODE = '00001212';
const ADMIN_AUTH_KEY = 'admin_auth';
const DARK_MODE_KEY = 'dark_mode';
const RESULTS_URL = 'results/pool.json';
const LAST_RUN_URL = 'results/last_run.json';

// ===== DOM =====
const tabBtns = document.querySelectorAll('.tab-btn');
const tabContents = document.querySelectorAll('.tab-content');
const darkToggle = document.getElementById('darkToggle');

const runStatus = document.getElementById('runStatus');

const statWorking = document.getElementById('statWorking');
const statTotal = document.getElementById('statTotal');
const statDate = document.getElementById('statDate');

const filterRuntime = document.getElementById('filterRuntime');
const runtimeDisplay = document.getElementById('runtimeDisplay');
const filterChannels = document.getElementById('filterChannels');
const channelDisplay = document.getElementById('channelDisplay');
const filterInfo = document.getElementById('filterInfo');

const resultsList = document.getElementById('resultsList');
const downloadTxtBtn = document.getElementById('downloadTxtBtn');
const refreshBtn = document.getElementById('refreshBtn');

const poolLockedSection = document.getElementById('poolLockedSection');
const poolAuthSection = document.getElementById('poolAuthSection');
const unlockPoolBtn = document.getElementById('unlockPoolBtn');
const poolDownloadCount = document.getElementById('poolDownloadCount');
const downloadPoolBtn = document.getElementById('downloadPoolBtn');
const logoutBtn = document.getElementById('logoutBtn');
const macFile = document.getElementById('macFile');
const macList = document.getElementById('macList');
const submitMacListBtn = document.getElementById('submitMacListBtn');

let allResults = [];
let uploadStatusTimer = null;

// ===== MAC-LISTEN OHNE REPOSITORY-SCHREIBRECHT EINREICHEN =====
macFile.addEventListener('change', async () => {
    if (!macFile.files.length) return;
    try {
        macList.value = await macFile.files[0].text();
    } catch (err) {
        alert(`Datei konnte nicht gelesen werden: ${err.message}`);
    }
});

submitMacListBtn.addEventListener('click', async () => {
    const list = macList.value.trim();
    if (!list) {
        alert('Bitte waehle eine Datei oder fuege eine Liste ein.');
        macList.focus();
        return;
    }
    if (list.length > 12000) {
        alert('Die Liste ist zu lang fuer einen GitHub-Testauftrag. Bitte teile sie in kleinere Listen auf.');
        return;
    }
    const endpoint = window.MAC_UPLOAD_ENDPOINT;
    if (!endpoint) {
        alert('Der sichere Upload-Dienst ist noch nicht konfiguriert.');
        return;
    }

    submitMacListBtn.disabled = true;
    submitMacListBtn.textContent = '⏳ Liste wird sicher hochgeladen...';
    try {
        const response = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'text/plain; charset=utf-8' },
            body: list,
        });
        const text = await response.text();
        if (!response.ok) {
            throw new Error(text || `Upload fehlgeschlagen (${response.status})`);
        }
        const result = JSON.parse(text);
        macList.value = '';
        macFile.value = '';
        pollUploadResult(result.uploadId);
    } catch (err) {
        alert(`Upload fehlgeschlagen: ${err.message}`);
        runStatus.textContent = '❌ Upload fehlgeschlagen';
    } finally {
        submitMacListBtn.disabled = false;
        submitMacListBtn.textContent = '📤 Liste hochladen und testen';
    }
});

async function pollUploadResult(uploadId) {
    if (uploadStatusTimer) clearInterval(uploadStatusTimer);
    const baseEndpoint = window.MAC_UPLOAD_ENDPOINT.replace(/\/upload$/, '');
    let attempts = 0;

    runStatus.textContent = '⏳ Liste wird serverseitig getestet...';
    uploadStatusTimer = setInterval(async () => {
        attempts += 1;
        try {
            const response = await fetch(`${baseEndpoint}/status?id=${uploadId}`, {
                cache: 'no-store',
            });
            if (response.status === 202) return;
            if (!response.ok) throw new Error(`Status HTTP ${response.status}`);

            const status = await response.json();
            clearInterval(uploadStatusTimer);
            uploadStatusTimer = null;

            if (!status.working || status.working.length === 0) {
                runStatus.innerHTML = `❌ Test abgeschlossen: <strong>0 von ${status.tested} Eintraegen funktionieren</strong>.`;
                return;
            }

            runStatus.innerHTML = `✅ Test abgeschlossen: <strong>${status.working.length} von ${status.tested} Eintraegen funktionieren</strong>.`;
            const workingText = status.working
                .map(r => `${r.mac}|${r.portal}|${r.runtime_days || 0}`)
                .join('\n');
            const txtDownload = document.createElement('button');
            txtDownload.className = 'btn-secondary';
            txtDownload.style.marginTop = '12px';
            txtDownload.textContent = '📥 Als TXT herunterladen';
            txtDownload.addEventListener('click', () =>
                downloadFile(workingText, `tested_mac_results_${uploadId}.txt`, 'text/plain')
            );
            const pdfDownload = document.createElement('button');
            pdfDownload.className = 'btn-secondary';
            pdfDownload.style.marginTop = '12px';
            pdfDownload.textContent = '📥 Als PDF herunterladen';
            pdfDownload.addEventListener('click', () => {
                const pdf = createSimplePdf(
                    status.working.map(r => `${r.mac}|${r.portal}|${r.runtime_days || 0}`)
                );
                downloadFile(pdf, `tested_mac_results_${uploadId}.pdf`, 'application/pdf');
            });
            runStatus.appendChild(document.createElement('br'));
            runStatus.appendChild(txtDownload);
            runStatus.appendChild(pdfDownload);
        } catch (err) {
            runStatus.textContent = `❌ Status konnte nicht geladen werden: ${err.message}`;
            clearInterval(uploadStatusTimer);
            uploadStatusTimer = null;
        }

        if (attempts >= 120) {
            clearInterval(uploadStatusTimer);
            uploadStatusTimer = null;
            runStatus.textContent = '⏳ Test läuft. Upload-ID: ' + uploadId;
        }
    }, 15000);
}

// ===== TABS =====
tabBtns.forEach(btn => {
    btn.addEventListener('click', (e) => {
        const tabName = e.target.getAttribute('data-tab');

        tabBtns.forEach(b => b.classList.remove('active'));
        tabContents.forEach(c => c.classList.remove('active'));

        e.target.classList.add('active');
        document.getElementById(tabName).classList.add('active');

        if (tabName === 'pool') updatePoolView();
        if (tabName === 'results') loadResults();
    });
});

// ===== DARK MODE =====
function applyDarkMode(on) {
    document.body.classList.toggle('dark', on);
    darkToggle.textContent = on ? '☀️' : '🌙';
    localStorage.setItem(DARK_MODE_KEY, on ? '1' : '0');
}
darkToggle.addEventListener('click', () => {
    applyDarkMode(!document.body.classList.contains('dark'));
});
applyDarkMode(localStorage.getItem(DARK_MODE_KEY) === '1');

// ===== ADMIN AUTH =====
function isAdminAuth() {
    return localStorage.getItem(ADMIN_AUTH_KEY) === 'true';
}

function updatePoolView() {
    if (isAdminAuth()) {
        poolLockedSection.style.display = 'none';
        poolAuthSection.style.display = 'block';
    } else {
        poolLockedSection.style.display = 'flex';
        poolAuthSection.style.display = 'none';
    }
}

unlockPoolBtn.addEventListener('click', () => {
    const code = prompt('🔐 Admin-Code eingeben:');
    if (code === ADMIN_CODE) {
        localStorage.setItem(ADMIN_AUTH_KEY, 'true');
        updatePoolView();
    } else if (code !== null) {
        alert('❌ Code falsch');
    }
});

logoutBtn.addEventListener('click', () => {
    localStorage.removeItem(ADMIN_AUTH_KEY);
    updatePoolView();
});

// ===== RESULTS LADEN (aus results/working.json im selben Repo - same-origin, kein CORS-Problem) =====
async function loadResults() {
    resultsList.innerHTML = '<div class="result-empty">⏳ Lade Ergebnisse...</div>';
    try {
        const [resultsResp, lastRunResp] = await Promise.all([
            fetch(RESULTS_URL + '?t=' + Date.now()),
            fetch(LAST_RUN_URL + '?t=' + Date.now())
        ]);

        allResults = resultsResp.ok ? await resultsResp.json() : [];
        const lastRun = lastRunResp.ok ? await lastRunResp.json() : null;

        statWorking.textContent = allResults.length;
        statTotal.textContent = lastRun ? lastRun.total_tested : '–';
        statDate.textContent = lastRun && lastRun.timestamp
            ? new Date(lastRun.timestamp).toLocaleString('de-DE')
            : 'noch kein Lauf';
        renderResults();
    } catch (err) {
        resultsList.innerHTML = `<div class="result-empty">❌ Fehler beim Laden: ${err.message}</div>`;
    }
}

function getFiltered() {
    const minRuntime = parseInt(filterRuntime.value) || 0;
    const minChannels = parseInt(filterChannels.value) || 0;
    return allResults.filter(r =>
        (r.runtime_days || 0) >= minRuntime &&
        (r.channel_count || 0) >= minChannels
    );
}

function renderResults() {
    const filtered = getFiltered();

    filterInfo.textContent = `🔽 ${filtered.length} von ${allResults.length} MACs entsprechen den Filtern`;

    resultsList.innerHTML = '';
    if (filtered.length === 0) {
        resultsList.innerHTML = '<div class="result-empty">Keine funktionierenden MACs gefunden (oder noch kein Test gelaufen)</div>';
        return;
    }

    filtered.forEach(r => {
        const item = document.createElement('div');
        item.className = 'result-item';
        const thumb = r.thumbnail
            ? `<img src="results/${r.thumbnail}" alt="Sichttest ${r.mac}" class="result-thumb" loading="lazy">`
            : `<span class="result-thumb result-thumb-empty">kein Sichttest</span>`;
        item.innerHTML = `
            ${thumb}
            <span class="result-mac">${r.mac}</span>
            <span class="result-meta">${r.portal || ''} · ${r.runtime_days || 0} Tage · ${r.channel_count || 0} Kanäle</span>
            <span class="result-status">✅ OK</span>
        `;
        resultsList.appendChild(item);
    });
}

filterRuntime.addEventListener('input', () => {
    runtimeDisplay.textContent = filterRuntime.value;
    renderResults();
});
filterChannels.addEventListener('input', () => {
    channelDisplay.textContent = filterChannels.value;
    renderResults();
});

downloadTxtBtn.addEventListener('click', () => {
    const filtered = getFiltered();
    const text = filtered.map(r => `${r.mac}|${r.portal}|${r.runtime_days || 0}`).join('\n');
    downloadFile(text, `mac_results_${new Date().toISOString().split('T')[0]}.txt`, 'text/plain');
});

refreshBtn.addEventListener('click', loadResults);

downloadPoolBtn.addEventListener('click', () => {
    const count = Math.min(parseInt(poolDownloadCount.value) || 50, allResults.length);
    const shuffled = [...allResults].sort(() => Math.random() - 0.5).slice(0, count);
    const text = shuffled.map(r => `${r.mac}|${r.portal}|${r.runtime_days || 0}`).join('\n');
    downloadFile(text, `mac_pool_${count}_${new Date().toISOString().split('T')[0]}.txt`, 'text/plain');
});

function createSimplePdf(lines) {
    const ascii = value => value
        .replace(/[^\x20-\x7E]/g, '?')
        .replace(/([\\()])/g, '\\$1');
    const pageLines = [
        'BT',
        '/F1 12 Tf',
        '50 790 Td',
        '16 TL',
        '(Test result) Tj',
        'T*',
    ];
    lines.forEach(line => pageLines.push(`(${ascii(line)}) Tj`, 'T*'));
    pageLines.push('ET');

    const objects = [
        '<< /Type /Catalog /Pages 2 0 R >>',
        '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
        `<< /Length ${pageLines.join('\n').length + 1} >>\nstream\n${pageLines.join('\n')}\nendstream`,
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ];

    let pdf = '%PDF-1.4\n';
    const offsets = [0];
    objects.forEach((object, index) => {
        offsets.push(pdf.length);
        pdf += `${index + 1} 0 obj\n${object}\nendobj\n`;
    });
    const xrefOffset = pdf.length;
    pdf += `xref\n0 ${objects.length + 1}\n`;
    pdf += '0000000000 65535 f \n';
    offsets.slice(1).forEach(offset => {
        pdf += `${String(offset).padStart(10, '0')} 00000 n \n`;
    });
    pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\n`;
    pdf += `startxref\n${xrefOffset}\n%%EOF`;
    return pdf;
}

function downloadFile(content, filename, type) {
    const blob = new Blob([content], { type });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

// ===== INIT =====
loadResults();
