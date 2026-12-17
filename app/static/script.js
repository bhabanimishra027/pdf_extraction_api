const MAX_FILE_BYTES = 20 * 1024 * 1024;

const fileInput = document.getElementById("pdfFile");
const dropZone = document.getElementById("dropZone");
const fileDetails = document.getElementById("fileDetails");
const fileName = document.getElementById("fileName");
const fileSize = document.getElementById("fileSize");
const keywordInput = document.getElementById("keyword");
const modeHint = document.getElementById("modeHint");
const extractButton = document.getElementById("extractButton");
const statusMessage = document.getElementById("statusMessage");
const emptyState = document.getElementById("emptyState");
const resultContent = document.getElementById("resultContent");
const modeBadge = document.getElementById("modeBadge");
const resultSummary = document.getElementById("resultSummary");
const keywordValueCard = document.getElementById("keywordValueCard");
const responseCode = document.querySelector("#responseBox code");

let selectedFile = null;
let displayedJson = "";

function formatFileSize(bytes) {
    if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function showStatus(type, message) {
    statusMessage.className = `status-message ${type}`;
    statusMessage.textContent = message;
    statusMessage.hidden = false;
}

function clearStatus() {
    statusMessage.hidden = true;
    statusMessage.textContent = "";
    statusMessage.className = "status-message";
}

function setFile(file) {
    clearStatus();
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
        selectedFile = null;
        fileInput.value = "";
        fileDetails.hidden = true;
        dropZone.hidden = false;
        showStatus("error", "Choose a PDF file to continue.");
        return;
    }
    if (file.size > MAX_FILE_BYTES) {
        selectedFile = null;
        fileInput.value = "";
        fileDetails.hidden = true;
        dropZone.hidden = false;
        showStatus("error", "This PDF is larger than the 20 MB upload limit.");
        return;
    }
    selectedFile = file;
    fileName.textContent = file.name;
    fileSize.textContent = formatFileSize(file.size);
    fileDetails.hidden = false;
    dropZone.hidden = true;
}

function updateModeHint() {
    const keyword = keywordInput.value.trim();
    modeHint.textContent = keyword
        ? `Keyword mode: return only information matching “${keyword}”.`
        : "No keyword: extract all important information dynamically.";
}

function showResults(data, keyword) {
    const extractedData = data.extracted_data;
    displayedJson = JSON.stringify(extractedData, null, 2);
    responseCode.textContent = displayedJson;
    emptyState.hidden = true;
    resultContent.hidden = false;

    const mode = keyword ? "KEYWORD MODE" : "NORMAL MODE";
    modeBadge.textContent = mode;
    modeBadge.className = `mode-badge ${keyword ? "keyword-badge" : "normal-badge"}`;

    resultSummary.replaceChildren();
    const filename = document.createElement("span");
    filename.className = "summary-file";
    filename.textContent = data.filename || selectedFile?.name || "PDF document";
    const type = document.createElement("span");
    type.className = "summary-type";
    type.textContent = data.document_type === "scanned_pdf" ? "Scanned PDF" : "Text PDF";
    resultSummary.append(filename, type);

    keywordValueCard.replaceChildren();
    keywordValueCard.hidden = true;
    if (keyword) {
        if (extractedData && Object.prototype.hasOwnProperty.call(extractedData, keyword)) {
            const label = document.createElement("span");
            label.className = "keyword-result-label";
            label.textContent = keyword;
            const value = document.createElement("strong");
            value.className = "keyword-result-value";
            const rawValue = extractedData[keyword];
            value.textContent = typeof rawValue === "string" ? rawValue : JSON.stringify(rawValue, null, 2);
            keywordValueCard.append(label, value);
        } else {
            const message = document.createElement("span");
            message.className = "no-match-message";
            message.textContent = extractedData?.message || `No information matching “${keyword}” was found.`;
            keywordValueCard.append(message);
        }
        keywordValueCard.hidden = false;
    }
}

function setLoading(isLoading) {
    extractButton.disabled = isLoading;
    extractButton.classList.toggle("is-loading", isLoading);
    extractButton.querySelector(".button-label").textContent = isLoading ? "Reading your PDF…" : "Extract information";
}

async function extractData() {
    clearStatus();
    if (!selectedFile) {
        showStatus("error", "Add a PDF first, then start extraction.");
        return;
    }

    const keyword = keywordInput.value.trim();
    const formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("keyword", keyword);
    displayedJson = "";
    resultContent.hidden = true;
    emptyState.hidden = false;
    setLoading(true);
    modeBadge.textContent = "PROCESSING";
    modeBadge.className = "mode-badge processing-badge";
    showStatus("processing", "Checking pages and extracting document information. This can take a moment.");

    try {
        const response = await fetch("/parse-pdf", { method: "POST", body: formData });
        let data;
        try {
            data = await response.json();
        } catch {
            throw new Error("The server returned an unreadable response. Please try again.");
        }
        if (!response.ok || data.status !== "success") {
            throw new Error(data.message || "The PDF could not be processed. Please try another file.");
        }
        if (!Object.prototype.hasOwnProperty.call(data, "extracted_data")) {
            throw new Error("The server response did not include extraction results.");
        }
        showResults(data, keyword);
        showStatus("success", keyword ? `Finished. Showing only results for “${keyword}”.` : "Finished. Your document’s important information is ready.");
    } catch (error) {
        showStatus("error", error.message || "Something went wrong while processing the PDF.");
        modeBadge.textContent = "NEEDS ATTENTION";
        modeBadge.className = "mode-badge idle-badge";
    } finally {
        setLoading(false);
    }
}

function resetDashboard() {
    selectedFile = null;
    displayedJson = "";
    fileInput.value = "";
    keywordInput.value = "";
    fileDetails.hidden = true;
    dropZone.hidden = false;
    emptyState.hidden = false;
    resultContent.hidden = true;
    responseCode.textContent = "";
    resultSummary.replaceChildren();
    keywordValueCard.replaceChildren();
    keywordValueCard.hidden = true;
    modeBadge.textContent = "AWAITING PDF";
    modeBadge.className = "mode-badge idle-badge";
    clearStatus();
    updateModeHint();
    setLoading(false);
}

dropZone.addEventListener("click", () => fileInput.click());
dropZone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        fileInput.click();
    }
});
fileInput.addEventListener("change", () => setFile(fileInput.files[0]));
document.getElementById("removeFile").addEventListener("click", resetDashboard);
document.getElementById("clearButton").addEventListener("click", resetDashboard);
document.getElementById("extractButton").addEventListener("click", extractData);
keywordInput.addEventListener("input", updateModeHint);

for (const eventName of ["dragenter", "dragover"]) {
    dropZone.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropZone.classList.add("is-dragging");
    });
}
for (const eventName of ["dragleave", "drop"]) {
    dropZone.addEventListener(eventName, (event) => {
        event.preventDefault();
        dropZone.classList.remove("is-dragging");
    });
}
dropZone.addEventListener("drop", (event) => setFile(event.dataTransfer.files[0]));

document.getElementById("copyButton").addEventListener("click", async () => {
    if (!displayedJson) return;
    try {
        await navigator.clipboard.writeText(displayedJson);
        showStatus("success", "Extraction JSON copied to clipboard.");
    } catch {
        showStatus("error", "Clipboard access is unavailable in this browser.");
    }
});

document.getElementById("downloadButton").addEventListener("click", () => {
    if (!displayedJson) return;
    const blob = new Blob([displayedJson], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "extracted_data.json";
    link.click();
    URL.revokeObjectURL(url);
});

updateModeHint();
