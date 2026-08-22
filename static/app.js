const state = {
  token: sessionStorage.getItem("academico_token"),
  userName: sessionStorage.getItem("academico_nombre") || "Administrador académico",
  activeModule: "estudiantes",
};

const moduleConfig = {
  estudiantes: {
    title: "Estudiantes",
    tableTitle: "Listado de estudiantes",
    columns: [
      ["id", "ID"],
      ["cuenta", "Cuenta"],
      ["nombre", "Nombre completo"],
      ["correo", "Correo"],
    ],
  },
  asignaturas: {
    title: "Asignaturas",
    tableTitle: "Catálogo de asignaturas",
    columns: [
      ["id", "ID"],
      ["codigo", "Código"],
      ["nombre", "Asignatura"],
      ["unidades_valorativas", "UV"],
    ],
  },
  matriculas: {
    title: "Matrículas",
    tableTitle: "Matrículas registradas",
    columns: [
      ["id", "ID"],
      ["cuenta", "Cuenta"],
      ["estudiante", "Estudiante"],
      ["codigo", "Código"],
      ["asignatura", "Asignatura"],
      ["periodo", "Periodo"],
      ["nota", "Nota"],
    ],
  },
};

const loginView = document.querySelector("#login-view");
const dashboardView = document.querySelector("#dashboard-view");
const loginForm = document.querySelector("#login-form");
const loginError = document.querySelector("#login-error");
const userName = document.querySelector("#user-name");
const pageTitle = document.querySelector("#page-title");
const tableTitle = document.querySelector("#table-title");
const tableHead = document.querySelector("#table-head");
const tableBody = document.querySelector("#table-body");
const loading = document.querySelector("#loading");
const dataError = document.querySelector("#data-error");

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function apiFetch(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;

  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) {
    clearSession();
    throw new Error("La sesión terminó. Inicie sesión nuevamente.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || "No se pudo completar la solicitud.");
  }
  return response.json();
}

function showDashboard() {
  loginView.classList.add("hidden");
  dashboardView.classList.remove("hidden");
  userName.textContent = state.userName;
  loadSummary();
  loadModule(state.activeModule);
}

function showLogin() {
  dashboardView.classList.add("hidden");
  loginView.classList.remove("hidden");
}

function clearSession() {
  state.token = null;
  sessionStorage.removeItem("academico_token");
  sessionStorage.removeItem("academico_nombre");
  showLogin();
}

async function loadSummary() {
  const results = await Promise.allSettled([
    apiFetch("/api/estudiantes"),
    apiFetch("/api/asignaturas"),
    apiFetch("/api/matriculas"),
  ]);

  const ids = ["student-count", "subject-count", "enrollment-count"];
  results.forEach((result, index) => {
    document.querySelector(`#${ids[index]}`).textContent =
      result.status === "fulfilled" ? result.value.length : "-";
  });
}

async function loadModule(moduleName) {
  const config = moduleConfig[moduleName];
  state.activeModule = moduleName;
  pageTitle.textContent = config.title;
  tableTitle.textContent = config.tableTitle;
  loading.classList.remove("hidden");
  dataError.classList.add("hidden");
  tableHead.innerHTML = "";
  tableBody.innerHTML = "";

  document.querySelectorAll(".nav-button").forEach((button) => {
    button.classList.toggle("active", button.dataset.module === moduleName);
  });

  try {
    const rows = await apiFetch(`/api/${moduleName}`);
    tableHead.innerHTML = `<tr>${config.columns
      .map(([, label]) => `<th>${escapeHtml(label)}</th>`)
      .join("")}</tr>`;

    tableBody.innerHTML = rows.length
      ? rows
          .map(
            (row) =>
              `<tr>${config.columns
                .map(([key]) => `<td>${escapeHtml(row[key])}</td>`)
                .join("")}</tr>`,
          )
          .join("")
      : `<tr><td colspan="${config.columns.length}">No hay registros.</td></tr>`;
  } catch (error) {
    dataError.textContent = error.message;
    dataError.classList.remove("hidden");
  } finally {
    loading.classList.add("hidden");
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  loginError.textContent = "";
  const button = document.querySelector("#login-button");
  button.disabled = true;
  button.textContent = "Ingresando...";

  try {
    const result = await apiFetch("/api/login", {
      method: "POST",
      body: JSON.stringify({
        usuario: document.querySelector("#usuario").value.trim(),
        contrasena: document.querySelector("#contrasena").value,
      }),
    });
    state.token = result.access_token;
    state.userName = result.usuario.nombre;
    sessionStorage.setItem("academico_token", state.token);
    sessionStorage.setItem("academico_nombre", state.userName);
    showDashboard();
  } catch (error) {
    loginError.textContent = error.message;
  } finally {
    button.disabled = false;
    button.textContent = "Entrar al sistema";
  }
});

document.querySelectorAll(".nav-button").forEach((button) => {
  button.addEventListener("click", () => loadModule(button.dataset.module));
});

document.querySelector("#refresh-button").addEventListener("click", () => {
  loadSummary();
  loadModule(state.activeModule);
});

document.querySelector("#logout-button").addEventListener("click", async () => {
  try {
    await apiFetch("/api/logout", { method: "POST" });
  } finally {
    clearSession();
  }
});

if (state.token) showDashboard();
else showLogin();
