const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element {
    constructor(id = "") {
        this.id = id;
        this.hidden = false;
        this.disabled = false;
        this.value = "";
        this.files = [];
        this.textContent = "";
        this.className = "";
        this.children = [];
        this.listeners = {};
        this.classList = { toggle() {}, add() {}, remove() {} };
    }
    addEventListener(name, callback) { this.listeners[name] = callback; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = [...children]; }
    querySelector(selector) {
        if (selector === ".button-label") return this.label || (this.label = new Element("button-label"));
        return null;
    }
    click() {}
}

function createDashboard(apiResponse) {
    const elements = new Map();
    const getElement = (id) => {
        if (!elements.has(id)) elements.set(id, new Element(id));
        return elements.get(id);
    };
    const responseCode = new Element("response-code");
    const formValues = [];
    const context = {
        document: {
            getElementById: getElement,
            querySelector: (selector) => selector === "#responseBox code" ? responseCode : null,
            createElement: (tag) => new Element(tag),
        },
        FormData: class { append(key, value) { formValues.push([key, value]); } },
        fetch: async () => ({ ok: true, json: async () => apiResponse }),
        navigator: { clipboard: { writeText: async () => {} } },
        URL: { createObjectURL: () => "blob:test", revokeObjectURL() {} },
        Blob: class {},
        console,
    };
    const source = fs.readFileSync(path.join(__dirname, "..", "app", "static", "script.js"), "utf8");
    vm.runInNewContext(source, context);
    return { elements, responseCode, formValues };
}

async function renderResult(apiResponse, keyword) {
    const dashboard = createDashboard(apiResponse);
    const { elements } = dashboard;
    const fileInput = elements.get("pdfFile");
    fileInput.files = [{ name: "synthetic.pdf", size: 1000 }];
    fileInput.listeners.change();
    elements.get("keyword").value = keyword;
    await elements.get("extractButton").listeners.click();
    return dashboard;
}

test("keyword mode displays only the keyword-specific extracted_data", async () => {
    const extractedData = { total_amount: "15000" };
    const dashboard = await renderResult({
        status: "success",
        filename: "synthetic.pdf",
        document_type: "text_pdf",
        extracted_data: extractedData,
    }, "total_amount");

    assert.equal(dashboard.responseCode.textContent, JSON.stringify(extractedData, null, 2));
    assert.equal(dashboard.elements.get("modeBadge").textContent, "KEYWORD MODE");
    assert.match(dashboard.elements.get("statusMessage").textContent, /only results for/);
    assert.equal(dashboard.elements.get("fileName").textContent, "synthetic.pdf");
    assert.equal(dashboard.elements.get("fileSize").textContent, "1 KB");
    assert.deepEqual(dashboard.formValues.map(([name]) => name), ["file", "keyword"]);
});

test("normal mode displays the full dynamic extraction object", async () => {
    const extractedData = {
        title: "Invoice",
        important_details: { vendor: "Example", invoice_number: "A-10", total_amount: "15000" },
        headings: [],
        itemized_data: {},
    };
    const dashboard = await renderResult({
        status: "success",
        filename: "synthetic.pdf",
        document_type: "text_pdf",
        extracted_data: extractedData,
    }, "");

    assert.equal(dashboard.responseCode.textContent, JSON.stringify(extractedData, null, 2));
    assert.equal(dashboard.elements.get("modeBadge").textContent, "NORMAL MODE");
});

test("keyword mode displays a clear message when there is no match", async () => {
    const dashboard = await renderResult({
        status: "success",
        filename: "synthetic.pdf",
        document_type: "text_pdf",
        extracted_data: { message: "No information matching keyword 'iban' was found in the document." },
    }, "iban");

    assert.equal(dashboard.responseCode.textContent, JSON.stringify({ message: "No information matching keyword 'iban' was found in the document." }, null, 2));
    assert.match(dashboard.elements.get("keywordValueCard").children[0].textContent, /No information matching keyword/);
});

test("HTML loads the complete responsive dashboard stylesheet and wires required controls", () => {
    const htmlPath = path.join(__dirname, "..", "app", "templates", "index.html");
    const stylesheetPath = path.join(__dirname, "..", "app", "static", "style.css");
    const html = fs.readFileSync(htmlPath, "utf8");
    const css = fs.readFileSync(stylesheetPath, "utf8");
    const stylesheetHref = html.match(/<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"/);

    assert.ok(stylesheetHref, "HTML should link a stylesheet");
    assert.equal(stylesheetHref[1], "/static/style.css?v=2");
    assert.ok(css.length > 10000, "dashboard stylesheet should contain the full design rules");
    for (const rule of [".shell", ".workspace", ".drop-zone", ".keyword-wrap", ".primary-button", ".status-message.success", ".status-message.error", ".json-output", "@keyframes spin", "@media (max-width: 800px)", "@media (max-width: 480px)"]) {
        assert.ok(css.includes(rule), `missing dashboard style: ${rule}`);
    }

    for (const id of ["pdfFile", "dropZone", "keyword", "extractButton", "clearButton", "copyButton", "downloadButton", "responseBox"]) {
        assert.ok(html.includes(`id="${id}"`), `missing script control: ${id}`);
    }
});
