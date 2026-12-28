const { spawn } = require("node:child_process");
const path = require("node:path");

const electronBinary = require("electron");
const env = { ...process.env };
delete env.ELECTRON_RUN_AS_NODE;

if (process.argv.includes("--dev")) {
  env.TIGER_DEV = "1";
}

const child = spawn(electronBinary, [path.resolve(__dirname, "..")], {
  stdio: "inherit",
  env,
});

child.on("exit", (code) => {
  process.exit(code ?? 0);
});
