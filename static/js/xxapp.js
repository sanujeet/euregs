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
    
    // Flex-end aligns the user to the right, Flex-start aligns the assistant to the left
    div.className = "flex w-full " + (role === 'user' ? "justify-end" : "justify-start");
    
    const formattedText = text.replace(/\*\*(.*?)\*\*/g, '<b>$1</b>').replace(/\n/g, '<br>');

    // Apply the elegant styling based on role
    let bubbleClass = role === 'user' 
        ? "bg-blue-50 text-black rounded-2xl rounded-tr-sm p-1 min-w-[200px] shadow-md" 
        : role === 'system' 
        ? "bg-red-50 text-red-800 border border-red-100 rounded-2xl rounded-tl-sm p-1 min-w-[200px] italic" 
        : "bg-white text-slate-800 border border-slate-200 rounded-2xl rounded-tl-sm p-5 max-w-3xl shadow-sm";

    div.innerHTML = `
        <div class="text-sm leading-relaxed ${bubbleClass}">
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
    
    // Left-aligned to match the AI responses
    div.className = "flex w-full justify-start";
    
    div.innerHTML = `
        <div class="bg-white border border-slate-200 rounded-2xl rounded-tl-sm p-4 shadow-sm typing-indicator text-slate-400 text-lg">
            <span>.</span><span>.</span><span>.</span>
        </div>
    `;
    
    container.appendChild(div);
    container.scrollTop = container.scrollHeight;
    return id;
}