// RBGA Bank v5.0 — futuristic UI behaviors
// Theme toggle, AI assistant widget, biometric scan animation, voice transfer.

document.addEventListener("DOMContentLoaded", () => {

  /* ---------------------------------------------------------------
     1. DARK / FUTURISTIC THEME TOGGLE
     --------------------------------------------------------------- */
  const themeBtn = document.getElementById("themeToggleBtn");
  function applyThemeIcon() {
    if (!themeBtn) return;
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    themeBtn.innerHTML = isDark
      ? '<i class="fa-solid fa-sun"></i>'
      : '<i class="fa-solid fa-moon"></i>';
  }
  applyThemeIcon();
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const root = document.documentElement;
      const isDark = root.getAttribute("data-theme") === "dark";
      if (isDark) {
        root.removeAttribute("data-theme");
        localStorage.setItem("rbga-theme", "light");
      } else {
        root.setAttribute("data-theme", "dark");
        localStorage.setItem("rbga-theme", "dark");
      }
      applyThemeIcon();
    });
  }

  /* ---------------------------------------------------------------
     2. RBGA AI ASSISTANT — floating widget
     --------------------------------------------------------------- */
  const aiToggle = document.getElementById("aiWidgetToggle");
  const aiWidget = document.getElementById("aiWidget");
  const aiClose = document.getElementById("aiWidgetClose");
  const aiBody = document.getElementById("aiWidgetBody");
  const aiForm = document.getElementById("aiWidgetForm");
  const aiInput = document.getElementById("aiWidgetInput");
  const aiSuggestions = document.getElementById("aiWidgetSuggestions");

  function appendMessage(text, who) {
    if (!aiBody) return;
    const div = document.createElement("div");
    div.className = "ai-msg ai-msg--" + who;
    div.textContent = text;
    aiBody.appendChild(div);
    aiBody.scrollTop = aiBody.scrollHeight;
  }

  function renderSuggestions(list) {
    if (!aiSuggestions) return;
    aiSuggestions.innerHTML = "";
    (list || []).forEach((s) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ai-chip";
      btn.textContent = s;
      btn.addEventListener("click", () => sendAiMessage(s));
      aiSuggestions.appendChild(btn);
    });
  }

  async function sendAiMessage(message) {
    if (!message) return;
    appendMessage(message, "user");
    renderSuggestions([]);
    const typing = document.createElement("div");
    typing.className = "ai-msg ai-msg--bot ai-msg--typing";
    typing.innerHTML = '<span></span><span></span><span></span>';
    aiBody.appendChild(typing);
    aiBody.scrollTop = aiBody.scrollHeight;

    try {
      const res = await fetch("/api/ai-assistant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message }),
      });
      const data = await res.json();
      typing.remove();
      appendMessage(data.reply || "Sorry, I couldn't process that.", "bot");
      renderSuggestions(data.suggestions);
    } catch (err) {
      typing.remove();
      appendMessage("I couldn't reach the assistant service. Please try again.", "bot");
    }
  }

  if (aiToggle && aiWidget) {
    aiToggle.addEventListener("click", () => {
      const isOpen = aiWidget.classList.toggle("ai-widget--open");
      aiWidget.setAttribute("aria-hidden", isOpen ? "false" : "true");
      if (isOpen && aiInput) aiInput.focus();
    });
  }
  if (aiClose && aiWidget) {
    aiClose.addEventListener("click", () => {
      aiWidget.classList.remove("ai-widget--open");
      aiWidget.setAttribute("aria-hidden", "true");
    });
  }
  if (aiForm) {
    aiForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const msg = aiInput.value.trim();
      if (!msg) return;
      aiInput.value = "";
      sendAiMessage(msg);
    });
  }
  // initial suggestion chips
  renderSuggestions(["What's my balance?", "Show recent transactions", "How do I send money?"]);

  // Full-page assistant (ai_assistant.html) reuses the same send logic
  const fullForm = document.getElementById("aiFullForm");
  const fullInput = document.getElementById("aiFullInput");
  const fullBody = document.getElementById("aiFullBody");
  if (fullForm && fullInput && fullBody) {
    async function sendFull(message) {
      if (!message) return;
      const userDiv = document.createElement("div");
      userDiv.className = "ai-msg ai-msg--user";
      userDiv.textContent = message;
      fullBody.appendChild(userDiv);
      fullBody.scrollTop = fullBody.scrollHeight;
      const typing = document.createElement("div");
      typing.className = "ai-msg ai-msg--bot ai-msg--typing";
      typing.innerHTML = '<span></span><span></span><span></span>';
      fullBody.appendChild(typing);
      fullBody.scrollTop = fullBody.scrollHeight;
      try {
        const res = await fetch("/api/ai-assistant", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message }),
        });
        const data = await res.json();
        typing.remove();
        const botDiv = document.createElement("div");
        botDiv.className = "ai-msg ai-msg--bot";
        botDiv.textContent = data.reply || "Sorry, I couldn't process that.";
        fullBody.appendChild(botDiv);
        fullBody.scrollTop = fullBody.scrollHeight;
      } catch (err) {
        typing.remove();
      }
    }
    fullForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const msg = fullInput.value.trim();
      if (!msg) return;
      fullInput.value = "";
      sendFull(msg);
    });
    document.querySelectorAll(".ai-chip--full").forEach((chip) => {
      chip.addEventListener("click", () => sendFull(chip.textContent.trim()));
    });
  }

  /* ---------------------------------------------------------------
     3. BIOMETRIC SCAN ANIMATION (biometric_login.html)
     --------------------------------------------------------------- */
  const scanBtn = document.getElementById("biometricScanBtn");
  const scanForm = document.getElementById("biometricVerifyForm");
  const scanRing = document.getElementById("biometricRing");
  if (scanBtn && scanForm) {
    scanBtn.addEventListener("click", () => {
      scanBtn.disabled = true;
      if (scanRing) scanRing.classList.add("scanning");
      scanBtn.querySelector("span").textContent = "Scanning…";
      setTimeout(() => {
        scanForm.submit();
      }, 1400);
    });
  }

  /* ---------------------------------------------------------------
     4. VOICE BANKING (transfer.html)
     --------------------------------------------------------------- */
  const voiceBtn = document.getElementById("voiceTransferBtn");
  const benSelect = document.getElementById("beneficiary_id");
  const amountInput = document.getElementById("amount");
  const remarksInput = document.getElementById("remarks");
  const voiceStatus = document.getElementById("voiceStatus");

  if (voiceBtn) {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      voiceBtn.title = "Voice banking isn't supported in this browser — try Chrome or Edge.";
      voiceBtn.addEventListener("click", () => {
        if (voiceStatus) voiceStatus.textContent = "Voice banking isn't supported in this browser. Try Chrome or Edge.";
      });
    } else {
      const recognition = new SpeechRecognition();
      recognition.lang = "en-IN";
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      voiceBtn.addEventListener("click", () => {
        voiceBtn.classList.add("voice-btn--listening");
        if (voiceStatus) voiceStatus.textContent = "Listening… try \"send 500 to Rahul\"";
        try { recognition.start(); } catch (e) { /* already started */ }
      });

      recognition.addEventListener("result", (event) => {
        const transcript = event.results[0][0].transcript;
        if (voiceStatus) voiceStatus.textContent = 'Heard: "' + transcript + '"';

        // Extract amount
        const amountMatch = transcript.match(/(\d+(?:[.,]\d+)?)/);
        if (amountMatch && amountInput) {
          amountInput.value = amountMatch[1].replace(",", "");
        }

        // Extract beneficiary name by matching against dropdown option text
        if (benSelect) {
          const lower = transcript.toLowerCase();
          let matched = false;
          for (const opt of benSelect.options) {
            const name = opt.textContent.split("(")[0].trim().toLowerCase();
            if (name && lower.includes(name)) {
              benSelect.value = opt.value;
              matched = true;
              break;
            }
          }
          if (!matched && voiceStatus) {
            voiceStatus.textContent += " — couldn't match a saved beneficiary name, please pick one.";
          }
        }
        if (remarksInput && !remarksInput.value) {
          remarksInput.value = "Voice transfer";
        }
      });

      recognition.addEventListener("end", () => {
        voiceBtn.classList.remove("voice-btn--listening");
      });
      recognition.addEventListener("error", (e) => {
        voiceBtn.classList.remove("voice-btn--listening");
        if (voiceStatus) voiceStatus.textContent = "Didn't catch that — please try again or fill the form manually.";
      });
    }
  }

  /* ---------------------------------------------------------------
     5. Generic sidebar collapse support on dash-shell pages too
     --------------------------------------------------------------- */
  const toggle2 = document.getElementById("sidebarToggle");
  const shell2 = document.querySelector(".dash-shell, .app-shell");
  if (toggle2 && shell2 && !shell2.classList.contains("app-shell")) {
    toggle2.addEventListener("click", () => shell2.classList.toggle("sidebar--collapsed"));
  }
});
