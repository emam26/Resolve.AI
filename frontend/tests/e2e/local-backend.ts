import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const repositoryRoot = fileURLToPath(new URL("../../../", import.meta.url));

export function localBackendEnv(frontendPort: string): Record<string, string> {
  const clearedProviders = Object.fromEntries(
    ["GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "CLOUDFLARE_ACCOUNT_ID",
      "CLOUDFLARE_API_TOKEN", "MODELSCOPE_API_KEY", "AGNES_API_KEY", "CHUTES_API_KEY"]
      .flatMap((name) => [[name, ""], [`RESOLVEAI_${name}`, ""]]),
  );
  return {
    ...clearedProviders,
    RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT: frontendPort,
    RESOLVEAI_PLAYWRIGHT_LOGIN_RATE_LIMIT: "100",
    HF_HUB_OFFLINE: "1", TRANSFORMERS_OFFLINE: "1",
    RESOLVEAI_DATABASE_URL: "sqlite+pysqlite:///:memory:", DATABASE_URL: "",
    RESOLVEAI_COMMERCE_DATABASE_URL: "", RESOLVEAI_ENVIRONMENT: "local",
    RESOLVEAI_DEMO_AUTH_ENABLED: "true", RESOLVEAI_PRODUCTION_AUTH_ENABLED: "false",
    RESOLVEAI_EXTERNAL_INFERENCE_ENABLED: "false", RESOLVEAI_EVALUATION_ENABLED: "false",
    RESOLVEAI_MODEL_DISCOVERY_ENABLED: "false", RESOLVEAI_ZERO_COST_MODE: "true",
    RESOLVEAI_GROQ_ENABLED: "false", RESOLVEAI_GEMINI_ENABLED: "false",
    RESOLVEAI_OPENROUTER_ENABLED: "false", RESOLVEAI_CLOUDFLARE_ENABLED: "false",
    RESOLVEAI_MODELSCOPE_ENABLED: "false", RESOLVEAI_AGNES_ENABLED: "false",
    RESOLVEAI_CHUTES_ENABLED: "false", RESOLVEAI_PROVIDER_REQUEST_QUOTA: "0",
    RESOLVEAI_PROVIDER_TOKEN_QUOTA: "0", RESOLVEAI_LOCAL_POLICY_MODEL: "",
    RESOLVEAI_POLICY_RETRIEVAL: "lexical",
    RESOLVEAI_CORS_ORIGINS: `http://127.0.0.1:${frontendPort},http://localhost:${frontendPort}`,
  };
}

// A fresh process per lifecycle test gives it independent in-memory admission
// and database state while exercising the real middleware and endpoints.
export async function startIsolatedBackend() {
  const port = process.env.RESOLVEAI_PLAYWRIGHT_POLICY_PORT ?? "18673";
  if (!/^\d+$/.test(port) || Number(port) < 1 || Number(port) > 65535 ||
      [process.env.RESOLVEAI_PLAYWRIGHT_API_PORT ?? "18671", process.env.RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT ?? "18672"].some((other) => Number(other) === Number(port))) {
    throw new Error("Policy backend port must be a distinct valid TCP port");
  }
  const python = process.env.RESOLVEAI_PYTHON ?? (process.platform === "win32"
    ? `${repositoryRoot}\\.venv\\Scripts\\python.exe` : `${repositoryRoot}/.venv/bin/python`);
  const safeNames = new Set([
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
    "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "LANG", "LC_ALL", "TZ",
  ]);
  const safeParentEnv = Object.fromEntries(Object.entries(process.env).filter(([key]) =>
    safeNames.has(key.toUpperCase())));
  const child = spawn(python, ["-m", "uvicorn", "backend.tests.browser_app:create_browser_app", "--factory", "--host", "127.0.0.1", "--port", port], {
    cwd: repositoryRoot, env: { ...safeParentEnv, ...localBackendEnv(process.env.RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT ?? "18672") },
    stdio: ["ignore", "ignore", "pipe"],
  });
  let output = "";
  try {
    await new Promise<void>((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error("Isolated backend did not start")), 30_000);
      const done = (error?: Error) => { clearTimeout(timeout); error ? reject(error) : resolve(); };
      child.once("error", done);
      child.once("exit", (code) => done(new Error(`Isolated backend exited (${code}): ${output.slice(-2000)}`)));
      child.stderr.on("data", (chunk: Buffer) => {
        output += chunk.toString();
        if (output.includes("Uvicorn running on")) done();
      });
    });
  } catch (error) {
    child.kill();
    throw error;
  }
  return {
    baseURL: `http://127.0.0.1:${port}`,
    stop: async () => {
      if (child.exitCode !== null || child.signalCode !== null) return;
      const exited = new Promise<void>((resolve) => child.once("exit", () => resolve()));
      child.kill();
      await exited;
    },
  };
}
