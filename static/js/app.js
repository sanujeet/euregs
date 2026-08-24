let chatHistory = [];
let complianceContext = null;
let activeTimerInterval = null;
let queryStartTime = null;

document.addEventListener('DOMContentLoaded', () => {
    fetchPersonas();
    setupEventListeners();
    
    // Initial health check
    checkSystemHealth();
    // Poll every 30 seconds
    setInterval(checkSystemHealth, 30000); 
});

async function checkSystemHealth() {
    const dot = document.getElementById('status-dot');
    const ping = document.getElementById('status-ping');
    const text = document.getElementById('status-text');
    
    try {
        const res = await fetch('/api/v1/health');
        if (res.ok) {
            // Connected State
            dot.className = "relative inline-flex rounded-full h-3 w-3 bg-green-500";
            ping.className = "animate-ping absolute inline-flex h-full w-full rounded-full bg-green-400 opacity-75";
            text.textContent = "Backend Healthy";
            text.classList.replace('text-red-400', 'text-slate-400');
        } else {
            throw new Error("Disconnected");
        }
    } catch (err) {
        // Disconnected State
        dot.className = "relative inline-flex rounded-full h-3 w-3 bg-red-500";
        ping.className = "hidden"; // Stop pulsing to indicate dead state
        text.textContent = "Backend Offline";
        text.classList.replace('text-slate-400', 'text-red-400');
    }
}

async function fetchPersonas() {
    try {
        const res = await fetch('/api/v1/personas');
        const data = await res.json();
        const select = document.getElementById('persona-select');
        select.innerHTML = '';
        data.forEach(p => {
            const opt = document.createElement('option');
            opt.value = p.prompt_instruction;
            opt.textContent = p.role_name;
            select.appendChild(opt);
        });
    } catch (e) {
        console.error("Failed to load personas:", e);
    }
}

function setupEventListeners() {
    document.getElementById('upload-trigger-btn').addEventListener('click', () => {
        document.getElementById('file-upload').click();
    });
    document.getElementById('file-upload').addEventListener('change', handleFileUpload);
    document.getElementById('clear-doc-btn').addEventListener('click', clearDocument);
    document.getElementById('chat-form').addEventListener('submit', handleChatSubmit);
}

async function handleFileUpload(e) {
    const file = e.target.files[0];
    if (!file) return;

    // --- NEW: Remove the welcome screen if they upload a file first ---
    const welcomeScreen = document.getElementById('welcome-screen');
    if (welcomeScreen) welcomeScreen.remove();
    // ------------------------------------------------------------------

    const label = document.getElementById('target-doc-label');
    const container = document.getElementById('target-doc-container');
    
    container.classList.remove('hidden');
    label.textContent = "Extracting...";

    const formData = new FormData();
    formData.append('file', file);

    try {
        const res = await fetch('/api/v1/documents/extract', { method: 'POST', body: formData });
        const data = await res.json();
        
        if (data.status === "success") {
            complianceContext = data.extracted_text;
            label.textContent = data.filename;
            // The red pill system message matching your screenshot
            appendSystemMessage(`Document "${data.filename}" loaded into memory. You can now ask me to evaluate its compliance.`);
        }
    } catch (err) {
        label.textContent = "Extraction failed.";
        console.error(err);
    }
}

function clearDocument() {
    complianceContext = null;
    document.getElementById('target-doc-container').classList.add('hidden');
    document.getElementById('file-upload').value = ""; 
    appendSystemMessage("Document cleared from memory.");
}

async function handleChatSubmit(e) {
    e.preventDefault();
    const input = document.getElementById('chat-input');
    const btn = document.getElementById('send-btn');
    const message = input.value.trim();
    if (!message) return;

    // --- NEW: Remove the welcome screen on first interaction ---
    const welcomeScreen = document.getElementById('welcome-screen');
    if (welcomeScreen) {
        welcomeScreen.remove();
    }
    // -----------------------------------------------------------

    // UI State
    appendUserMessage(message);
    input.value = '';
    input.disabled = true;
    btn.disabled = true;
    
    const persona = document.getElementById('persona-select')?.value || null;
    const useWebSearch = document.getElementById('web-search-toggle')?.checked || false;
    
    // Show live timer spinner
    const typingId = showLoadingIndicator();

    try {
        const res = await fetch('/api/v1/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                message: message,
                history: chatHistory,
                persona_instruction: persona,
                compliance_document: complianceContext,
                use_web_search: useWebSearch
            })
        });
        
        removeLoadingIndicator(typingId);

        if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            throw new Error(errData.detail || `Server Error ${res.status}`);
        }
        
        const data = await res.json();
        
        chatHistory.push({ role: "user", content: message });
        chatHistory.push({ role: "assistant", content: data.answer });
        if (chatHistory.length > 8) chatHistory = chatHistory.slice(-8);

        appendAssistantMessage(data.answer, data.execution_time);
        
    } catch (err) {
        removeLoadingIndicator(typingId);
        appendSystemMessage(`Error: ${err.message}. Please check terminal logs.`);
    } finally {
        input.disabled = false;
        btn.disabled = false;
        input.focus();
    }
}

// --- Markdown & UI Rendering ---

function parseMarkdown(text) {
    let html = text;
    // Headers (### Header)
    html = html.replace(/^### (.*$)/gim, '<h3 class="text-base font-bold text-slate-800 mt-4 mb-2">$1</h3>');
    html = html.replace(/^## (.*$)/gim, '<h2 class="text-lg font-bold text-slate-800 mt-5 mb-2">$1</h2>');
    // Bold
    html = html.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    // Bullet lists
    html = html.replace(/^\* (.*$)/gim, '<li>$1</li>');
    html = html.replace(/^(\d+)\. (.*$)/gim, '<li><strong>$1.</strong> $2</li>');
    // Wrap lists
    html = html.replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');
    // Paragraphs for double breaks
    html = html.replace(/\n\n/g, '</p><p>');
    // Single line breaks
    html = html.replace(/\n/g, '<br>');
    return `<p>${html}</p>`;
}

function appendUserMessage(text) {
    const container = document.getElementById('chat-history');
    const div = document.createElement('div');
    div.className = "flex w-full justify-end mb-6";
    div.innerHTML = `
        <div class="bg-slate-100 text-slate-800 rounded-2xl rounded-tr-sm px-5 py-3.5 max-w-3xl shadow-sm border border-slate-200">
            <p class="text-[15px] leading-relaxed">${text}</p>
        </div>
    `;
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
}

function appendAssistantMessage(text, timeTaken) {
    const container = document.getElementById('chat-history');
    const div = document.createElement('div');
    div.className = "flex w-full justify-start mb-6";
    
    div.innerHTML = `
        <div class="bg-white border border-slate-200 rounded-2xl rounded-tl-sm px-6 py-5 max-w-4xl shadow-sm chat-bubble w-full">
            <div class="text-[15px] leading-relaxed text-slate-700">${parseMarkdown(text)}</div>
            ${timeTaken ? `<div class="mt-4 text-xs font-mono text-slate-400 border-t border-slate-100 pt-2 flex items-center"><i class="fa-solid fa-bolt mr-1.5 text-yellow-500"></i> Executed in ${timeTaken}s</div>` : ''}
        </div>
    `;
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
}

function appendSystemMessage(text) {
    const container = document.getElementById('chat-history');
    const div = document.createElement('div');
    div.className = "flex w-full justify-center mb-6";
    
    // The red pill aesthetic from the screenshot
    div.innerHTML = `
        <div class="bg-red-50 text-red-800 border border-red-100 rounded-full px-5 py-2 text-sm italic shadow-sm">
            ${text}
        </div>
    `;
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
}

function showLoadingIndicator() {
    const id = 'typing-' + Date.now();
    const container = document.getElementById('chat-history');
    const div = document.createElement('div');
    div.id = id;
    div.className = "flex w-full justify-start mb-6";
    
    queryStartTime = Date.now();
    
    div.innerHTML = `
        <div class="bg-white border border-slate-200 rounded-2xl rounded-tl-sm px-5 py-3.5 max-w-xs shadow-sm flex items-center space-x-3 text-slate-500 text-sm font-medium">
            <span class="spinner"></span>
            <span id="${id}-timer">0.0s</span>
        </div>
    `;
    
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;

    activeTimerInterval = setInterval(() => {
        const el = document.getElementById(`${id}-timer`);
        if (el) {
            const elapsed = ((Date.now() - queryStartTime) / 1000).toFixed(1);
            el.textContent = `${elapsed}s`;
        }
    }, 100);

    return id;
}

function removeLoadingIndicator(id) {
    if (activeTimerInterval) clearInterval(activeTimerInterval);
    const el = document.getElementById(id);
    if (el) el.remove();
}