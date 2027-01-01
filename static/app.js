// API Base URL
const API_BASE = '';

// State
let currentDocuments = [];
let isDemoMode = false;
let currentQuery = '';

// Initialize
document.addEventListener('DOMContentLoaded', async () => {
    await detectDemoMode();
    initTabs();
    initSearch();
    initUpload();
    initDocuments();
    checkSystemHealth();
    loadStatistics();
});

async function detectDemoMode() {
    try {
        const response = await fetch(`${API_BASE}/api`);
        const data = await response.json();
        isDemoMode = !!data.demo;
    } catch (e) {
        isDemoMode = false;
    }
}

// Tab Navigation
function initTabs() {
    const tabs = document.querySelectorAll('.tab');
    const contents = document.querySelectorAll('.tab-content');

    // In demo mode: hide upload tab and show capabilities banner
    if (isDemoMode) {
        tabs.forEach(tab => {
            if (tab.dataset.tab === 'upload') tab.style.display = 'none';
        });

        const banner = document.createElement('div');
        banner.style.cssText = 'background:rgba(99,102,241,0.08);border:1px solid rgba(99,102,241,0.25);border-radius:10px;padding:16px 20px;margin-bottom:20px;font-size:0.88em;line-height:1.6;color:#c4b5fd';
        banner.innerHTML = `
            <strong style="color:#a5b4fc;font-size:1.05em">This demo showcases core search &amp; retrieval.</strong>
            The full application also includes:
            <span style="display:inline-block;margin-top:4px">
                Document upload &amp; indexing · Smart re-indexing (only changed files) ·
                Watched folders with scheduled auto-indexing ·
                Desktop app with click-to-open results ·
                API key auth, SSO/SAML &amp; per-user document visibility ·
                Document tree navigation · Export &amp; restore
            </span>
            <div style="margin-top:8px">
                <a href="https://www.ragvault.net/" target="_blank" style="color:#818cf8;text-decoration:underline">Learn more →</a>
            </div>
        `;
        const tabsNav = document.querySelector('.tabs');
        tabsNav.parentNode.insertBefore(banner, tabsNav);
    }

    tabs.forEach(tab => {
        tab.addEventListener('click', () => {
            const targetId = tab.dataset.tab;

            // Update active states
            tabs.forEach(t => t.classList.remove('active'));
            contents.forEach(c => c.classList.remove('active'));

            tab.classList.add('active');
            document.getElementById(targetId).classList.add('active');

            // Load data for specific tabs
            if (targetId === 'documents') {
                loadDocuments();
            } else if (targetId === 'stats') {
                loadStatistics();
            }
        });
    });
}

// System Health Check
async function checkSystemHealth() {
    try {
        const response = await fetch(`${API_BASE}/health`);
        const data = await response.json();

        const indicator = document.getElementById('statusIndicator');
        const statusText = document.getElementById('statusText');

        if (data.status === 'healthy') {
            indicator.classList.remove('error');
            statusText.textContent = 'System Healthy';
        } else {
            indicator.classList.add('error');
            statusText.textContent = 'System Error';
        }
    } catch (error) {
        const indicator = document.getElementById('statusIndicator');
        const statusText = document.getElementById('statusText');
        indicator.classList.add('error');
        statusText.textContent = 'Connection Error';
    }
}

// Search Functionality
function initSearch() {
    const searchBtn = document.getElementById('searchBtn');
    const searchQuery = document.getElementById('searchQuery');

    searchBtn.addEventListener('click', performSearch);
    searchQuery.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') performSearch();
    });

    // Show sample queries so users know what to search for
    const resultsContainer = document.getElementById('searchResults');
    const sampleQueries = [
        'How does semantic search work?',
        'What is RAG and how does it help LLMs?',
        'How are documents processed and chunked?',
        'What security features are available?',
        'How to deploy and configure the system?',
        'What is HNSW and how does it speed up search?',
    ];
    resultsContainer.innerHTML = `
        <div class="empty-state">
            <svg class="empty-state-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1"><circle cx="7" cy="7" r="5" /><path d="M11 11l3.5 3.5" stroke-linecap="round" /></svg>
            <p>Try one of these sample queries:</p>
            <div style="display:flex;flex-wrap:wrap;gap:8px;justify-content:center;margin-top:12px">
                ${sampleQueries.map(q => `<button class="btn" style="font-size:0.85em" onclick="document.getElementById('searchQuery').value='${q}';performSearch()">${q}</button>`).join('')}
            </div>
        </div>
    `;
}

async function performSearch() {
    const query = document.getElementById('searchQuery').value.trim();
    const topK = parseInt(document.getElementById('topK').value);
    const threshold = parseFloat(document.getElementById('threshold').value);
    const method = document.getElementById('searchMethod').value;
    const resultsContainer = document.getElementById('searchResults');

    if (!query) {
        showMessage(resultsContainer, 'Please enter a search query', 'warning');
        return;
    }

    resultsContainer.innerHTML = '<div class="loading"></div>';

    try {
        const endpoint = method === 'hybrid' ? '/search/hybrid' : '/search';
        const response = await fetch(`${API_BASE}${endpoint}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                query,
                top_k: topK,
                min_score: threshold
            })
        });

        const data = await response.json();
        currentQuery = query;
        displaySearchResults(data.results || []);
    } catch (error) {
        showMessage(resultsContainer, `Search failed: ${error.message}`, 'error');
    }
}

function displaySearchResults(results) {
    const container = document.getElementById('searchResults');

    if (results.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <svg class="empty-state-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1"><circle cx="7" cy="7" r="5" /><path d="M11 11l3.5 3.5" stroke-linecap="round" /></svg>
                <p>No results found. Try adjusting your search query or threshold.</p>
            </div>
        `;
        return;
    }

    container.innerHTML = `
        <div style="background:rgba(99,102,241,0.1);border:1px solid rgba(99,102,241,0.3);border-radius:8px;padding:10px 16px;margin-bottom:16px;font-size:0.9em;color:#a5b4fc">
            In the desktop app, click any result to open the document with the matched section highlighted.
        </div>
    ` + results.map(result => `
        <div class="result-card">
            <div class="result-header">
                <div class="result-source"><svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3" style="vertical-align:-1px"><path d="M4 1.5h5.5L12.5 4.5V14.5H4V1.5Z" stroke-linejoin="round"/><path d="M9.5 1.5V4.5H12.5" stroke-linejoin="round"/></svg> ${escapeHtml(result.source_uri)}</div>
                <div class="result-score">${(result.relevance_score * 100).toFixed(1)}%</div>
            </div>
            <div class="result-content">
                <div style="font-size:0.75em;text-transform:uppercase;letter-spacing:0.05em;color:#9ca3af;margin-bottom:4px">Content Preview</div>
                <div>${highlightTerms(escapeHtml(extractSnippet(result.text_content, currentQuery, 150)), currentQuery)}</div>
                ${result.text_content.length > 150 ? `<details style="margin-top:6px"><summary style="cursor:pointer;font-size:0.85em;color:#a5b4fc">Show full text</summary><div style="margin-top:6px;padding:8px;background:rgba(0,0,0,0.2);border-radius:6px;font-size:0.9em">${escapeHtml(result.text_content)}</div></details>` : ''}
            </div>
            <div class="result-meta">
                <span>Chunk ${result.chunk_index}</span>
                <span>ID: ${result.document_id}</span>
            </div>
        </div>
    `).join('');
}

// Upload Functionality
function initUpload() {
    const uploadArea = document.getElementById('uploadArea');
    const fileInput = document.getElementById('fileInput');

    // Click to browse (NO drag & drop)
    uploadArea.addEventListener('click', () => fileInput.click());

    // Handle file selection
    fileInput.addEventListener('change', (e) => {
        handleFiles(e.target.files);
    });
}

async function handleFiles(files) {
    const progressContainer = document.getElementById('uploadProgress');
    const forceReindex = document.getElementById('forceReindex').checked;
    const customSourceUri = document.getElementById('customSourceUri').value.trim();

    progressContainer.innerHTML = '';

    for (const file of files) {
        // Try to get full path from file object (browser-dependent)
        let sourceUri = file.path || file.mozFullPath || file.webkitRelativePath || file.name;

        // If custom source URI is provided for single file, override
        if (files.length === 1 && customSourceUri) {
            sourceUri = customSourceUri;
        }

        await uploadFile(file, forceReindex, progressContainer, sourceUri);
    }

    // Clear custom source URI after upload
    if (customSourceUri) {
        document.getElementById('customSourceUri').value = '';
    }
}

async function uploadFile(file, forceReindex, container, customSourceUri = null) {
    const displayName = customSourceUri || file.name;
    const progressId = `progress-${Date.now()}-${Math.random()}`;
    const progressHtml = `
        <div class="progress-item" id="${progressId}">
            <div class="progress-header">
                <span><svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3" style="vertical-align:-1px"><path d="M4 1.5h5.5L12.5 4.5V14.5H4V1.5Z" stroke-linejoin="round"/><path d="M9.5 1.5V4.5H12.5" stroke-linejoin="round"/></svg> ${escapeHtml(displayName)}</span>
                <span class="progress-percent">0%</span>
            </div>
            <div class="progress-bar">
                <div class="progress-fill" style="width: 0%"></div>
            </div>
            <div class="progress-status">Uploading...</div>
        </div>
    `;
    container.insertAdjacentHTML('beforeend', progressHtml);

    const progressItem = document.getElementById(progressId);
    const progressFill = progressItem.querySelector('.progress-fill');
    const progressPercent = progressItem.querySelector('.progress-percent');
    const progressStatus = progressItem.querySelector('.progress-status');

    try {
        const formData = new FormData();
        formData.append('file', file);
        formData.append('force_reindex', forceReindex);
        if (customSourceUri) {
            formData.append('custom_source_uri', customSourceUri);
        }

        const response = await fetch(`${API_BASE}/upload-and-index`, {
            method: 'POST',
            body: formData
        });

        const data = await response.json();

        progressFill.style.width = '100%';
        progressPercent.textContent = '100%';

        if (response.ok) {
            progressStatus.textContent = data.status === 'success' && data.message
                ? `Indexed, but: ${data.message}`
                : `Indexed ${data.chunks_indexed} chunks`;
            progressStatus.classList.add('success');
        } else {
            progressStatus.textContent = `${data.message || data.detail || 'Upload failed'}`;
            progressStatus.classList.add('error');
        }
    } catch (error) {
        progressFill.style.width = '100%';
        progressPercent.textContent = '100%';
        progressStatus.textContent = `Error: ${error.message}`;
        progressStatus.classList.add('error');
    }
}

// Documents Management
function initDocuments() {
    const refreshBtn = document.getElementById('refreshDocs');
    refreshBtn.addEventListener('click', loadDocuments);
}

async function loadDocuments() {
    const container = document.getElementById('documentsList');
    container.innerHTML = '<div class="loading"></div>';

    try {
        const response = await fetch(`${API_BASE}/documents`);
        const data = await response.json();
        const documents = Array.isArray(data) ? data : (data.items || []);
        currentDocuments = documents;
        displayDocuments(documents);
    } catch (error) {
        showMessage(container, `Failed to load documents: ${error.message}`, 'error');
    }
}

function displayDocuments(documents) {
    const container = document.getElementById('documentsList');

    if (documents.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <svg class="empty-state-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.2"><path d="M2 3.5C2 2.7 2.7 2 3.5 2H7v11H3.5A1.5 1.5 0 0 1 2 11.5v-8Z" stroke-linejoin="round" /><path d="M14 3.5c0-.8-.7-1.5-1.5-1.5H9v11h3.5a1.5 1.5 0 0 0 1.5-1.5v-8Z" stroke-linejoin="round" /></svg>
                <p>No documents indexed yet. Upload some documents to get started!</p>
            </div>
        `;
        return;
    }

    const desktopHint = isDemoMode ? `
        <div style="background:rgba(99,102,241,0.1);border:1px solid rgba(99,102,241,0.3);border-radius:8px;padding:10px 16px;margin-bottom:16px;font-size:0.9em;color:#a5b4fc">
            In the desktop app, click any document to open it in the editor and browse its indexed chunks.
        </div>
    ` : '';

    container.innerHTML = desktopHint + documents.map(doc => `
        <div class="document-card">
            <div class="document-info">
                <h3><svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3" style="vertical-align:-1px"><path d="M4 1.5h5.5L12.5 4.5V14.5H4V1.5Z" stroke-linejoin="round"/><path d="M9.5 1.5V4.5H12.5" stroke-linejoin="round"/></svg> ${escapeHtml(doc.source_uri)}</h3>
                <div class="document-meta">
                    <span>ID: ${doc.document_id}</span>
                    <span>${doc.chunk_count} chunks</span>
                    <span>${new Date(doc.indexed_at).toLocaleString()}</span>
                </div>
            </div>
            ${isDemoMode ? '' : `<div class="document-actions">
                <button class="btn btn-danger" onclick="deleteDocument('${doc.document_id}')">
                    Delete
                </button>
            </div>`}
        </div>
    `).join('');
}

async function deleteDocument(documentId) {
    if (!confirm('Are you sure you want to delete this document?')) {
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/documents/${documentId}`, {
            method: 'DELETE'
        });

        if (response.ok) {
            loadDocuments();
        } else {
            const data = await response.json();
            alert(`Failed to delete: ${data.detail}`);
        }
    } catch (error) {
        alert(`Error: ${error.message}`);
    }
}

// Statistics
async function loadStatistics() {
    const container = document.getElementById('statsContainer');
    container.innerHTML = '<div class="loading"></div>';

    try {
        const response = await fetch(`${API_BASE}/statistics`);
        const stats = await response.json();
        displayStatistics(stats);
    } catch (error) {
        showMessage(container, `Failed to load statistics: ${error.message}`, 'error');
    }
}

function displayStatistics(stats) {
    const container = document.getElementById('statsContainer');

    container.innerHTML = `
        <div class="stat-card">
            <div class="stat-label">Total Documents</div>
            <div class="stat-value">${stats.total_documents || 0}</div>
        </div>
        <div class="stat-card">
            <div class="stat-label">Total Chunks</div>
            <div class="stat-value">${stats.total_chunks || 0}</div>
        </div>
        <div class="stat-card">
            <div class="stat-label">Database Size</div>
            <div class="stat-value">${formatBytes(stats.database_size_bytes || 0)}</div>
        </div>
        <div class="stat-card">
            <div class="stat-label">Embedding Model</div>
            <div class="stat-value" style="font-size: 1.2em;">${stats.embedding_model || 'N/A'}</div>
        </div>
    `;
}

// Utility Functions
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function formatBytes(bytes) {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return Math.round(bytes / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
}

function extractSnippet(text, query, window = 200) {
    if (!text) return '';
    if (!query) return text.length <= window ? text : text.slice(0, window).trim() + '...';
    const words = query.toLowerCase().split(/\s+/).filter(w => w.length >= 2);
    if (!words.length) return text.length <= window ? text : text.slice(0, window).trim() + '...';
    const textLower = text.toLowerCase();
    // Sort by length descending — prefer longest (most specific) word
    const sorted = [...words].sort((a, b) => b.length - a.length);
    let bestPos = -1;
    for (const word of sorted) {
        const pos = textLower.indexOf(word);
        if (pos !== -1) { bestPos = pos; break; }
    }
    if (bestPos === -1) return text.length <= window ? text : text.slice(0, window).trim() + '...';
    const half = Math.floor(window / 2);
    let start = Math.max(0, bestPos - half);
    let end = Math.min(text.length, bestPos + half);
    if (start === 0) end = Math.min(text.length, window);
    else if (end === text.length) start = Math.max(0, text.length - window);
    const prefix = start > 0 ? '...' : '';
    const suffix = end < text.length ? '...' : '';
    return prefix + text.slice(start, end).trim() + suffix;
}

function highlightTerms(html, query) {
    if (!html || !query) return html;
    const words = query.split(/\s+/).filter(w => w.length >= 2);
    if (!words.length) return html;
    const pattern = new RegExp('(' + words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')', 'gi');
    return html.replace(pattern, '<mark style="background:rgba(99,102,241,0.3);color:inherit;border-radius:2px;padding:0 2px">$1</mark>');
}

function showMessage(container, message, type) {
    container.innerHTML = `
        <div class="empty-state">
            <p>${message}</p>
        </div>
    `;
}
