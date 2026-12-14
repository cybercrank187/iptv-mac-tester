// ===== KONSTANTEN =====
const ADMIN_CODE = '00001212';
const ADMIN_AUTH_KEY = 'admin_auth';
const DARK_MODE_KEY = 'dark_mode';
const RESULTS_URL = 'results/pool.json';
const POOL_REFRESH_INTERVAL = 15000;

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
const thumbnailTestStatusElement = document.getElementById('thumbnailTestStatus');
const downloadTxtBtn = document.getElementById('downloadTxtBtn');
const downloadJsonBtn = document.getElementById('downloadJsonBtn');
const refreshBtn = document.getElementById('refreshBtn');

const poolLockedSection = document.getElementById('poolLockedSection');
const poolAuthSection = document.getElementById('poolAuthSection');
const poolStatus = document.getElementById('poolStatus');
const unlockPoolBtn = document.getElementById('unlockPoolBtn');
const poolDownloadCount = document.getElementById('poolDownloadCount');
const downloadPoolBtn = document.getElementById('downloadPoolBtn');
const downloadPoolJsonBtn = document.getElementById('downloadPoolJsonBtn');
const logoutBtn = document.getElementById('logoutBtn');
const macFile = document.getElementById('macFile');
const macList = document.getElementById('macList');
const submitMacListBtn = document.getElementById('submitMacListBtn');
const installAppBtn = document.getElementById('installAppBtn');

let currentResults = [];
let currentUploadId = null;
let adminPoolResults = [];
let uploadStatusTimer = null;
let thumbnailStatusTimer = null;
let thumbnailTestState = 'idle';
let thumbnailImages = new Map();
let thumbnailFailures = new Set();
let deferredInstallPrompt = null;
let poolRefreshTimer = null;
let poolRefreshGeneration = 0;
let poolLoadingGeneration = null;

if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
        navigator.serviceWorker.register('./service-worker.js')
            .catch(error => console.error('PWA-Service-Worker konnte nicht registriert werden:', error));
    });
}

window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    deferredInstallPrompt = event;
    installAppBtn.hidden = false;
});

installAppBtn.addEventListener('click', async () => {
    if (!deferredInstallPrompt) return;

    installAppBtn.disabled = true;
    try {
        await deferredInstallPrompt.prompt();
        const choice = await deferredInstallPrompt.userChoice;
        if (choice.outcome !== 'accepted') {
            runStatus.textContent = 'Installation nicht abgeschlossen. Du kannst sie im Chrome-Menue erneut starten.';
        }
        installAppBtn.hidden = true;
        deferredInstallPrompt = null;
    } catch (error) {
        console.error('PWA-Installation konnte nicht gestartet werden:', error);
        runStatus.textContent = 'Installation nicht gestartet. Bitte in Chrome das Menue „App installieren“ waehlen.';
    } finally {
        installAppBtn.disabled = false;
    }
});

window.addEventListener('appinstalled', () => {
    installAppBtn.hidden = true;
    deferredInstallPrompt = null;
});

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
    if (new TextEncoder().encode(list).length > 1048576) {
        alert('Der Text darf maximal 1 MiB (1.048.576 Bytes) gross sein. Bitte kuerze ihn.');
        return;
    }
    const endpoint = window.MAC_UPLOAD_ENDPOINT;
    if (!endpoint) {
        alert('Der sichere Upload-Dienst ist noch nicht konfiguriert.');
        return;
    }

    submitMacListBtn.disabled = true;
    submitMacListBtn.textContent = '⏳ Liste wird sicher hochgeladen...';
    clearCurrentResults();
    runStatus.classList.add('is-loading');
    runStatus.textContent = 'Liste wird sicher hochgeladen...';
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
        currentUploadId = result.uploadId;
        macList.value = '';
        macFile.value = '';
        if (result.dispatchAccepted === false) {
            alert('Der Upload wurde gespeichert, aber der Sofortstart konnte nicht bestaetigt werden. Ein manueller Start kann notwendig sein.');
        }
        pollUploadResult(result.uploadId, result.dispatchAccepted);
    } catch (err) {
        alert(`Upload fehlgeschlagen: ${err.message}`);
        runStatus.classList.remove('is-loading');
        runStatus.textContent = '❌ Upload fehlgeschlagen';
    } finally {
        submitMacListBtn.disabled = false;
        submitMacListBtn.textContent = '📤 Liste hochladen und testen';
    }
});

async function pollUploadResult(uploadId, dispatchAccepted) {
    if (uploadStatusTimer) clearInterval(uploadStatusTimer);
    currentUploadId = uploadId;
    const baseEndpoint = window.MAC_UPLOAD_ENDPOINT.replace(/\/upload$/, '');
    let attempts = 0;
    let polling = false;

    runStatus.classList.toggle('is-loading', dispatchAccepted !== false);
    runStatus.textContent = dispatchAccepted === false
        ? '⚠️ Upload gespeichert; Sofortstart nicht bestaetigt. Ein manueller Start kann notwendig sein.'
        : 'Test angefordert; GitHub startet die Verarbeitung...';
    uploadStatusTimer = setInterval(async () => {
        if (polling) return;
        polling = true;
        attempts += 1;
        try {
            const response = await fetch(`${baseEndpoint}/status?id=${uploadId}`, {
                cache: 'no-store',
            });
            if (response.status === 202) return;
            if (!response.ok) throw new Error(`Status HTTP ${response.status}`);

            const status = await response.json();
            if (status.status === 'processing') {
                if (!Number.isInteger(status.tested) || !Number.isInteger(status.total) ||
                    status.tested < 0 || status.total < 1 || status.tested > status.total ||
                    !Number.isFinite(status.elapsedSeconds) || status.elapsedSeconds < 0) {
                    throw new Error('Ungueltiger Testfortschritt');
                }
                const elapsedSeconds = Math.floor(status.elapsedSeconds);
                const elapsed = elapsedSeconds < 60 ? `${elapsedSeconds} Sek.`
                    : `${Math.floor(elapsedSeconds / 60)} Min. ${elapsedSeconds % 60} Sek.`;
                let estimate = 'Restzeit noch nicht schätzbar';
                if (status.tested > 0) {
                    const seconds = Math.ceil(status.elapsedSeconds * (status.total - status.tested) / status.tested);
                    if (seconds === 0) {
                        estimate = 'Test wird abgeschlossen';
                    } else if (seconds < 60) {
                        estimate = `Dauert voraussichtlich noch ca. ${seconds} ${seconds === 1 ? 'Sekunde' : 'Sekunden'}`;
                    } else {
                        const minutes = Math.ceil(seconds / 60);
                        estimate = `Dauert voraussichtlich noch ca. ${minutes} ${minutes === 1 ? 'Minute' : 'Minuten'}`;
                    }
                }
                runStatus.classList.add('is-loading');
                runStatus.textContent = `${status.tested} von ${status.total} geprüft · Laufzeit: ${elapsed} · ${estimate}`;
                return;
            }
            if (!Array.isArray(status.working) || !Number.isFinite(status.tested)) {
                throw new Error('Ungueltige Antwort vom Testdienst');
            }
            clearInterval(uploadStatusTimer);
            uploadStatusTimer = null;
            runStatus.classList.remove('is-loading');

            currentResults = status.working;
            statWorking.textContent = String(currentResults.length);
            statTotal.textContent = String(status.tested);
            statDate.textContent = new Date().toLocaleString('de-DE');
            renderResults();

            if (status.status === 'error') {
                runStatus.textContent = status.reason === 'no_valid_entries'
                    ? '❌ Keine gueltigen MAC-Eintraege gefunden. Portal-URL und MAC-Adressen pruefen; bei mehreren Links die Portal-URL mit Portal: kennzeichnen.'
                    : '❌ Der Test konnte nicht abgeschlossen werden.';
                return;
            }

            if (currentResults.length === 0) {
                runStatus.innerHTML = `❌ Test abgeschlossen: <strong>0 von ${status.tested} Eintraegen funktionieren</strong>.`;
                return;
            }

            runStatus.innerHTML = `✅ Test abgeschlossen: <strong>${currentResults.length} von ${status.tested} Eintraegen funktionieren</strong>.`;
            const uploadResultList = document.createElement('div');
            uploadResultList.className = 'upload-result-list';
            currentResults.forEach(result => {
                const item = document.createElement('div');
                item.className = 'result-item';
                const mac = document.createElement('span');
                mac.className = 'result-mac';
                mac.textContent = result.mac || '';
                item.appendChild(mac);

                const meta = document.createElement('span');
                meta.className = 'result-meta';
                meta.textContent = `${result.portal || ''} · ${result.runtime_days || 0} Tage · ${result.channel_count || 0} Kanäle`;
                item.appendChild(meta);

                const resultStatus = document.createElement('span');
                resultStatus.className = 'result-status';
                resultStatus.textContent = '✅ OK';
                item.appendChild(resultStatus);
                uploadResultList.appendChild(item);
            });
            runStatus.appendChild(uploadResultList);

            const workingText = currentResults
                .map(r => `${r.mac}|${r.portal}|${r.runtime_days || 0}`)
                .join('\n');
            const txtDownload = document.createElement('button');
            txtDownload.className = 'btn-secondary';
            txtDownload.style.marginTop = '12px';
            txtDownload.textContent = '📥 Als TXT herunterladen';
            txtDownload.addEventListener('click', () =>
                downloadFile(workingText, `tested_mac_results_${uploadId}.txt`, 'text/plain')
            );
            const jsonDownload = document.createElement('button');
            jsonDownload.className = 'btn-secondary';
            jsonDownload.style.marginTop = '12px';
            jsonDownload.textContent = '📥 Als JSON herunterladen';
            jsonDownload.addEventListener('click', () =>
                downloadFile(JSON.stringify(currentResults, null, 2), `tested_mac_results_${uploadId}.json`, 'application/json;charset=utf-8')
            );
            runStatus.appendChild(document.createElement('br'));
            runStatus.appendChild(txtDownload);
            runStatus.appendChild(jsonDownload);
            if (document.getElementById('results').classList.contains('active')) {
                requestThumbnailTest();
            }
        } catch (err) {
            runStatus.classList.remove('is-loading');
            runStatus.textContent = `❌ Status konnte nicht geladen werden: ${err.message}`;
            clearInterval(uploadStatusTimer);
            uploadStatusTimer = null;
        } finally {
            polling = false;
        }

        if (attempts >= 120) {
            clearInterval(uploadStatusTimer);
            uploadStatusTimer = null;
            runStatus.classList.remove('is-loading');
            runStatus.textContent = '⏳ Test läuft. Upload-ID: ' + uploadId;
        }
    }, 5000);
}

// ===== TABS =====
tabBtns.forEach(btn => {
    btn.addEventListener('click', async (e) => {
        const tabName = e.target.getAttribute('data-tab');

        tabBtns.forEach(b => b.classList.remove('active'));
        tabContents.forEach(c => c.classList.remove('active'));

        e.target.classList.add('active');
        document.getElementById(tabName).classList.add('active');

        if (tabName === 'pool') updatePoolView();
        else stopPoolRefresh();
        if (tabName === 'results') {
            renderResults();
            await requestThumbnailTest();
        }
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
        startPoolRefresh();
    } else {
        stopPoolRefresh();
        adminPoolResults = [];
        downloadPoolBtn.disabled = true;
        downloadPoolJsonBtn.disabled = true;
        poolLockedSection.style.display = 'flex';
        poolAuthSection.style.display = 'none';
    }
}

function stopPoolRefresh() {
    if (poolRefreshTimer !== null) clearInterval(poolRefreshTimer);
    poolRefreshTimer = null;
    poolRefreshGeneration++;
}

function startPoolRefresh() {
    stopPoolRefresh();
    const generation = poolRefreshGeneration;
    poolStatus.textContent = '⏳ Lade gespeicherten Admin-Pool...';
    downloadPoolBtn.disabled = adminPoolResults.length === 0;
    downloadPoolJsonBtn.disabled = adminPoolResults.length === 0;
    loadAdminPool(generation);
    poolRefreshTimer = setInterval(() => loadAdminPool(generation), POOL_REFRESH_INTERVAL);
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

async function loadAdminPool(generation) {
    if (generation !== poolRefreshGeneration || poolLoadingGeneration === generation) return;
    poolLoadingGeneration = generation;
    try {
        const response = await fetch(RESULTS_URL + '?t=' + Date.now(), { cache: 'no-store' });
        if (!response.ok) throw new Error(`Pool HTTP ${response.status}`);
        const pool = await response.json();
        if (!Array.isArray(pool)) throw new Error('Ungueltiges Pool-Format');
        if (generation !== poolRefreshGeneration) return;
        adminPoolResults = pool;
        const status = `${pool.length} gespeicherte Eintraege im Admin-Pool`;
        if (poolStatus.textContent !== status) poolStatus.textContent = status;
        downloadPoolBtn.disabled = pool.length === 0;
        downloadPoolJsonBtn.disabled = pool.length === 0;
    } catch (err) {
        if (generation === poolRefreshGeneration) {
            poolStatus.textContent = `⚠️ Pool-Aktualisierung fehlgeschlagen: ${err.message}. Anzeige zeigt den letzten Stand.`;
        }
    } finally {
        if (poolLoadingGeneration === generation) poolLoadingGeneration = null;
    }
}

function getFiltered() {
    const minRuntime = parseInt(filterRuntime.value) || 0;
    const minChannels = parseInt(filterChannels.value) || 0;
    return currentResults.filter(r =>
        (r.runtime_days || 0) >= minRuntime &&
        (r.channel_count || 0) >= minChannels
    );
}

function getImageConfirmed(results) {
    return results.filter(r => r.thumbnailAvailable === true && thumbnailImages.has(r.thumbnail));
}

function renderResults() {
    const filtered = getFiltered();
    const imageConfirmed = getImageConfirmed(filtered).length;

    filterInfo.textContent = `🔽 ${filtered.length} von ${currentResults.length} MACs entsprechen den Filtern · ${imageConfirmed} davon mit erfolgreichem Bildtest`;
    downloadTxtBtn.disabled = imageConfirmed === 0;
    downloadJsonBtn.disabled = imageConfirmed === 0;

    resultsList.innerHTML = '';
    if (filtered.length === 0) {
        resultsList.innerHTML = '<div class="result-empty">Noch keine Ergebnisse für den aktuellen Test.</div>';
        return;
    }

    filtered.forEach(r => {
        const item = document.createElement('div');
        item.className = 'result-item';
        const placeholderText = thumbnailTestState === 'processing' || thumbnailTestState === 'requesting'
            ? 'Bildtest läuft'
            : thumbnailTestState === 'error' ? 'Bildtest fehlgeschlagen' : 'Bildtest ausstehend';
        let thumb = `<span class="result-thumb result-thumb-empty">${placeholderText}</span>`;
        if (thumbnailImages.has(r.thumbnail)) {
            const imageUrl = thumbnailImages.get(r.thumbnail);
            thumb = `<img src="${imageUrl}" alt="Sichttest ${r.mac}" class="result-thumb" loading="lazy">`;
        } else if (thumbnailFailures.has(r.thumbnail) ||
            (thumbnailTestState === 'complete' && r.thumbnailAvailable === true)) {
            thumb = '<span class="result-thumb result-thumb-empty">Bild nicht abrufbar</span>';
        } else if (r.thumbnailAvailable === false && thumbnailTestState === 'complete') {
            thumb = '<span class="result-thumb result-thumb-empty">Kein geeignetes Bild</span>';
        }
        const imageUnavailable = thumbnailFailures.has(r.thumbnail) ||
            (thumbnailTestState === 'complete' && r.thumbnailAvailable === true && !thumbnailImages.has(r.thumbnail));
        const imageTestFailed = thumbnailTestState === 'complete' && r.thumbnailAvailable !== true;
        const status = imageUnavailable ? '❌ Bild nicht abrufbar'
            : imageTestFailed ? '❌ Kein geeignetes Bild'
                : r.thumbnailAvailable === true && thumbnailImages.has(r.thumbnail) ? '✅ Bildtest OK'
                    : thumbnailTestState === 'error' ? '❌ Bildtest fehlgeschlagen' : '⏳ Bildtest offen';
        const statusClass = imageUnavailable || imageTestFailed ||
            (thumbnailTestState === 'error' && r.thumbnailAvailable !== true)
            ? ' result-status-error' : '';
        item.innerHTML = `
            ${thumb}
            <span class="result-mac">${r.mac}</span>
            <span class="result-meta">${r.portal || ''} · ${r.runtime_days || 0} Tage · ${r.channel_count || 0} Kanäle</span>
            <span class="result-status${statusClass}">${status}</span>
        `;
        resultsList.appendChild(item);
    });
}

async function requestThumbnailTest() {
    if (!currentUploadId || currentResults.length === 0 ||
        thumbnailTestState === 'requesting' || thumbnailTestState === 'processing' ||
        thumbnailTestState === 'complete') {
        return;
    }

    const endpoint = window.MAC_UPLOAD_ENDPOINT;
    if (!endpoint) {
        thumbnailTestState = 'error';
        thumbnailTestStatusElement.textContent = '❌ Bildtest-Dienst ist nicht konfiguriert.';
        return;
    }

    const uploadId = currentUploadId;
    const baseEndpoint = endpoint.replace(/\/upload$/, '');
    thumbnailTestState = 'requesting';
    thumbnailTestStatusElement.textContent = '⏳ Bildtest wird angefordert...';
    renderResults();
    try {
        const response = await fetch(
            `${baseEndpoint}/thumbnail-test?id=${encodeURIComponent(uploadId)}`,
            { method: 'POST' },
        );
        if (currentUploadId !== uploadId) return;
        const result = await response.json();
        if (!response.ok && response.status !== 202) {
            throw new Error(result.reason || `HTTP ${response.status}`);
        }
        if (result.status === 'complete') {
            thumbnailTestState = 'complete';
            await refreshThumbnailResults(baseEndpoint, uploadId);
            return;
        }
        if (result.status !== 'processing') {
            throw new Error(result.reason || 'Ungueltige Antwort vom Bildtest-Dienst');
        }
        thumbnailTestState = 'processing';
        await refreshThumbnailResults(baseEndpoint, uploadId);
        if (thumbnailTestState === 'processing') {
            pollThumbnailResults(baseEndpoint, uploadId);
        }
    } catch (error) {
        if (currentUploadId !== uploadId) return;
        thumbnailTestState = 'error';
        thumbnailTestStatusElement.textContent = `❌ Bildtest konnte nicht gestartet werden: ${error.message}`;
    }
}

function pollThumbnailResults(baseEndpoint, uploadId) {
    if (thumbnailStatusTimer) clearInterval(thumbnailStatusTimer);
    let polling = false;
    thumbnailStatusTimer = setInterval(async () => {
        if (polling) return;
        polling = true;
        try {
            await refreshThumbnailResults(baseEndpoint, uploadId);
        } catch (error) {
            if (currentUploadId !== uploadId) return;
            clearInterval(thumbnailStatusTimer);
            thumbnailStatusTimer = null;
            thumbnailTestState = 'error';
            thumbnailTestStatusElement.textContent = `❌ Bildtest-Status konnte nicht geladen werden: ${error.message}`;
        } finally {
            polling = false;
        }
    }, 5000);
}

async function refreshThumbnailResults(baseEndpoint, uploadId) {
    const response = await fetch(
        `${baseEndpoint}/status?id=${encodeURIComponent(uploadId)}`,
        { cache: 'no-store' },
    );
    if (currentUploadId !== uploadId) return;
    if (response.status === 202) return;
    if (!response.ok) throw new Error(`Status HTTP ${response.status}`);

    const status = await response.json();
    if (currentUploadId !== uploadId) return;
    if (status.thumbnailTestStatus === 'processing') {
        if (!Array.isArray(status.working)) throw new Error('Ungueltiger Bildtest-Status');
        currentResults = status.working;
        await fetchThumbnails(baseEndpoint, uploadId, status.working);
        if (currentUploadId !== uploadId) return;
        renderResults();
        thumbnailTestStatusElement.textContent =
            `⏳ Bildtest läuft: ${status.thumbnailTested || 0} von ${currentResults.length} abgeschlossen`;
        return;
    }
    if (status.thumbnailTestStatus === 'error') {
        throw new Error(status.thumbnailTestReason || 'Bildtest fehlgeschlagen');
    }
    if (status.thumbnailTestStatus !== 'complete' || !Array.isArray(status.working)) {
        throw new Error('Ungueltiger Bildtest-Status');
    }

    currentResults = status.working;
    await fetchThumbnails(baseEndpoint, uploadId, status.working);
    if (currentUploadId !== uploadId) return;
    thumbnailTestState = 'complete';
    renderResults();
    thumbnailTestStatusElement.textContent =
        `✅ Bildtest abgeschlossen: ${status.thumbnailTested} von ${currentResults.length} geprüft` +
        (thumbnailFailures.size ? ` · ${thumbnailFailures.size} Bild(er) nicht abrufbar` : '');
    if (thumbnailStatusTimer) {
        clearInterval(thumbnailStatusTimer);
        thumbnailStatusTimer = null;
    }
}

async function fetchThumbnails(baseEndpoint, uploadId, results) {
    await Promise.all(results.map(async result => {
        const name = result.thumbnail;
        if (!result.thumbnailAvailable || !/^thumbnails\/[a-f0-9]{16}\.jpg$/.test(name) ||
            thumbnailImages.has(name) || thumbnailFailures.has(name)) return;
        try {
            const response = await fetch(
                `${baseEndpoint}/thumbnail?id=${encodeURIComponent(uploadId)}&name=${encodeURIComponent(name)}`,
                { cache: 'no-store' },
            );
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const image = await response.blob();
            if (currentUploadId !== uploadId) return;
            const imageUrl = URL.createObjectURL(image);
            try {
                await new Promise((resolve, reject) => {
                    const preview = new Image();
                    preview.onload = resolve;
                    preview.onerror = () => reject(new Error('Ungueltige Bilddatei'));
                    preview.src = imageUrl;
                });
                if (currentUploadId !== uploadId) {
                    URL.revokeObjectURL(imageUrl);
                    return;
                }
                thumbnailImages.set(name, imageUrl);
            } catch (error) {
                URL.revokeObjectURL(imageUrl);
                throw error;
            }
        } catch (error) {
            if (currentUploadId !== uploadId) return;
            console.error('Sichttest-Bild konnte nicht geladen oder entfernt werden:', error);
            thumbnailFailures.add(name);
        }
    }));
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
    const filtered = getImageConfirmed(getFiltered());
    if (!filtered.length) return;
    const text = filtered.map(r => `${r.mac}|${r.portal}|${r.runtime_days || 0}`).join('\n');
    downloadFile(text, `mac_results_${new Date().toISOString().split('T')[0]}.txt`, 'text/plain');
});

downloadJsonBtn.addEventListener('click', () => {
    const filtered = getImageConfirmed(getFiltered());
    if (!filtered.length) return;
    downloadFile(
        JSON.stringify(filtered, null, 2),
        `mac_results_${new Date().toISOString().split('T')[0]}.json`,
        'application/json;charset=utf-8'
    );
});

function clearCurrentResults() {
    if (thumbnailStatusTimer) clearInterval(thumbnailStatusTimer);
    thumbnailStatusTimer = null;
    currentUploadId = null;
    for (const imageUrl of thumbnailImages.values()) URL.revokeObjectURL(imageUrl);
    thumbnailImages = new Map();
    thumbnailFailures = new Set();
    thumbnailTestState = 'idle';
    thumbnailTestStatusElement.textContent = 'Bilder werden erst beim Öffnen dieser Seite geprüft.';
    currentResults = [];
    statWorking.textContent = '0';
    statTotal.textContent = '–';
    statDate.textContent = 'noch kein Lauf';
    renderResults();
}

refreshBtn.addEventListener('click', clearCurrentResults);

function getRandomPoolSelection() {
    const count = Math.min(parseInt(poolDownloadCount.value) || 50, adminPoolResults.length);
    const shuffled = [...adminPoolResults].sort(() => Math.random() - 0.5).slice(0, count);
    return shuffled;
}

downloadPoolBtn.addEventListener('click', () => {
    const shuffled = getRandomPoolSelection();
    const count = shuffled.length;
    const text = shuffled.map(r => `${r.mac}|${r.portal}|${r.runtime_days || 0}`).join('\n');
    downloadFile(text, `mac_pool_${count}_${new Date().toISOString().split('T')[0]}.txt`, 'text/plain');
});

downloadPoolJsonBtn.addEventListener('click', () => {
    const shuffled = getRandomPoolSelection();
    const count = shuffled.length;
    downloadFile(
        JSON.stringify(shuffled, null, 2),
        `mac_pool_${count}_${new Date().toISOString().split('T')[0]}.json`,
        'application/json;charset=utf-8'
    );
});

function downloadFile(content, filename, type) {
    const blob = new Blob([content], { type });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ===== INIT =====
clearCurrentResults();
