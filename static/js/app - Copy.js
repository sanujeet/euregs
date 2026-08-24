let chatHistory = [];
let complianceContext = null;

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    fetchPersonas();
    setupEventListeners();
});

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

    const label = document.getElementById('target-doc-label');
    label.textContent = "Extracting text...";
    label.classList.remove('italic');

    const formData = new FormData();
    formData.append('file', file);

    try {
        const res = await fetch('/api/v1/documents/extract', { method: 'POST', body: formData });
        const data = await res.json();
        
        if (data.status === "success") {
            complianceContext = data.extracted_text; // Store text in memory
            label.textContent = data.filename;
            document.getElementById('clear-doc-btn').classList.remove('hidden');
            appendMessage("system", `Document "${data.filename}" loaded into memory. You can now ask me to evaluate its compliance.`);
        }
    } catch (err) {
        label.textContent = "Extraction failed.";
        console.error(err);
    }
}

function clearDocument() {
    complianceContext = null;
    document.getElementById('target-doc-label').textContent = "No document loaded";
    document.getElementById('target-doc-label').classList.add('italic');
    document.getElementById('clear-doc-btn').classList.add('hidden');
    document.getElementById('file-upload').value = ""; 
    appendMessage("system", "Document cleared from memory.");
}

async function handleChatSubmit(e) {
    e.preventDefault();
    const input = document.getElementById('chat-input');
    const message = input.value.trim();
    if (!message) return;

    appendMessage("user", message);
    input.value = '';
    
    const persona = document.getElementById('persona-select').value;
    const useWebSearch = document.getElementById('web-search-toggle').checked;
    const typingId = showTypingIndicator();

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
        
        const data = await res.json();
        document.getElementById(typingId).remove();
        
        chatHistory.push({ role: "user", content: message });
        chatHistory.push({ role: "assistant", content: data.answer });
        
        // Keep history lightweight
        if (chatHistory.length > 6) chatHistory = chatHistory.slice(-6);

        appendMessage("assistant", data.answer);
    } catch (err) {
        document.getElementById(typingId).remove();
        appendMessage("system", "An error occurred connecting to the server.");
    }
}

function appendMessage(role, text) {
    const container = document.getElementById('chat-history');
    const div = document.createElement('div');
    div.className = "flex items-start" + (role === 'user' ? " flex-row-reverse" : "");
    
    const formattedText = text.replace(/\*\*(.*?)\*\*/g, '<b>$1</b>').replace(/\n/g, '<br>');

    let icon = role === 'user' ? '<div class="w-10 h-10 rounded-full bg-slate-800 flex items-center justify-center text-white flex-shrink-0 ml-4"><i class="fa-solid fa-user"></i></div>' :
               role === 'system' ? '<div class="w-10 h-10 rounded-full bg-red-100 flex items-center justify-center text-red-600 flex-shrink-0 mr-4"><i class="fa-solid fa-bolt"></i></div>' :
               '<div class="w-10 h-10 rounded-full bg-blue-100 flex items-center justify-center text-blue-600 flex-shrink-0 mr-4"><i class="fa-solid fa-robot"></i></div>';

    let bubbleClass = role === 'user' ? "bg-blue-600 text-white border-blue-700 rounded-tr-none" :
                      role === 'system' ? "bg-red-50 text-red-800 border-red-200 rounded-tl-none italic" :
                      "bg-slate-50 text-slate-800 border-slate-100 rounded-tl-none";

    div.innerHTML = `
        ${role === 'user' ? icon : ''}
        ${role !== 'user' ? icon : ''}
        <div class="border rounded-2xl p-4 max-w-3xl shadow-sm text-sm ${bubbleClass} leading-relaxed">
            <p>${formattedText}</p>
        </div>
    `;
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
}

function showTypingIndicator() {
    const id = 'typing-' + Date.now();
    const container = document.getElementById('chat-history');
    const div = document.createElement('div');
    div.id = id;
    div.className = "flex items-start";
    div.innerHTML = `
        <div class="w-10 h-10 rounded-full bg-blue-100 flex items-center justify-center text-blue-600 flex-shrink-0 mr-4">
            <i class="fa-solid fa-robot"></i>
        </div>
        <div class="bg-slate-50 border border-slate-100 rounded-2xl rounded-tl-none p-4 shadow-sm typing-indicator text-slate-400 text-lg">
            <span>.</span><span>.</span><span>.</span>
        </div>
    `;
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
    return id;
}