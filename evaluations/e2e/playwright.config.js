const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const projectRoot = path.resolve(__dirname, "..", "..");
const temporaryDirectory = fs.mkdtempSync(
    path.join(os.tmpdir(), "twiggy-stage7-browser-")
);
const databasePath = path.join(temporaryDirectory, "browser-e2e.sqlite3");
const configuredPython = process.env.TWIGGY_PYTHON;
const virtualEnvironmentPython = path.join(
    projectRoot,
    "venv",
    "Scripts",
    "python.exe"
);
const python = configuredPython
    || (fs.existsSync(virtualEnvironmentPython)
        ? virtualEnvironmentPython
        : "python");
const apiUrl = "http://127.0.0.1:8012";
const backendEnvironment = {};
for (const name of [
    "PATH",
    "Path",
    "SystemRoot",
    "WINDIR",
    "TEMP",
    "TMP",
    "PATHEXT"
]) {
    if (process.env[name]) {
        backendEnvironment[name] = process.env[name];
    }
}

process.once("exit", () => {
    if (fs.existsSync(temporaryDirectory)) {
        fs.rmSync(temporaryDirectory, { recursive: true, force: true });
    }
});

module.exports = {
    testDir: __dirname,
    testMatch: "frontend.spec.js",
    fullyParallel: false,
    workers: 1,
    timeout: 60000,
    reporter: [
        ["list"],
        [
            "json",
            { outputFile: path.join(__dirname, "browser-results.json") }
        ]
    ],
    use: {
        headless: true,
        baseURL: apiUrl
    },
    webServer: {
        command: `"${python}" -m uvicorn backend.main:app --host 127.0.0.1 --port 8012 --log-level critical`,
        cwd: projectRoot,
        url: `${apiUrl}/health`,
        reuseExistingServer: false,
        timeout: 30000,
        env: {
            ...backendEnvironment,
            TWIGGY_DB_PATH: databasePath,
            OPENAI_API_KEY: "",
            OPENAI_MODEL: "gpt-6-luna"
        }
    }
};
