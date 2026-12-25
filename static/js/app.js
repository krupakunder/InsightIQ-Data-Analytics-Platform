document.addEventListener("DOMContentLoaded", function () {
  const toggle = document.getElementById("togglePassword");
  if (toggle) toggle.addEventListener("click", function () {
    const input = document.getElementById("password");
    input.type = input.type === "password" ? "text" : "password";
  });
  const menu = document.querySelector(".menu-toggle");
  const sidebar = document.querySelector(".sidebar");
  if (menu && sidebar) menu.addEventListener("click", () => sidebar.classList.toggle("open"));
  const fileInput = document.getElementById("datasetFile");
  const uploadForm = document.getElementById("uploadForm");
  if (fileInput && uploadForm) {
    const browse = document.getElementById("browseButton");
    if (browse) browse.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", () => { if (fileInput.files.length) uploadForm.submit(); });
  }
  document.querySelectorAll(".example").forEach(button => {
    button.addEventListener("click", () => {
      const input = document.querySelector("input[name='question']");
      if (input) input.value = button.textContent.trim();
    });
  });
});