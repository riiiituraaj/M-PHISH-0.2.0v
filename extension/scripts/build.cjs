const esbuild = require("esbuild");
const fs = require("node:fs");
const target = process.argv[2] || "developer";
const dev = target === "developer";
if (!["developer", "production", "local"].includes(target))
  throw Error("Unknown extension target");
const apiPort = Number(process.env.LOCAL_API_PORT || 8000);
const webPort = Number(process.env.LOCAL_WEB_PORT || 3000);
if (
  dev &&
  ![apiPort, webPort].every((n) => Number.isInteger(n) && n > 0 && n <= 65535)
)
  throw Error("Expected numeric local ports");
const service = dev
  ? {
      api: "http://localhost:" + apiPort,
      web: "http://localhost:" + webPort,
      id: "",
    }
  : target === "local"
    ? { api: "", web: "", id: "" }
    : {
        api: process.env.MPHISH_API,
        web: process.env.MPHISH_WEB,
        id: process.env.MPHISH_ID,
      };
if (target === "production") {
  if (!/^[a-p]{32}$/.test(service.id)) throw Error("Approved ID required");
  for (const value of [service.api, service.web]) {
    const u = new URL(value);
    if (
      u.protocol !== "https:" ||
      u.origin !== value ||
      !u.hostname.includes(".") ||
      u.hostname.endsWith(".test")
    )
      throw Error("Exact production HTTPS origin required");
  }
}
const outdir = dev ? "." : ".runtime";
esbuild.buildSync({
  entryPoints: ["popup", "options", "content", "background"].map(
    (x) => "src/" + x + ".ts",
  ),
  bundle: true,
  outdir,
  format: "iife",
  define: { __DEV__: String(dev), __SERVICE__: JSON.stringify(service) },
  minifySyntax: !dev,
});
if (!dev) {
  const manifest = JSON.parse(fs.readFileSync("manifest.json", "utf8"));
  delete manifest.optional_host_permissions;
  delete manifest.host_permissions;
  if (service.api) manifest.host_permissions = [service.api + "/*"];
  else
    manifest.permissions = manifest.permissions.filter(
      (p) => !["identity", "notifications"].includes(p),
    );
  fs.writeFileSync(".runtime/manifest.json", JSON.stringify(manifest, null, 2));
}
console.log("Extension build", target);
