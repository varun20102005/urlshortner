
/* ============================================
   VKURL DASHBOARD
   AUTH + URL MANAGEMENT + DAILY ANALYTICS
   ============================================ */

const TOKEN_KEY = "linkly_access_token";

let allUrls = [];
let matchingCount = 0, requestVersion = 0;
let pageCursors = [null], nextCursor = null;
let isRegisterMode = false;
let currentDailyClicks = [];

// ============================================
// AUTH ELEMENTS
// ============================================

const authPanel = document.getElementById("auth-panel");
const authForm = document.getElementById("auth-form");
const authEmail = document.getElementById("auth-email");
const authPassword = document.getElementById("auth-password");
const authMessage = document.getElementById("auth-message");
const authTitle = document.getElementById("auth-title");
const authSubtitle = document.getElementById("auth-subtitle");
const authSubmitBtn = document.getElementById("auth-submit-btn");
const authToggleBtn = document.getElementById("auth-toggle-btn");
const authToggleText = document.getElementById("auth-toggle-text");

const dashboardContent = document.getElementById("dashboard-content");
const logoutBtn = document.getElementById("logout-btn");
const profileEmail = document.getElementById("profile-email");
const profileAvatar = document.getElementById("profile-avatar");

// ============================================
// DASHBOARD ELEMENTS
// ============================================

const form = document.getElementById("shorten-form");
const urlInput = document.getElementById("url-input");
const formMessage = document.getElementById("form-message");
const shortenBtn = document.getElementById("shorten-btn");

const urlsTable = document.getElementById("urls-table");
const searchInput = document.getElementById("search-input");
const refreshBtn = document.getElementById("refresh-btn");

const totalLinksElement = document.getElementById("total-links");
const totalClicksElement = document.getElementById("total-clicks");

const analyticsSelect = document.getElementById("analytics-select");
const dailyAnalytics = document.getElementById("daily-analytics");
const analyticsRange = document.getElementById("analytics-range");

const periodClicks = document.getElementById("period-clicks");
const periodAverage = document.getElementById("period-average");


// ============================================

const nav = document.querySelector("nav");
const optionsButton = document.querySelector("#toggle-options");
const extras = document.querySelector("#extras");
const stateBar = document.querySelector("#states");
const chart = document.querySelector(".analytics-card");
let state = "all";
let view = "links";

function setOptions(open) {
    extras.hidden = !open;
    optionsButton.setAttribute("aria-expanded", String(open));
}
optionsButton.onclick = () => setOptions(extras.hidden);
form.addEventListener("invalid", e => {
    if (extras.contains(e.target)) setOptions(true);
}, true);

for (const [value, label] of Object.entries({all:"All links",active:"Active",paused:"Paused",expired:"Expired"})) {
    const button = document.createElement("button");
    button.dataset.state = value;
    button.textContent = label + " ";
    button.append(document.createElement("span"));
    button.onclick = () => {
        state = value;
        pageCursors = [null];
        loadUrls();
    };
    stateBar.append(button);
}

function updateView() {
    const titles = {links:"My links", analytics:"Analytics", qr:"QR codes"};
    const hash = location.hash.slice(1);
    view = Object.hasOwn(titles, hash) ? hash : "links";
    document.querySelector("h1").textContent = titles[view];
    document.querySelector("#composer").hidden = view !== "links";
    chart.hidden = view !== "analytics";
    for (const a of nav.querySelectorAll("a")) {
        if (a.hash === "#" + view) a.setAttribute("aria-current","page");
        else a.removeAttribute("aria-current");
    }
    dashboardContent.dataset.view = view;
    if (view === "analytics" && !analyticsSelect.value && allUrls.length) {
        analyticsSelect.value = allUrls[0].short_code;
        analyticsSelect.dispatchEvent(new Event("change"));
    }
}
window.addEventListener("hashchange", () => {
    formMessage.textContent = "";
    updateView();
});

document.addEventListener("click", e => {
    document.querySelectorAll("details[open]").forEach(menu => {
        if (!menu.querySelector("summary").contains(e.target)) menu.open = false;
    });
});
document.addEventListener("keydown", e => {
    if (e.key === "Escape") document.querySelectorAll("details[open]").forEach(menu => menu.open = false);
});

function showTrend(cell, url) {
    const values = url.week;
    const peak = Math.max(1,...values);
    const coords = values.map((n,i) => (i * 14 + 2) + "," + (26 - n * 22 / peak)).join(" ");
    const total = values.reduce((a,b) => a+b,0);
    const button = document.createElement("button");
    button.className = "trend";
    button.title = total + " clicks in 7 days · View analytics for " + url.short_code;
    button.setAttribute("aria-label",button.title);
    button.innerHTML = '<svg viewBox="0 0 88 30"><polygon points="2,28 ' + coords + ' 86,28" fill="currentColor" opacity=".08"/><polyline points="' + coords + '" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>';
    button.onclick = () => {
        analyticsSelect.value = url.short_code;
        analyticsRange.value = "7";
        labelExport();
        analyticsSelect.dispatchEvent(new Event("change"));
        location.hash = "analytics";
        window.scrollTo(0,0);
    };
    cell.append(button);
}

// AUTH HELPERS
// ============================================

function getToken() {
    return localStorage.getItem(TOKEN_KEY);
}

function saveToken(token) {
    localStorage.setItem(TOKEN_KEY, token);
}

function clearToken() {
    localStorage.removeItem(TOKEN_KEY);
    requestVersion++;
    setOptions(false);
    state = "all";
    allUrls = [];
    pageCursors = [null];
    currentDailyClicks = [];
    searchInput.value = "";
    urlInput.form.reset();
        state = "all";
        setOptions(false);
    authForm.reset();
    profileEmail.textContent = "Signed out";
    profileAvatar.textContent = "U";
    formMessage.textContent = "";
    analyticsSelect.replaceChildren();
    analyticsSelect.dataset.selected = "";
    dailyAnalytics.replaceChildren();
    pager.replaceChildren();
    urlsTable.replaceChildren();
    for (const element of [totalLinksElement,totalClicksElement,periodClicks,periodAverage]) {
        element.textContent = "0";
    }
}


function showAuthPanel(message = "") {

    logoutBtn.closest(".sidebar-bottom").hidden = true;
    nav.hidden = true;
    resetLinking();
    configureGoogle();
    authPanel.style.display = "block";
    dashboardContent.style.display = "none";

    if (message) {
        showAuthMessage(message, "error");
    }
}


function showDashboard() {

    logoutBtn.closest(".sidebar-bottom").hidden = false;
    resetLinking();
    nav.hidden = false;
    updateView();
    authPanel.style.display = "none";
    dashboardContent.style.display = "block";
}


function showAuthMessage(message, type = "info") {

    authMessage.textContent = message;
    authMessage.className = `ui-message ${type}`;
}


function showMessage(message, type = "info") {

    if (!formMessage) return;

    formMessage.textContent = message;
    formMessage.className = `ui-message ${type}`;
}


// ============================================
// ERROR HELPER
// ============================================

function getErrorMessage(data, fallback = "Something went wrong.") {

    if (!data || !data.detail) {
        return fallback;
    }

    if (Array.isArray(data.detail)) {

        return data.detail
            .map(error => error.msg || "Invalid input")
            .join(", ");
    }

    if (typeof data.detail === "string") {
        return data.detail;
    }

    return fallback;
}


// ============================================
// AUTH MODE
// ============================================

function setAuthMode(registerMode) {

    isRegisterMode = registerMode;

    authTitle.textContent = registerMode
        ? "Create your account"
        : "Login to vkurl";

    authSubtitle.textContent = registerMode
        ? "Create an account to manage your links."
        : "Access your URL dashboard.";

    authSubmitBtn.textContent = registerMode
        ? "Register"
        : "Login";

    authToggleText.textContent = registerMode
        ? "Already have an account?"
        : "Don't have an account?";

    authToggleBtn.textContent = registerMode
        ? "Login"
        : "Register";

    authPassword.autocomplete = registerMode
        ? "new-password"
        : "current-password";

    showAuthMessage("", "info");
}


// ============================================
// AUTH TOGGLE
// ============================================

authToggleBtn.addEventListener("click", () => {

    setAuthMode(!isRegisterMode);

});


// ============================================
// REGISTER / LOGIN
// ============================================

authForm.addEventListener("submit", async (e) => {

    e.preventDefault();

    const email = authEmail.value.trim().toLowerCase();
    const password = authPassword.value;
    const local = email.split("@")[0];
    if (!authEmail.validity.valid || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)
        || local.startsWith(".") || local.endsWith(".") || email.includes("..") || local.length > 64) {
        showAuthMessage("Enter a valid email address, such as name@example.com.", "error");
        authEmail.setAttribute("aria-invalid", "true");
        authEmail.focus();
        return;
    }
    if (!password || (isRegisterMode && password.length < 8)) {
        showAuthMessage(isRegisterMode ? "Use at least 8 characters for your password." : "Enter your password.", "error");
        authPassword.focus();
        return;
    }

    authSubmitBtn.disabled = true;
    authSubmitBtn.textContent = "Please wait...";

    try {

        // REGISTER
        if (isRegisterMode) {

            const registerResponse = await fetch("/api/auth/register", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    email: email,
                    password: password
                })
            });

            const registerData = await registerResponse.json();

            if (!registerResponse.ok) {

                throw new Error(
                    getErrorMessage(
                        registerData,
                        "Registration failed."
                    )
                );
            }
        }

        // LOGIN
        const loginData = new URLSearchParams();

        loginData.append("username", email);
        loginData.append("password", password);

        const loginResponse = await fetch("/api/auth/login", {
            method: "POST",
            headers: {
                "Content-Type": "application/x-www-form-urlencoded"
            },
            body: loginData
        });

        const loginResult = await loginResponse.json();

        if (!loginResponse.ok) {

            throw new Error(
                getErrorMessage(
                    loginResult,
                    "Login failed."
                )
            );
        }

        saveToken(loginResult.access_token);

        authPassword.value = "";

        await initializeDashboard();

    } catch (error) {

        showAuthMessage(error.message, "error");

    } finally {

        authSubmitBtn.disabled = false;

        authSubmitBtn.textContent = isRegisterMode
            ? "Register"
            : "Login";
    }
});


// ============================================
// AUTHENTICATED API HELPER
// ============================================

async function apiFetch(url, options = {}) {

    const token = getToken();

    if (!token) {
        throw new Error("Please login first.");
    }

    const headers = {
        ...(options.headers || {}),
        "Authorization": `Bearer ${token}`
    };

    const response = await fetch(url, {
        ...options,
        headers
    });

    if (response.status === 401) {

        clearToken();

        showAuthPanel(
            "Session expired. Please login again."
        );

        throw new Error("Session expired.");
    }

    return response;
}


// ============================================
// INITIALIZE DASHBOARD
// ============================================

async function initializeDashboard() {

    try {

        const response = await apiFetch("/api/auth/me");

        if (!response.ok) {
            throw new Error("Unable to verify account.");
        }

        const user = await response.json();

        profileEmail.textContent = user.email;

        profileAvatar.textContent = user.email
            .charAt(0)
            .toUpperCase();

        showDashboard();

        await loadUrls();

    } catch (error) {

        console.error("Dashboard initialization:", error);

        if (error.message === "Session expired.") {
            return;
        }

        // Don't discard a token for temporary network errors.
        showAuthPanel(error.message);
    }
}


// ============================================
// LOGOUT
// ============================================

logoutBtn.addEventListener("click", () => {

    clearToken();

    setAuthMode(false);
    showAuthPanel();
    showAuthMessage("Logged out successfully.", "success");
});


// ============================================
// CREATE SHORT URL
// ============================================

form.addEventListener("submit", async (e) => {

    e.preventDefault();

    const originalUrl = urlInput.value.trim();

    if (!originalUrl) {
        showMessage("Please enter a URL.", "error");
        return;
    }

    shortenBtn.disabled = true;
    shortenBtn.textContent = "Creating...";

    try {

        const response = await apiFetch("/api/shorten", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                url: originalUrl,
                alias: document.querySelector("#alias").value.trim() || null,
                expires_at: document.querySelector("#expiry").value ? new Date(document.querySelector("#expiry").value).toISOString() : null
            })
        });

        const data = await response.json();

        if (!response.ok) {

            throw new Error(
                getErrorMessage(
                    data,
                    "Failed to shorten URL."
                )
            );
        }

        showMessage(
            `Short URL created: ${window.location.origin}/${data.short_code}`,
            "success"
        );

        urlInput.form.reset();
        state = "all";
        setOptions(false);
        pageCursors = [null];
        searchInput.value = "";

        await loadUrls();

    } catch (error) {

        showMessage(error.message, "error");

    } finally {

        shortenBtn.disabled = false;
        shortenBtn.innerHTML = 'Shorten <span>→</span>';
    }
});


// ============================================
// LOAD URLS
// ============================================

async function loadUrls() {
    const version = ++requestVersion;

    if (urlsTable) {

        urlsTable.innerHTML = `
            <tr>
                <td colspan="5" class="loading-state">
                    <span class="loading-spinner"></span>
                    Loading your links...
                </td>
            </tr>
        `;
    }

    try {

        pager.replaceChildren();
        const params = new URLSearchParams({limit: 10, state, q: searchInput.value.trim()});
        const cursor = pageCursors.at(-1);
        if (cursor) params.set("cursor", cursor);
        const response = await apiFetch("/api/urls?" + params);

        if (!response.ok) {
            throw new Error("Failed to load URLs.");
        }

        const items = await response.json();
        if (version !== requestVersion) return;
        for (const button of stateBar.children) {
            button.setAttribute("aria-pressed", String(button.dataset.state === state));
            button.querySelector("span").textContent = response.headers.get("X-Count-" + button.dataset.state);
        }
        matchingCount = Number(response.headers.get("X-Matching-Links"));
        nextCursor = response.headers.get("X-Next-Cursor");
        if (!items.length && pageCursors.length > 1) {
            pageCursors.pop();
            return loadUrls();
        }
        totalLinksElement.textContent = response.headers.get("X-Account-Links");
        totalClicksElement.textContent = response.headers.get("X-Account-Clicks");
        document.getElementById("link-unit").textContent = totalLinksElement.textContent === "1" ? "link" : "links";
        document.getElementById("click-unit").textContent = totalClicksElement.textContent === "1" ? "click" : "clicks";
        allUrls = items;

        renderUrls(allUrls);

    } catch (error) {

        if (version !== requestVersion) return;
        console.error("Load URLs error:", error);

        if (urlsTable) {

            urlsTable.innerHTML = `
                <tr>
                    <td colspan="5" class="empty-state">
                        Unable to load your links.
                        Please try refreshing.
                    </td>
                </tr>
            `;
        }
    }
}


// ============================================
// RENDER URL TABLE + SUMMARY
// ============================================

function renderUrls(urls) {

    if (!urlsTable) return;

    renderClickChart(urls);
    updateView();
    const filteredUrls = urls;
    // Empty state
    pager.textContent = "";
    if (filteredUrls.length === 0) {

        const message = state === "all" && !searchInput.value.trim()
            ? "You haven't created any links yet. Open Links to shorten a URL."
            : "No matching URLs found. Try another search.";

        urlsTable.innerHTML = `
            <tr>
                <td colspan="5" class="empty-state">
                    ${message}
                </td>
            </tr>
        `;

        return;
    }

    urlsTable.innerHTML = "";

    const pages = Math.max(pageCursors.length, Math.ceil(matchingCount / 10));
    pager.textContent = "";
    for (const [label,step] of [["Previous",-1],["Next",1]]) {
        const button = document.createElement("button");
        button.textContent = label;
        button.disabled = step < 0 ? pageCursors.length === 1 : !nextCursor;
        button.onclick = () => {
            if (step < 0) pageCursors.pop();
            else pageCursors.push(nextCursor);
            loadUrls();
        };
        pager.append(button);
    }
    pager.prepend("Page " + pageCursors.length + " of " + pages + " ");
    pager.append(exportButton);
    filteredUrls.forEach(url => {

        const row = document.createElement("tr");

        const shortUrl =
            `${window.location.origin}/${url.short_code}`;

        const expiration =
            getExpirationStatus(url.expires_at);

        // Short URL
        const shortUrlCell = document.createElement("td");

        const shortUrlLink = document.createElement("a");

        shortUrlLink.href = shortUrl;
        shortUrlLink.target = "_blank";
        shortUrlLink.rel = "noopener noreferrer";
        shortUrlLink.textContent = shortUrl;

        const icon = document.createElement("span");
        icon.className = "domain";
        icon.textContent = new URL(url.original_url).hostname.replace(/^www[.]/,"").slice(0,1).toUpperCase();
        const text = document.createElement("div");
        text.className = "link-text";
        const linkInfo = document.createElement("div");
        linkInfo.className = "link-info";
        text.append(shortUrlLink);
        linkInfo.append(icon,text);
        shortUrlCell.append(linkInfo);

        // Original URL
        const originalUrlCell = document.createElement("td");

        const originalUrlDiv = document.createElement("div");

        originalUrlDiv.className = "original-url";
        originalUrlDiv.textContent = url.original_url;

        originalUrlDiv.title = url.original_url;
        text.append(originalUrlDiv);
        showTrend(originalUrlCell,url);

        // Clicks
        const clicksCell = document.createElement("td");

        clicksCell.textContent = url.total_clicks ?? 0;

        // Expiration
        const expirationCell = document.createElement("td");

        const status = document.createElement("span");
        const expired = url.expires_at && Date.parse(url.expires_at) <= Date.now();
        status.textContent = !url.enabled ? "Paused" : expired ? "Expired" : "Active";
        status.className = "status " + status.textContent.toLowerCase();
        expirationCell.append(status);
        if (url.expires_at) {
            const note = document.createElement("small");
            note.textContent = expired ? new Date(url.expires_at).toLocaleString() : "Until " + expiration;
            expirationCell.append(note);
        } else status.title = expiration;

        // Actions
        const actionsCell = document.createElement("td");

        const copyButton = document.createElement("button");

        copyButton.className = "copy-btn";
        copyButton.dataset.code = url.short_code;
        copyButton.textContent = "Copy";

        const deleteButton = document.createElement("button");

        deleteButton.className = "delete-btn";
        deleteButton.dataset.code = url.short_code;
        deleteButton.textContent = "Delete";

        const tools = document.createElement("div");
        tools.className = "tools";
        const menu = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "•••";
        summary.setAttribute("aria-label","Actions for " + url.short_code);
        const list = document.createElement("div");
        list.className = "menu";
        menu.append(summary,list);
        tools.append(copyButton,menu);
        actionsCell.append(tools);
        copyButton.title = "Copy short URL";
        for (const action of ["Edit", url.enabled ? "Pause" : "Resume", "QR"]) {
            const btn = document.createElement("button");
            btn.textContent = action;
            btn.className = "copy-btn-extra";
            btn.onclick = async () => {
                try {
                    const path = "/api/urls/" + encodeURIComponent(url.short_code);
                    if (action === "QR") {
                        const result = await apiFetch(path + "/qr");
                        if (!result.ok) throw Error("QR download failed");
                        download(await result.blob(), url.short_code + ".svg");
                        return;
                    }
                    const body = action === "Edit" ? {url: prompt("Destination URL",url.original_url)} : {enabled: !url.enabled};
                    if (action === "Edit" && !body.url) return;
                    const result = await apiFetch(path,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
                    if (!result.ok) throw Error("Check the destination and try again.");
                    await loadUrls();
                } catch (error) { showMessage(error.message,"error"); }
            };
            if (action === "QR") {
                const qr = btn.cloneNode(true);
                qr.className = "qr-download";
                qr.textContent = "↓ QR";
                qr.onclick = btn.onclick;
                tools.prepend(qr);
            }
            list.append(btn);
        }
        list.append(deleteButton);

        row.appendChild(shortUrlCell);
        row.appendChild(clicksCell);
        row.appendChild(originalUrlCell);
        row.appendChild(expirationCell);
        row.appendChild(actionsCell);

        urlsTable.appendChild(row);
    });

    attachActionListeners();
}


// ============================================
// ANALYTICS DROPDOWN
// ============================================

function renderClickChart(urls) {

    if (!analyticsSelect || !dailyAnalytics) return;

    // Preserve selection
    const previousSelection =
        analyticsSelect.dataset.selected || analyticsSelect.value;

    analyticsSelect.innerHTML = "";

    if (!urls || urls.length === 0) {
        analyticsSelect.dataset.selected = "";

        analyticsSelect.innerHTML = `
            <option value="">No URLs available</option>
        `;

        currentDailyClicks = [];

        if (periodClicks) {
            periodClicks.textContent = "0";
        }

        if (periodAverage) {
            periodAverage.textContent = "0";
        }

        dailyAnalytics.innerHTML = `
            <p class="chart-empty">
                Create a URL to view analytics.
            </p>
        `;

        return;
    }

    // Placeholder
    const placeholder = document.createElement("option");

    placeholder.value = "";
    placeholder.textContent = "Select a link";

    analyticsSelect.appendChild(placeholder);

    // URL options
    urls.forEach(url => {

        const option = document.createElement("option");

        option.value = url.short_code;

        option.textContent =
            `${url.short_code} — ${url.total_clicks ?? 0} clicks`;

        analyticsSelect.appendChild(option);
    });

    // Restore selected URL
    const selectionExists = urls.some(
        url => url.short_code === previousSelection
    );

    if (selectionExists) {

        analyticsSelect.value = previousSelection;
        analyticsSelect.dataset.selected = previousSelection;

        loadDailyAnalytics(previousSelection);

    } else {

        analyticsSelect.value = "";
        analyticsSelect.dataset.selected = "";

        currentDailyClicks = [];

        if (periodClicks) {
            periodClicks.textContent = "0";
        }

        if (periodAverage) {
            periodAverage.textContent = "0";
        }

        dailyAnalytics.innerHTML = `
            <p class="chart-empty">
                Select a link to view its daily analytics.
            </p>
        `;
    }
}


// ============================================
// LOAD DAILY ANALYTICS
// ============================================

async function loadDailyAnalytics(shortCode) {

    if (!shortCode) return;

    analyticsSelect.dataset.selected = shortCode;

    dailyAnalytics.innerHTML = `
        <p class="loading-state">
            <span class="loading-spinner"></span>
            Loading daily analytics...
        </p>
    `;

    try {

        const response = await apiFetch(
            `/api/analytics/${encodeURIComponent(shortCode)}/advanced`
        );

        if (!response.ok) {

            const data = await response.json();

            throw new Error(
                getErrorMessage(
                    data,
                    "Failed to fetch analytics."
                )
            );
        }

        const data = await response.json();

        // Ignore stale response if selection changed
        if (analyticsSelect.value !== shortCode) {
            return;
        }

        renderDailyChart(data.daily_clicks || []);

    } catch (error) {

        console.error("Daily analytics error:", error);

        if (analyticsSelect.value !== shortCode) {
            return;
        }

        dailyAnalytics.innerHTML = `
            <p class="ui-message error">
                Unable to load analytics. Please try again.
            </p>
        `;
    }
}


// ============================================
// RENDER DAILY ANALYTICS
// ============================================

function renderDailyChart(dailyClicks) {

    if (!dailyAnalytics) return;

    currentDailyClicks = dailyClicks || [];

    updateDailyChart();
}


// ============================================
// FILTER DAILY ANALYTICS
// ============================================

function updateDailyChart() {

    if (!dailyAnalytics || !analyticsRange) return;

    const range = Number(analyticsRange.value || 30);

    const filteredClicks =
        currentDailyClicks.slice(-range);

    // Summary
    const total = filteredClicks.reduce(
        (sum, day) => sum + (Number(day.clicks) || 0),
        0
    );

    const average = filteredClicks.length
        ? (total / filteredClicks.length).toFixed(1)
        : "0";

    if (periodClicks) {
        periodClicks.textContent = total;
    }

    if (periodAverage) {
        periodAverage.textContent = average;
    }

    // Empty state
    if (!filteredClicks.length) {

        dailyAnalytics.innerHTML = `
            <p class="chart-empty">
                No analytics data available.
            </p>
        `;

        return;
    }

    // Maximum clicks
    const maxClicks = Math.max(
        1,
        ...filteredClicks.map(
            day => Number(day.clicks) || 0
        )
    );

    dailyAnalytics.innerHTML = "";

    // Chart container
    const chartContainer = document.createElement("div");

    chartContainer.style.display = "flex";
    chartContainer.style.alignItems = "flex-end";
    chartContainer.style.gap = "6px";
    chartContainer.style.height = "240px";
    chartContainer.style.padding = "20px 5px 5px";
    chartContainer.style.overflowX = "auto";

    // Bars
    filteredClicks.forEach(day => {

        const clicks = Number(day.clicks) || 0;

        const column = document.createElement("div");

        column.style.display = "flex";
        column.style.flexDirection = "column";
        column.style.alignItems = "center";
        column.style.justifyContent = "flex-end";
        column.style.minWidth = range === 30 ? "18px" : "28px";
        column.style.flex = "1";
        column.style.height = "100%";

        // Bar
        const bar = document.createElement("div");

        bar.style.width = "100%";
        bar.style.maxWidth = "32px";

        const barHeight = clicks === 0
            ? 2
            : Math.max(8, (clicks / maxClicks) * 160);

        bar.style.height = `${barHeight}px`;
        bar.style.background = "#245adc";
        bar.style.borderRadius = "5px 5px 0 0";
        bar.style.transition = "height 0.3s ease";

        bar.title = `${day.date}: ${clicks} clicks`;

        // Count label
        const count = document.createElement("span");

        count.textContent = clicks;
        count.style.fontSize = "10px";
        count.style.marginBottom = "4px";
        count.style.color = "#64748b";

        column.appendChild(count);
        column.appendChild(bar);

        chartContainer.appendChild(column);
    });

    dailyAnalytics.appendChild(chartContainer);

    // Date labels
    const dateLabels = document.createElement("div");

    dateLabels.style.display = "flex";
    dateLabels.style.justifyContent = "space-between";
    dateLabels.style.fontSize = "12px";
    dateLabels.style.color = "#64748b";
    dateLabels.style.padding = "10px 5px";

    dateLabels.textContent =
        `${filteredClicks[0].date} — ${filteredClicks[filteredClicks.length - 1].date}`;

    dailyAnalytics.appendChild(dateLabels);
}


// ============================================
// EXPIRATION STATUS
// ============================================

function getExpirationStatus(expiresAt) {

    if (!expiresAt) {
        return "Never expires";
    }

    const expirationDate = new Date(expiresAt);

    if (expirationDate <= new Date()) {
        return "Expired";
    }

    return expirationDate.toLocaleString();
}


// ============================================
// COPY & DELETE
// ============================================

function attachActionListeners() {

    // COPY
    document.querySelectorAll(".copy-btn").forEach(button => {

        button.addEventListener("click", async () => {

            const shortCode = button.dataset.code;

            const shortUrl =
                `${window.location.origin}/${shortCode}`;

            try {

                await navigator.clipboard.writeText(shortUrl);

                button.textContent = "Copied!";

                setTimeout(() => {
                    button.textContent = "Copy";
                }, 1500);

            } catch (error) {

                alert("Unable to copy URL.");
            }
        });
    });


    // DELETE
    document.querySelectorAll(".delete-btn").forEach(button => {

        button.addEventListener("click", async () => {

            const shortCode = button.dataset.code;

            const confirmed = confirm(
                "Are you sure you want to delete this URL?"
            );

            if (!confirmed) return;

            button.disabled = true;

            try {

                const response = await apiFetch(
                    `/api/urls/${encodeURIComponent(shortCode)}`,
                    {
                        method: "DELETE"
                    }
                );

                if (!response.ok) {

                    const data = await response.json();

                    throw new Error(
                        getErrorMessage(
                            data,
                            "Failed to delete URL."
                        )
                    );
                }

                await loadUrls();

            } catch (error) {

                alert(error.message);

            } finally {

                button.disabled = false;
            }
        });
    });
}


// ============================================
// SEARCH
// ============================================

if (searchInput) {

    searchInput.addEventListener("input", () => {
        pageCursors = [null];
        loadUrls();

    });
}


// ============================================
// ANALYTICS LINK SELECTION
// ============================================

if (analyticsSelect) {

    analyticsSelect.addEventListener("change", () => {

        const shortCode = analyticsSelect.value;

        analyticsSelect.dataset.selected = shortCode;

        if (shortCode) {

            loadDailyAnalytics(shortCode);

        } else {

            currentDailyClicks = [];

            if (periodClicks) {
                periodClicks.textContent = "0";
            }

            if (periodAverage) {
                periodAverage.textContent = "0";
            }

            dailyAnalytics.innerHTML = `
                <p class="chart-empty">
                    Select a link to view its daily analytics.
                </p>
            `;
        }
    });
}


// ============================================
// ANALYTICS DATE RANGE
// ============================================

if (analyticsRange) {

    analyticsRange.addEventListener("change", () => {

        updateDailyChart();

    });
}


// ============================================
// REFRESH
// ============================================

if (refreshBtn) {

    refreshBtn.addEventListener("click", () => {

        loadUrls();

    });
}


// ============================================
// STARTUP
// ============================================

const googleSection = document.getElementById("google-section");
const googleButton = document.getElementById("google-button");
const linkForm = document.getElementById("link-google");
const linkPassword = document.getElementById("link-password");
let pendingCredential = null;
let googleScript;

authEmail.addEventListener("input", () => {
    if (authEmail.hasAttribute("aria-invalid")) showAuthMessage("");
    authEmail.removeAttribute("aria-invalid");
});

function resetLinking() {
    pendingCredential = null;
    linkForm.reset();
    linkForm.hidden = true;
    authForm.hidden = false;
    authToggleBtn.parentElement.hidden = false;
    googleSection.hidden = !googleButton.childElementCount;
}

document.getElementById("cancel-link").onclick = () => {
    resetLinking();
    showAuthMessage("");
};
linkForm.onsubmit = event => {
    event.preventDefault();
    signInGoogle(pendingCredential, linkPassword.value);
    linkPassword.value = "";
};

async function signInGoogle(credential, password) {
    try {
        const response = await fetch("/api/auth/google", {
            method: "POST", headers: {"Content-Type":"application/json"},
            body: JSON.stringify({credential, password})
        });
        const result = await response.json();
        if (response.headers.get("X-Link-Required") === "true") {
            pendingCredential = credential;
            authForm.hidden = googleSection.hidden = authToggleBtn.parentElement.hidden = true;
            linkForm.hidden = false;
            showAuthMessage("");
            linkPassword.focus();
            return;
        }
        if (!response.ok) throw Error(getErrorMessage(result,"Google login failed."));
        resetLinking();
        authForm.reset();
        saveToken(result.access_token);
        await initializeDashboard();
    } catch (error) {
        showAuthMessage(error.message,"error");
    }
}

async function configureGoogle() {
    try {
        const response = await fetch("/api/auth/google/config", {cache:"no-store"});
        const config = await response.json();
        if (!config.client_id) return;
        if (!googleScript) googleScript = new Promise((resolve, reject) => {
            const script = document.createElement("script");
            script.src = "https://accounts.google.com/gsi/client";
            script.onload = resolve;
            script.onerror = reject;
            document.head.append(script);
        });
        await googleScript;
        google.accounts.id.initialize({
            client_id:config.client_id, nonce:config.nonce, auto_select:false,
            callback: result => signInGoogle(result.credential)
        });
        googleButton.replaceChildren();
        googleSection.hidden = false;
        google.accounts.id.renderButton(googleButton, {
            theme:"outline", size:"large", text:"continue_with", width:Math.min(352,googleButton.clientWidth || 260)
        });
    } catch {
        googleSection.hidden = true;
        googleScript = null;
    }
}

if (getToken()) {

    initializeDashboard();

} else {

    showAuthPanel();

}

setAuthMode(false);

const pager = document.createElement("div");
pager.className = "options";
urlsTable.closest("table").after(pager);
function download(blob,name) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),10000);
}
const exportButton = document.createElement("button");
function labelExport() {
    exportButton.textContent = "Export matching links · " + analyticsRange.value + " days UTC";
}
labelExport();
analyticsRange.addEventListener("change", labelExport);
exportButton.onclick = async () => {
    const days = analyticsRange.value;
    const params = new URLSearchParams({days, state, q: searchInput.value.trim()});
    try {
        const response = await apiFetch("/api/export.csv?" + params);
        if (!response.ok) throw Error();
        download(await response.blob(), "clicks-" + days + "d.csv");
    } catch {
        showMessage("Could not export clicks.", "error");
    }
};
